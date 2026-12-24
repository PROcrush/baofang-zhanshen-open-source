"""Only artificial text and local timing. No outside service or model required."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.storage import inspect_audio
from worker import live_lyrics
from worker.auto_correct import correct_timeline


def heard(*lines):
    return dict(schemaVersion=1, versionId='sha256:' + '5' * 64, durationMs=90000,
                quality='sentence', provider='local-sensevoice', timingProvenance='local_asr_sentence',
                segments=[dict(text=t, startMs=2000*i, endMs=2000*i+1500) for i, t in enumerate(lines)])


class LiveWorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / '歌手 - 中文标题 (DJ Remix).mp3'
        self.path.write_bytes(b'tagless test file')
        self.track = inspect_audio(self.path)
        self.parts = ['南边路口有座桥', '数字面板正在显示输入状态', '夜间切换到第二个窗口']

    def test_tagless_titles_only_and_do_not_forward_other_metadata(self):
        self.assertEqual(live_lyrics.song_tags(self.track), ('中文标题', '歌手'))
        for name in ('语音备忘录 12.mp3', '手机13812345678.mp3', '甲@乙.mp3', 'test.wav'):
            self.assertEqual(live_lyrics.song_tags(dict(path=str(self.root / name))), ('', ''))
        with patch.object(live_lyrics, 'search', return_value={'candidates': []}) as lookup:
            live_lyrics.reference_lines(self.track, self.root, True)
            lookup.assert_called_once_with('中文标题', '歌手', self.root / 'reference-cache', offline=True)

    def test_search_result_for_renamed_track_requires_independent_text_matches(self):
        text = '\n'.join(self.parts)
        refs = [(False, text), (False, text), (False, '另一首歌')]
        self.assertEqual(live_lyrics.select_references(heard(*self.parts), refs), [text])
        self.assertEqual(live_lyrics.select_references(heard(*self.parts[:2]), refs), [])
        self.assertEqual(live_lyrics.select_references(heard(*[self.parts[0]] * 5), refs), [])

    def test_only_repair_an_observed_asr_substitution_in_anchored_phrase(self):
        track = heard(self.parts[0], '窗口中的数字面板正在显示输如状态')
        right = '窗口中的数字面板正在显示输入状态'
        ref = self.parts[0] + '\n' + right[:6] + '\n' + right[6:]
        result, count = correct_timeline(track, [ref])
        self.assertEqual(count, 1)
        self.assertEqual(result['segments'][1]['text'], right)
        self.assertEqual(result['segments'][1]['endMs'], track['segments'][1]['endMs'])
        for refs in ([ref, ref.replace('输入', '输出')], [ref.replace('输入', '输如')],
                     [ref.replace(self.parts[0], '另一段文字')]):
            self.assertEqual(correct_timeline(track, refs), (track, 0))

    def test_short_asr_homophone_needs_independent_phrase_and_version_support(self):
        tl = heard(*self.parts, '沿途看封景')
        text = '\n'.join(self.parts + ['沿途看风景'])
        extra = text + '\n另一个版本'
        self.assertEqual(correct_timeline(tl, [text, extra])[1], 1)
        for refs in ([text], [text, text], [text, extra.replace('风景', '峰景')]):
            self.assertEqual(correct_timeline(tl, refs), (tl, 0))

    def test_two_asr_substitutions_need_consensus_and_a_long_neighbour(self):
        left = '城市的夜色逐渐亮起'
        wrong, right = '打开舞台中央的星登', '打开舞台中央的彩灯'
        before = heard(left, wrong)
        ref = left + '\n' + right
        other = ref + '\n另一段现场文字'
        result, changed = correct_timeline(before, [ref, other])
        self.assertEqual(changed, 1)
        self.assertEqual(result['segments'][1]['originalText'], wrong)
        self.assertEqual(result['segments'][1]['text'], right)
        self.assertEqual(result['segments'][1]['startMs'], 2000)
        for refs in ([ref], [ref, ref], [ref, other.replace('彩灯', '台灯')],
                     [ref, other.replace(left, '另一段不同内容')], [ref, other + wrong]):
            self.assertEqual(correct_timeline(before, refs), (before, 0))
        before['provider'] = 'local-sidecar'
        self.assertEqual(correct_timeline(before, [ref, other]), (before, 0))

    def test_local_proof_then_offline_correction_without_cloud_or_output_side_effects(self):
        tl = heard(self.parts[0], '今完的节奏跟随心跳')
        tl.update(versionId=self.track['versionId'])
        self.path.with_suffix('.txt').write_text(self.parts[0] + '\n今晚的节奏跟随心跳')
        stages = []
        with patch.object(live_lyrics, 'search') as search, patch.object(live_lyrics, 'find_local_timeline', return_value=None), \
                patch('worker.live_transcribe.transcribe', return_value=tl):
            result = live_lyrics.prepare(self.track, self.root, True, stages.append)
            search.assert_not_called()
        self.assertEqual(stages, ['local', 'listening', 'checking'])
        self.assertEqual(result['phase'], 'ready')
        self.assertEqual(result['count'], 1)
        self.assertTrue(result['timeline']['correction']['automaticSearch'])
        self.assertEqual(result['timeline']['segments'][1]['originalText'], tl['segments'][1]['text'])
        self.assertFalse((self.root / 'lyrics-cache').exists())

    def test_unavailable_asr_never_turns_reference_text_into_guessed_timing(self):
        with patch.object(live_lyrics, 'reference_lines', return_value=[(True, '\n'.join(self.parts))]), \
                patch('worker.live_transcribe.transcribe', return_value=None):
            self.assertEqual(live_lyrics.prepare(self.track, self.root, True), {'phase': 'missing'})
        self.path.write_bytes(b'new file')
        self.assertEqual(live_lyrics.prepare(self.track, self.root, True), {'phase': 'changed'})


if __name__ == '__main__':
    unittest.main()
