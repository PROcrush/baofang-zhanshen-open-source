"""Live-only line filtering, timed word projection and independent renderer IPC."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from app.controller import Controller, FileController, initial_state, project_state
from app.lyrics import live_lyric_view, project_lyrics
from app.messages import read_program_payload
from app.native import NativeClock
from app.storage import validate_timeline
from test_controller_modes import NOW, replay


ROOT = Path(__file__).resolve().parents[1]


def source(*texts):
    return {'schemaVersion': 1, 'versionId': 'demo:A', 'durationMs': max(4000, 1000 * len(texts)),
            'quality': 'sentence', 'segments': [
                dict(startMs=i * 1000, endMs=i * 1000 + 950, text=text)
                for i, text in enumerate(texts)]}


class LiveEnglishTests(unittest.TestCase):
    def test_only_english_lines_with_letters_are_removed(self):
        english = ('A', '03 — Scene B!', 'ＤＪ　２０２６！', '【合】Test #1', '♪ Sound-check…', "It’s 8:30", '男：Sample')
        kept = ('甲 DJ 02', '🎤', '123', '中文', '歌曲 A', '다음', 'かな', 'Пример', 'عربي', 'café', 'cafe\u0301')
        raw = source(*english, *kept)
        original = copy.deepcopy(raw)
        self.assertEqual([r['text'] for r in live_lyric_view(raw)['segments']], list(kept))
        self.assertIs(live_lyric_view(raw, hide_english=False), raw)
        self.assertEqual(raw, original)

    def test_multiline_sentence_keeps_mixed_rows_and_exact_times(self):
        raw = source('Test\r\n甲\r\nTest 2\r\n乙 DJ\r\nTest 3', 'Test\u2028丙', '丁\nEnglish')
        view = live_lyric_view(raw)
        self.assertEqual([r['text'] for r in view['segments']], ['甲\r\n乙 DJ', '丙', '丁'])
        for old, new in zip(raw['segments'], view['segments']):
            self.assertEqual((new['startMs'], new['endMs']), (old['startMs'], old['endMs']))
            self.assertNotIn('words', new)
        self.assertEqual(project_lyrics(view, 1475, sweep=True)['sweepCursor'], [0, 1, .5])

    def test_multiline_tokens_crossing_breaks_keep_only_original_intervals(self):
        raw = source('Intro\n甲乙\r\nOutro')
        raw['quality'] = 'word'
        raw['segments'][0]['words'] = [
            dict(text='Intro', startMs=0, endMs=130),
            dict(text='\n甲', startMs=200, endMs=400),
            dict(text='乙\r\nOutro', startMs=500, endMs=900)]
        before = copy.deepcopy(raw)
        view = live_lyric_view(raw)
        validate_timeline(view, 'demo:A')
        self.assertEqual(view['segments'][0]['words'], [dict(text='甲', startMs=200, endMs=400),
                                                      dict(text='乙', startMs=500, endMs=900)])
        self.assertEqual(project_lyrics(view, 300, sweep=True)['sweepCursor'], [0, 1, .5])
        self.assertEqual(project_lyrics(view, 450, sweep=True)['progress'], .5)
        waiting = project_lyrics(view, 100, traditional=True)
        self.assertTrue(waiting['waiting'])
        self.assertEqual(waiting['karaoke']['current']['characters'], view['segments'][0]['words'])
        self.assertEqual(project_lyrics(view, 700, traditional=True)['progress'], .75)
        self.assertEqual(raw, before)

    def test_projection_skips_hidden_rows_in_preview_waiting_and_rewind(self):
        raw = source('Intro!', '上句', '02 — DJ', '下句')
        snapshot = replay()['decks']
        clock = NativeClock(ROOT)
        state = initial_state()
        state.pop('hideEnglish')  # legacy snapshots retain the live default
        state.update(activeDeck='A', selectedSource='A')
        cache = {}

        def project(at, layout):
            state['style'].update(lineMode=layout, outputMode='dynamic' if layout == 'single' else 'standard')
            snapshot['A']['positionMs'] = at
            return project_state(state, snapshot, {'demo:A': raw}, clock, NOW, timeline_checks=cache)['lyric']

        for layout in ('double', 'single', 'karaoke'):
            with self.subTest(layout=layout):
                first = project(1200, layout)
                self.assertEqual((first['text'], first['nextText']), ('上句', '下句'))
                gap = project(2120, layout)
                if layout == 'karaoke':
                    self.assertTrue(gap['waiting'])
                    self.assertEqual(gap['text'], '下句')
                    self.assertEqual(gap['karaoke']['lineIndex'], 1)
                    self.assertEqual(gap['karaoke']['current']['startMs'], 3000)
                    self.assertEqual(gap['progress'], 0)
                else:
                    self.assertFalse(gap['visible'])
                    self.assertEqual(gap['nextText'], '下句')
                    self.assertEqual(gap['countdownMs'], 880)
                self.assertEqual(project(3100, layout)['text'], '下句')
                self.assertEqual(project(1200, layout), first)
        state['hideEnglish'] = False
        self.assertEqual(project(2120, 'karaoke')['text'], '02 — DJ')
        self.assertEqual(project(1200, 'double')['nextText'], '02 — DJ')

    def test_per_deck_cache_respects_new_source_and_duet_labels(self):
        raw = source('女：Test', '下一行')
        cache = {}
        plain = live_lyric_view(raw, cache=cache)
        self.assertIs(live_lyric_view(raw, cache=cache), plain)
        duet = live_lyric_view(raw, duet=True, cache=cache)
        self.assertEqual(duet['segments'][0]['singer'], 'female')
        self.assertNotIn('singer', plain['segments'][0])
        replaced = live_lyric_view(source('版本二'), cache=cache)
        self.assertEqual(replaced['segments'][0]['text'], '版本二')


class LiveEnglishControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name)
        self.enterContext(patch.object(Controller, 'start_bridge'))
        self.enterContext(patch('app.controller.monotonic_ns', return_value=NOW))

    def start(self):
        controller = Controller(ROOT, self.runtime)
        self.addCleanup(lambda: None if controller.shutting_down else controller.shutdown())
        controller.timer.stop()
        return controller

    def test_all_english_stays_bound_and_switch_updates_independent_output(self):
        owner = self.start()
        original = source('One', 'Two', 'Three')
        owner.timelines['demo:A'] = copy.deepcopy(original)
        owner.raw = replay()['decks']
        owner._state.update(activeDeck='A', selectedSource='A', outputDestination='serato_overlay')
        owner.tick()
        guest = FileController(ROOT, self.runtime)
        guest.timer.stop()
        for model in (owner, guest):
            self.assertTrue(model.state['hideEnglish'])
            self.assertEqual(model.state['deckA']['cacheState'], 'ready')
            self.assertEqual(model.state['effectiveSource'], 'A')
            self.assertTrue(model.state['lyric']['allEnglishHidden'])
            self.assertFalse(model.state['lyric']['visible'])
            self.assertEqual(model.state['lyric']['nextText'], '')
        owner.tapLyricSync()
        self.assertEqual(owner.state['lyricOffsets'], {})
        owner.setHideEnglish(False)
        guest.tick()
        for model in (owner, guest):
            self.assertFalse(model.state['hideEnglish'])
            self.assertTrue(model.state['lyric']['visible'])
            self.assertEqual(model.state['lyric']['text'], 'Two')
            self.assertEqual(model.state['lyric']['nextText'], 'Three')
        owner.tapLyricSync()
        self.assertEqual(owner.state['lyricOffsets'], {'demo:A': 250})
        owner.setHideEnglish(True)
        guest.tick()
        self.assertFalse(guest.state['lyric']['visible'])
        self.assertEqual(owner.timelines['demo:A'], original)
        self.assertEqual(read_program_payload(self.runtime / 'program.json')['timelines']['demo:A'], original)

    def test_preference_survives_restart_and_failed_save_rolls_back(self):
        (self.runtime / 'settings.json').write_text('{"hideEnglish":"false"}')
        owner = self.start()
        self.assertTrue(owner.state['hideEnglish'])
        owner.setHideEnglish(False)
        owner.setDuetColors(True)
        owner.shutdown()
        second = self.start()
        self.assertFalse(second.state['hideEnglish'])
        self.assertTrue(second.state['duetColors'])
        with patch.object(second, 'save_settings', side_effect=OSError('disk full')):
            second.setHideEnglish(True)
        self.assertIn('英文歌词设置未保存', second.state['notice'])
        self.assertFalse(second.state['hideEnglish'])
        self.assertFalse(json.loads(second.settings_path.read_text())['hideEnglish'])
        second.setHideEnglish(True)
        second.shutdown()
        self.assertTrue(self.start().state['hideEnglish'])
