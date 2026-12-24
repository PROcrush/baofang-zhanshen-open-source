"""Offline Serato integration using only temporary, silent WAVs and test captions."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from functools import wraps
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QObject, QProcess

from app.automatic_lyrics import AutomaticLyrics, publish, wanted
from app.clock import monotonic_ns
from app.controller import Controller, initial_state, project_state
from app.local_subtitles import load_local_timeline
from app.serato_adapter import adapt_serato_frame, assign_serato_lyric_versions
from app.storage import Library, inspect_audio

ROOT = Path(__file__).resolve().parents[1]
CAPTIONS = """[00:00.000]Local audio test
[00:01.000]第一项检查完成
[00:02.000]测试窗口显示在左测
[00:03.000]第二项检查完成
"""


def silent_track(folder, frames=40000):
    folder.mkdir()
    path = folder / '离线测试.wav'
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        audio.writeframes(bytes(2 * frames))
    path.with_suffix('.lrc').write_text(CAPTIONS, encoding='utf-8')
    path.with_suffix('.txt').write_text(
        CAPTIONS.replace('左测', '左侧').replace('00:02', '02:00'), encoding='utf-8')
    return inspect_audio(path)


def isolated_qt_test(method):
    # A QCoreApplication in the discovery process would prevent later GUI
    # tests from creating a QApplication. Only the child runs the event loop.
    @wraps(method)
    def run(self):
        if __name__ == '__main__':
            return method(self)
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), f'{type(self).__name__}.{method.__name__}'],
            cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT)),
            capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    return run


class LiveOwner(QObject):
    refresh_library = Controller.refresh_library

    def __init__(self, runtime):
        super().__init__()
        self.root = ROOT
        self.runtime = runtime
        self.library = Library(runtime)
        self.timelines = {}
        self.file_proofs = {}
        self._serato_indexed_proofs = {}
        self.preparation = SimpleNamespace(offline_only=True)
        self.shutting_down = False
        self._state = initial_state()
        self._state.update(mode='serato', inputMode='serato', selectedSource='A', bridgeEpoch='live:1')
        self.sequence = 0
        self._serato_lyric_versions = {}

    def observe(self, a=None, b=None):
        self.sequence += 1
        now = monotonic_ns()
        frame = dict(type='serato_frame', mode='serato', protocolVersion=1, epoch=self._state['bridgeEpoch'],
                     sequence=self.sequence, capturedNs=now, validUntilNs=now + 350_000_000,
                     producerVerified=True, fader=dict(normalized=.5, left_deck_index=0, right_deck_index=1),
                     decks=[dict(deck_index=i, source_identity=i + 1, audio_path=t['path'] if t else '',
                                 position_seconds=2.25, velocity=0.) for i, t in enumerate((a, b))])
        self.raw = adapt_serato_frame(frame, self._serato_indexed_proofs | self.file_proofs)
        assign_serato_lyric_versions(self.raw, self._serato_lyric_versions, self.timelines)

    def refresh_offline_library(self):
        pass  # No preparation panel in the test owner.


class AutomaticLyricsTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.owner = LiveOwner(self.folder / 'runtime')
        self.addCleanup(self.owner.library.close)
        self.track = silent_track(self.folder / 'a')
        self.key = self.track['versionId']
        self.owner.file_proofs[self.track['path']] = self.track
        self.owner.observe(self.track)
        path = Path(self.track['path']).with_suffix('.lrc')
        self.reply = {'timeline': dict(load_local_timeline(path, self.track), provider='local-sidecar')}

    def test_only_fresh_verified_missing_serato_tracks_are_wanted(self):
        owner = self.owner
        owner._serato_indexed_proofs = owner.file_proofs
        owner.file_proofs = {}
        deck = owner.raw['A']
        now = deck['capturedNs']
        self.assertEqual(wanted(owner, now), {self.key: self.track})
        self.assertFalse(wanted(owner, now - 1))
        self.assertFalse(wanted(owner, deck['validUntilNs'] + 1))
        for item, field, value in (
                (owner._state, 'mode', 'replay'), (owner._state, 'mode', 'rekordbox'),
                (owner._state, 'bridgeRunning', False), (owner._state, 'autoLyrics', False),
                (deck, 'identityReady', False), (deck, 'lyricMatchReason', 'ambiguous'),
                (deck, 'lyricMatchReason', 'duration_mismatch')):
            with self.subTest(field=field, value=value):
                previous = item[field]
                item[field] = value
                self.assertFalse(wanted(owner, now))
                item[field] = previous
        owner.shutting_down = True
        self.assertFalse(wanted(owner, now))

    def test_late_result_after_expiration_switch_or_file_replacement_is_discarded(self):
        owner = self.owner
        owner.raw['A']['validUntilNs'] = monotonic_ns() - 1
        self.assertFalse(publish(owner, self.track, self.reply))
        other = silent_track(self.folder / 'b', 44000)
        owner.file_proofs[other['path']] = other
        owner.observe(other)
        self.assertFalse(publish(owner, self.track, self.reply))
        owner.observe(self.track)
        Path(self.track['path']).write_bytes(Path(other['path']).read_bytes())
        self.assertFalse(publish(owner, self.track, self.reply))
        self.assertFalse(owner.timelines)
        self.assertFalse(owner.library.tracks())
        self.assertFalse(owner.library.lyric_revisions(self.key))

    def test_manual_edit_wins_even_before_memory_refresh(self):
        owner = self.owner
        manual = load_local_timeline(Path(self.track['path']).with_suffix('.lrc'), self.track)
        manual['segments'][0]['text'] = '人工选择的版本'
        owner.library.add_track(self.track)
        revision = owner.library.add_timeline(manual, self.track)
        owner.observe(self.track)
        self.assertFalse(publish(owner, self.track, self.reply))
        self.assertEqual(owner.library.timeline(self.key), manual)
        self.assertEqual([r['revisionId'] for r in owner.library.lyric_revisions(self.key)], [revision])
        owner.timelines[self.key] = manual
        self.assertFalse(wanted(owner, monotonic_ns()))

    def test_wrong_version_or_duration_cannot_create_a_partial_library_entry(self):
        for change in ({'versionId': 'sha256:' + 'a' * 64}, {'durationMs': self.track['durationMs'] + 300}):
            with self.subTest(change=change):
                self.owner.observe(self.track)
                invalid = dict(self.reply['timeline'], **change)
                with self.assertRaises(ValueError):
                    publish(self.owner, self.track, {'timeline': invalid})
                self.assertFalse(self.owner.library.tracks())
                self.assertFalse(self.owner.library.lyric_revisions(self.key))
                self.assertFalse(self.owner.timelines)

    def test_inbox_collision_added_to_library_while_worker_is_running(self):
        inbox = dict(self.reply['timeline'], provider='local-inbox')
        other = silent_track(self.folder / 'b', 44000)
        self.owner.library.add_track(other)
        self.owner.observe(self.track)
        self.assertFalse(publish(self.owner, self.track, {'timeline': inbox}))
        self.assertIsNone(self.owner.library.get_track(self.key))
        self.assertIsNone(self.owner.library.timeline(self.key))
        self.assertFalse(self.owner.timelines)

    def test_inbox_collision_on_other_deck_does_not_block_adjacent_sidecar(self):
        owner = self.owner
        other = silent_track(self.folder / 'b', 44000)
        owner.file_proofs[other['path']] = other
        owner.observe(self.track, other)
        inbox = dict(self.reply['timeline'], provider='local-inbox')
        self.assertFalse(publish(owner, self.track, {'timeline': inbox}))
        self.assertFalse(owner.library.tracks())
        self.assertTrue(publish(owner, self.track, self.reply))
        self.assertEqual(owner.raw['A']['lyricMatchReason'], 'exact')
        self.assertEqual(owner.raw['B']['lyricMatchReason'], 'missing')
        self.assertEqual(wanted(owner, monotonic_ns()), {other['versionId']: other})

    @isolated_qt_test
    def test_expired_or_reconnected_worker_clears_status_and_allows_fresh_frames(self):
        owner = self.owner
        jobs = AutomaticLyrics(owner)
        self.addCleanup(jobs.shutdown)
        jobs.timer.stop()
        for reason in ('expired', 'reconnected'):
            with self.subTest(reason=reason):
                owner.observe(self.track)
                jobs.poll()
                process = jobs.active[self.key]['process']
                if reason == 'expired':
                    owner.raw['A']['validUntilNs'] = monotonic_ns() - 1
                else:
                    owner._state['bridgeEpoch'] = 'live:2'
                self.assertTrue(process.waitForFinished(10000))
                self.assertEqual(process.exitCode(), 0)
                self.assertFalse(owner.library.tracks())
                self.assertFalse(owner._state['lyricJobs'])
        owner.observe(self.track)
        jobs.poll()
        self.assertIn(self.key, jobs.active)
        jobs.shutdown()
        self.assertFalse(jobs.active)
        self.assertFalse(owner._state['lyricJobs'])
        self.assertFalse(owner.library.tracks())

    @isolated_qt_test
    def test_offline_worker_cancel_restart_and_activate_once_for_both_decks(self):
        owner = self.owner
        jobs = AutomaticLyrics(owner)
        self.addCleanup(jobs.shutdown)
        jobs.timer.stop()
        owner.observe(self.track)
        jobs.poll()
        cancelled = jobs.active[self.key]['process']
        self.assertTrue(cancelled.waitForStarted(3000))
        owner.observe()
        jobs.poll()
        self.assertFalse(jobs.active)
        self.assertFalse(owner._state['lyricJobs'])
        # A late callback from the cancelled job must not clear its replacement.
        owner.observe(self.track, self.track)
        jobs.poll()
        process = jobs.active[self.key]['process']
        self.assertIsNot(cancelled, process)
        cancelled.waitForFinished(3000)
        self.assertEqual(cancelled.state(), QProcess.ProcessState.NotRunning)
        self.assertFalse(owner.library.tracks())
        owner.observe(self.track, self.track)
        jobs.poll()
        self.assertIs(jobs.active[self.key]['process'], process)
        self.assertEqual(list(owner._state['lyricJobs']), [self.key])
        deadline = time.monotonic() + 20
        while jobs.active and time.monotonic() < deadline:
            owner.observe(self.track, self.track)
            QCoreApplication.processEvents()
            time.sleep(.01)
        self.assertFalse(jobs.active)
        self.assertFalse(owner._state['lyricJobs'])
        timeline = owner.timelines[self.key]
        self.assertEqual(timeline['provider'], 'local-sidecar')
        self.assertEqual(timeline['segments'][0]['text'], 'Local audio test')
        self.assertEqual(timeline['segments'][2]['originalText'], '测试窗口显示在左测')
        self.assertEqual([s['startMs'] for s in timeline['segments']], [0, 1000, 2000, 3000])
        self.assertTrue(timeline['correction']['automaticSearch'])
        self.assertFalse(timeline['acousticAccuracyVerified'])
        owner.observe(self.track, self.track)
        jobs.poll()
        self.assertFalse(jobs.active)
        for deck in owner.raw.values():
            self.assertEqual(deck['lyricVersionId'], self.key)
            self.assertEqual(deck['lyricMatchReason'], 'exact')
        clock = SimpleNamespace(estimate=lambda deck, now: (deck['positionMs'], 0))
        state = project_state(owner._state, owner.raw, owner.timelines, clock, monotonic_ns())
        self.assertEqual(state['deckA']['autoFixed'], 1)
        self.assertEqual(state['lyric']['text'], '测试窗口显示在左侧')
        reopened = Library(owner.runtime)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.timeline(self.key), timeline)
        self.assertTrue(reopened.offline_tracks()[0]['offlineReady'])
        self.assertEqual([r['active'] for r in reopened.lyric_revisions(self.key)], [True])


if __name__ == '__main__':
    app = QCoreApplication([])
    unittest.main()
