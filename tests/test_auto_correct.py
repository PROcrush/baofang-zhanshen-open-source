import copy
import unittest
from unittest.mock import patch

from app.lyric_cache import portable_timeline
from app.storage import timeline_needs_review, validate_timeline
from worker.auto_correct import correct_timeline


def timeline(*lines, quality='word'):
    segments = []
    for i, text in enumerate(lines):
        start = i * 3000 + 1000
        row = dict(text=text, startMs=start, endMs=start + 1500)
        if quality == 'word':
            mid = len(text) // 2
            row['words'] = [dict(text=text[:mid], startMs=start, endMs=start + 410),
                            dict(text=text[mid:], startMs=start + 615, endMs=start + 1500)]
        segments.append(row)
    return dict(schemaVersion=1, versionId='sha256:' + 'b' * 64, durationMs=len(lines) * 3000,
                quality=quality, segments=segments, timingProvenance='provider_' + quality)


FIRST = '红灯笼亮在街道两边'
LAST = '台阶上散落金色的树叶'
WRONG = '今完的节奏跟随心跳'
RIGHT = '今晚的节奏跟随心跳'


class AutoCorrectTests(unittest.TestCase):
    def unchanged(self, original, references):
        before = copy.deepcopy(original)
        result, count = correct_timeline(original, references)
        self.assertEqual(count, 0)
        self.assertIs(result, original)
        self.assertEqual(original, before)

    def test_lrc_keeps_original_timing_tokens_and_raw_case(self):
        original = timeline(FIRST, 'DJ 今完的节奏，跟随心跳！')
        before = copy.deepcopy(original)
        ref = '[ti:测试]\n[01:35.002]' + FIRST + '\n[02:49.94]dj' + RIGHT
        with patch('http.client.HTTPSConnection', side_effect=AssertionError('network')):
            result, count = correct_timeline(original, [ref])
        self.assertEqual(count, 1)
        self.assertEqual(original, before)
        row = result['segments'][1]
        self.assertEqual(row['text'], 'DJ 今晚的节奏，跟随心跳！')
        self.assertEqual(row['originalText'], original['segments'][1]['text'])
        self.assertEqual(row['startMs'], 4000)
        self.assertEqual(row['endMs'], 5500)
        self.assertEqual([(w['startMs'], w['endMs']) for w in row['words']], [(4000, 4410), (4615, 5500)])
        self.assertEqual(''.join(w['text'] for w in row['words']), row['text'])
        self.assertEqual(result['correction']['changes'][0]['originalWords'], original['segments'][1]['words'])
        self.assertFalse(result['correction']['timingRealigned'])
        self.assertEqual(portable_timeline(result), result)
        validate_timeline(result, original['versionId'], original['durationMs'])
        self.unchanged(result, [WRONG])
        result['segments'][0]['words'][0]['text'] = '另一个版本'
        self.assertEqual(original, before)

    def test_sentence_quality_and_local_asr_review_are_preserved(self):
        original = timeline(WRONG, quality='sentence')
        original['provider'] = 'local-whisper'
        result, count = correct_timeline(original, [RIGHT])
        self.assertEqual(count, 1)
        self.assertEqual(result['segments'][0]['text'], RIGHT)
        self.assertEqual(result['quality'], 'sentence')
        self.assertNotIn('words', result['segments'][0])
        self.assertTrue(timeline_needs_review(result))

    def test_two_sided_context_required_for_non_homophone_glyph_typo(self):
        bad, good = '过了周末就是未日', '过了周末就是末日'
        result, count = correct_timeline(timeline(FIRST, bad, LAST), ['\n'.join([FIRST, good, LAST])])
        self.assertEqual(count, 1)
        self.assertEqual(result['segments'][1]['text'], good)
        self.unchanged(timeline(FIRST, bad), [FIRST + '\n' + good])
        self.unchanged(timeline(FIRST, RIGHT, LAST), ['\n'.join([FIRST, '明晚的节奏跟随心跳', LAST])])

    def test_exact_spelling_and_competing_versions_veto_even_a_majority(self):
        for other in (WRONG, '今碗的节奏跟随心跳', '今晚的节奏跟随心潮'):
            self.unchanged(timeline(WRONG), [RIGHT, RIGHT, other])
            self.unchanged(timeline(WRONG), [RIGHT + '\n' + other])

    def test_another_version_with_different_line_length_vetoes_correction(self):
        self.unchanged(timeline(WRONG), [RIGHT, '唱到' + WRONG + '为止'])
        self.unchanged(timeline(FIRST, WRONG, LAST),
                       ['\n'.join([FIRST, RIGHT, LAST]), '\n'.join([FIRST, '另一个版本的句子', LAST])])

    def test_short_or_cropped_lines_reversed_order_and_other_verses(self):
        self.unchanged(timeline('今完的节奏'), [RIGHT])
        self.unchanged(timeline('今完的节奏'), ['今晚的节奏'])
        self.unchanged(timeline(FIRST, WRONG), [RIGHT + '\n' + FIRST])
        self.unchanged(timeline(FIRST, WRONG), [LAST + '\n' + RIGHT])
        self.unchanged(timeline('今晚她的节奏跟随心跳'), ['今晚他的节奏跟随心跳'])
        self.unchanged(timeline('DJ 0321 ' + RIGHT), ['DJ 0322 ' + RIGHT])
        self.unchanged(timeline(WRONG), ['今晚的节奏就跟随心跳'])

    def test_repeated_reference_uses_each_occurrence_without_reshuffling(self):
        ref = '\n'.join([FIRST, RIGHT, LAST, RIGHT])
        result, count = correct_timeline(timeline(FIRST, WRONG, LAST, WRONG), [ref, ref])
        self.assertEqual(count, 2)
        self.assertEqual([row['text'] for row in result['segments']], [FIRST, RIGHT, LAST, RIGHT])

    def test_without_reference_requires_independent_repetitions_and_same_sound(self):
        result, count = correct_timeline(timeline(FIRST, RIGHT, FIRST, WRONG, FIRST, RIGHT), [])
        self.assertEqual(count, 1)
        self.assertEqual(result['segments'][3]['text'], RIGHT)
        self.assertEqual(result['correction']['referenceSource'], 'repeated_lines')
        self.unchanged(timeline(RIGHT, WRONG), [])
        self.unchanged(timeline(RIGHT, WRONG, WRONG, RIGHT), [])
        self.unchanged(timeline(RIGHT, RIGHT, RIGHT, '明晚的节奏跟随心跳'), [])
        self.unchanged(timeline(RIGHT, RIGHT, RIGHT, WRONG, '今碗的节奏跟随心跳'), [])

    def test_malformed_references_and_invalid_source_clocks_are_untouched(self):
        for refs in ([''], ['[ar:测试]'], [RIGHT, None], ['字' * 31000]):
            self.unchanged(timeline(WRONG), refs)
        broken = timeline(WRONG)
        broken['segments'][0]['words'][0]['text'] = '已损坏'
        self.unchanged(broken, [RIGHT])
        edited = timeline(WRONG)
        edited['segments'][0]['originalText'] = '保留已有修改'
        self.unchanged(edited, [RIGHT])


if __name__ == '__main__':
    unittest.main()
