"""Actual-file lyric binding through live-mode source selection and native clock."""
import copy
import tempfile
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.controller import Controller, ProgramProjector, initial_state, project_state
from app.native import NativeClock
from app.serato_adapter import adapt_serato_frame
from app.storage import inspect_audio
from app.styles import traditional_style, DEFAULT_STYLE
from test_serato_adapter import frame


class LiveProjectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'fixture.wav'
        with wave.open(str(self.path), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\0\0' * 24000)
        proof = inspect_audio(self.path)
        self.frame = frame()
        self.frame['decks'][0]['audio_path'] = str(self.path)
        self.frame['decks'][0]['velocity'] = 1
        self.frame['fader']['normalized'] = 0
        self.now = self.frame['capturedNs']
        self.raw = adapt_serato_frame(self.frame, {str(self.path): proof})
        self.state = initial_state()
        self.state.update(mode='serato', inputMode='serato', videoFader=0,
                          faderValidUntilNs=self.frame['validUntilNs'])
        self.timeline = {'schemaVersion': 1, 'versionId': proof['versionId'], 'durationMs': 3000,
                         'quality': 'word', 'segments': [
                             {'startMs': 1000, 'endMs': 2000, 'text': '甲乙', 'words': [
                                 {'startMs': 1000, 'endMs': 1500, 'text': '甲'},
                                 {'startMs': 1500, 'endMs': 2000, 'text': '乙'}]}]}
        self.timelines = {proof['versionId']: self.timeline}
        self.clock = NativeClock(Path(__file__).resolve().parents[1])

    def tearDown(self):
        self.temp.cleanup()

    def project(self, now=None):
        self.state = project_state(self.state, self.raw, self.timelines, self.clock, now or self.now)
        return self.state

    def publish(self):
        if not hasattr(self, 'publisher'):
            self.publisher = SimpleNamespace(raw=self.raw, timelines=self.timelines, runtime=self.path.parent)
            self.reader = ProgramProjector(Path(__file__).resolve().parents[1], self.path.parent)
        Controller._write_program(self.publisher, self.project())

    def read_at(self, ms):
        with patch('app.controller.monotonic_ns', return_value=self.now + ms * 1_000_000):
            return self.reader.read()['state']

    def test_clock_is_sampled_after_atomic_read_even_for_a_newer_observation(self):
        from app.messages import read_program_payload
        self.publish()
        events = []

        def read(*args, **kwargs):
            snapshot = read_program_payload(*args, **kwargs)
            events.append('read')
            return snapshot

        def now():
            return self.now if events else self.now - 1

        with patch('app.controller.read_program_payload', read), patch('app.controller.monotonic_ns', now):
            self.assertTrue(self.reader.read()['state']['lyric']['visible'])

    def test_unchanged_program_projects_unequal_word_times_at_50_hz_and_expires(self):
        self.state['style'] = traditional_style(DEFAULT_STYLE)
        self.timeline['segments'][0]['words'][0]['endMs'] = 1300
        self.timeline['segments'][0]['words'][1]['startMs'] = 1400
        self.publish()
        from app.lyrics import traditional_lines
        with patch('app.lyrics.traditional_lines', wraps=traditional_lines) as wrap:
            for elapsed in range(0, 350, 20):
                lyric = self.read_at(elapsed)['lyric']
                self.assertEqual(lyric['sweepTiming'], 'word')
                pos = 1250 + elapsed
                self.assertEqual(lyric['karaoke']['positionMs'], pos)
                expected = .5 * (min(1, (pos-1000)/300) + max(0, (pos-1400)/600))
                self.assertAlmostEqual(lyric['progress'], expected)
            self.assertEqual(wrap.call_count, 1)
        self.assertFalse(self.read_at(351)['lyric']['visible'])

    def test_projection_relocks_on_pause_seek_speed_offset_and_hide(self):
        self.state['style'] = traditional_style(DEFAULT_STYLE)
        self.state['lyricOffsets'] = {self.timeline['versionId']: 100}
        self.raw['A'].update(playing=True, speed=1.5)
        self.publish()
        self.assertAlmostEqual(self.read_at(200)['lyric']['progress'], .45)
        self.raw['A'].update(playing=False, speed=0, positionMs=1900)
        self.publish()
        for ms in (0, 200, 340):
            self.assertAlmostEqual(self.read_at(ms)['lyric']['progress'], .8)
        self.raw['A'].update(positionMs=1200)
        self.publish()
        self.assertAlmostEqual(self.read_at(300)['lyric']['progress'], .1)
        self.state.update(selectedSource='none')
        self.publish()
        self.assertFalse(self.read_at(300)['lyric']['visible'])

    def test_projection_invalidates_layout_and_clears_on_identity_loss(self):
        self.state['style'] = traditional_style(DEFAULT_STYLE)
        self.publish()
        self.assertEqual(self.read_at(0)['lyric']['text'], '甲乙')
        updated = copy.deepcopy(self.timeline)
        updated['segments'][0].update(text='丙乙')
        updated['segments'][0]['words'][0].update(text='丙')
        self.timelines[updated['versionId']] = updated
        self.publish()
        self.assertEqual(self.read_at(20)['lyric']['text'], '丙乙')
        self.path.unlink()
        self.assertFalse(self.read_at(40)['lyric']['visible'])

    def test_video_side_and_real_file_bound_lyrics_are_projected(self):
        state = self.project(self.now + 100_000_000)
        self.assertEqual(state['effectiveSource'], 'A')
        self.assertEqual(state['deckA']['positionMs'], 1350)
        self.assertAlmostEqual(state['lyric']['progress'], .35)
        self.assertEqual(state['selection']['audioVocalSource'], 'unverified')

    def test_unprepared_selected_deck_does_not_borrow_other_lyrics(self):
        self.assertTrue(self.project()['lyric']['visible'])
        self.state['videoFader'] = 1
        state = self.project()
        self.assertEqual(state['autoSide'], 'B')
        self.assertEqual(state['effectiveSource'], 'none')
        self.assertFalse(state['lyric']['visible'])

    def test_hysteresis_holds_video_side_after_missing_lyrics(self):
        self.state['videoFader'] = 1
        self.assertEqual(self.project()['autoSide'], 'B')
        self.state['videoFader'] = .5
        self.assertEqual(self.project()['autoSide'], 'B')
        self.state['selectedSource'] = 'A'
        self.assertEqual(self.project()['effectiveSource'], 'A')

    def test_centered_serato_only_uses_a_single_observed_loaded_deck(self):
        self.state.update(videoFader=.5, autoSide=None)
        self.assertEqual(self.project()['effectiveSource'], 'A')
        self.assertEqual(self.state['selection']['selectionBasis'], 'single-deck')
        self.raw['B']['path'] = 'also loaded'
        self.assertEqual(self.project()['effectiveSource'], 'none')
        self.raw['B']['path'] = ''
        self.state.update(autoLyrics=False)
        self.assertEqual(self.project()['effectiveSource'], 'A')
        self.state.update(autoLyrics=True, selectedSource='B')
        self.assertEqual(self.project()['effectiveSource'], 'none')
        self.state.update(selectedSource='auto')
        self.raw.pop('B')
        self.assertEqual(self.project()['effectiveSource'], 'none')

    def test_expired_fader_or_file_replacement_hides_lyrics(self):
        self.assertTrue(self.project()['lyric']['visible'])
        self.state['faderValidUntilNs'] = self.now - 1
        self.assertFalse(self.project()['lyric']['visible'])
        self.state.update(faderValidUntilNs=self.now + 350_000_000, videoFader=0)
        self.path.unlink()
        self.assertFalse(self.project()['lyric']['visible'])

    def test_reverse_has_true_observed_position_but_no_lyrics(self):
        self.raw['A']['speed'] = -1
        state = self.project()
        self.assertEqual(state['deckA']['positionText'], '00:01.250')
        self.assertFalse(state['lyric']['visible'])
        self.assertEqual(state['selection']['reasonCode'], 'clock_reverse')

    def test_estimated_ktv_wipe_tracks_pause_speed_seek_and_expiry(self):
        self.state['style'] = traditional_style(DEFAULT_STYLE)
        self.timeline['quality'] = 'sentence'
        self.raw['A'].update(positionMs=1250, speed=0, playing=False)
        paused = self.project(self.now + 50_000_000)['lyric']
        self.assertEqual(paused, self.project(self.now + 200_000_000)['lyric'])
        self.assertEqual(paused['progress'], .25)
        self.assertEqual(paused['quality'], 'sentence')
        self.raw['A'].update(speed=1.1, playing=True)
        self.assertAlmostEqual(self.project(self.now + 200_000_000)['lyric']['progress'], .47)
        self.raw['A'].update(positionMs=1750, speed=0, playing=False)
        self.assertAlmostEqual(self.project(self.now + 200_000_000)['lyric']['progress'], .75)
        self.raw['A']['positionMs'] = 1100
        self.assertAlmostEqual(self.project(self.now + 200_000_000)['lyric']['progress'], .1)
        self.assertFalse(self.project(self.now + 350_000_001)['lyric']['visible'])


if __name__ == '__main__':
    unittest.main()
