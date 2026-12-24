"""Exercise the index queue without starting a DJ bridge or reading a music library."""
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QProcess, QTimer

from app.controller import Controller
from app.serato_adapter import file_signature
from test_controller_modes import FakeBridge, FakeSignal, NOW, live_frame


class Harness(QObject):
    index_audio = Controller.index_audio
    start_next_index = Controller.start_next_index
    read_bridge = Controller.read_bridge

    def __init__(self, root):
        super().__init__()
        self.root = root
        self._state = dict(mode='serato', bridgeRunning=True)
        self.shutting_down = False
        self.jobs, self.index_queue, self.index_pending = [], [], {}
        self.file_proofs, self.file_errors, self.failed_file_signatures = {}, {}, {}
        self.timelines, self._serato_lyric_versions, self.raw = {}, {}, {}
        self.bridge, self.stateChanged = FakeBridge(), FakeSignal()
        self.library = Mock()
        self.library.timeline.return_value = None
        self.notice, self.refresh_library, self.refresh_preparation = Mock(), Mock(), Mock()


class ControlledWorker(QProcess):
    """Emit real Qt signals, but let the test choose the order."""
    running = False
    killed = False

    def start(self):
        self.running = True

    def state(self):
        return QProcess.ProcessState.Running if self.running else QProcess.ProcessState.NotRunning

    def kill(self):
        self.killed = True

    def succeed(self):
        self.running = False
        self.finished.emit(0, QProcess.ExitStatus.NormalExit)

    def readAllStandardOutput(self):
        path = self.arguments()[-1]
        proof = dict(zip(('size', 'mtimeNs', 'inode', 'ctimeNs', 'device'), file_signature(path)))
        proof.update(path=path, versionId='test:' + Path(path).name)
        return json.dumps(dict(ok=True, track=proof)).encode()


class IndexGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.h = Harness(Path(temp.name).resolve())
        self.first, self.second = (self.h.root / name for name in ('first.wav', 'second.wav'))
        for path in (self.first, self.second):
            path.write_bytes(b'index-test')
        self.errors = []

    def tearDown(self):
        # Drain this harness's deferred worker deletion before its QObject
        # parent is released by unittest, just as a running Qt event loop does.
        self.app.processEvents()
        for worker in self.h.findChildren(QProcess):
            self.app.sendPostedEvents(worker, QEvent.Type.DeferredDelete)

    def test_real_failed_launch_clears_pending_and_notifies_once(self):
        with patch('app.controller.sys', SimpleNamespace(executable=str(self.h.root / 'missing-python'))):
            self.h.index_audio(self.first, error_callback=self.errors.append)
            deadline = time.monotonic() + 2
            while self.h.jobs and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.005)
        self.assertFalse(self.h.jobs or self.h.index_pending)
        self.assertEqual(len(self.errors), 1)
        self.assertIn('无法启动', self.errors[0])
        self.assertEqual(self.h.library.record_job.call_args.args[1], 'failed')
        self.assertFalse(self.h.file_proofs)

    @patch('app.controller.QProcess', ControlledWorker)
    def test_start_exception_clears_queue_and_manual_retry_can_succeed(self):
        with patch.object(ControlledWorker, 'start', side_effect=OSError('launch unavailable')):
            self.h.index_audio(self.first, error_callback=self.errors.append)
        self.assertEqual(self.errors, ['launch unavailable'])
        self.assertFalse(self.h.index_pending or self.h.jobs)
        self.h.index_audio(self.first)
        self.h.jobs[0].succeed()
        self.assertFalse(self.h.file_errors or self.h.failed_file_signatures)
        self.assertEqual(list(self.h.file_proofs), [str(self.first)])

    @patch('app.controller.QProcess', ControlledWorker)
    def test_timeout_moves_queue_forward_and_ignores_late_success(self):
        self.h.index_audio(self.first, error_callback=self.errors.append)
        self.h.index_audio(self.second)
        worker, = self.h.jobs
        timer = worker.findChild(QTimer)
        self.assertTrue(timer.isActive() and timer.isSingleShot())
        self.assertGreater(timer.interval(), 30_000)
        timer.timeout.emit()
        self.assertTrue(worker.killed)
        self.assertFalse(timer.isActive())
        self.assertIn('超时', self.errors[0])
        self.app.processEvents()
        next_worker, = self.h.jobs
        self.assertEqual(next_worker.arguments()[-1], str(self.second))
        worker.succeed()
        self.assertEqual(len(self.errors), 1)
        self.assertFalse(self.h.file_proofs)
        self.assertEqual(self.h.jobs, [next_worker])
        next_worker.succeed()
        self.assertFalse(self.h.jobs or self.h.index_pending)
        self.assertEqual(list(self.h.file_proofs), [str(self.second)])

    @patch('app.controller.QProcess', ControlledWorker)
    def test_alias_failure_is_visible_and_only_changed_file_retries(self):
        alias = self.h.root / 'alias.wav'
        alias.symlink_to(self.first)

        def observe(sequence):
            message = live_frame()
            message['sequence'] = sequence
            message['decks'][0]['audio_path'] = str(alias)
            message['decks'][1]['audio_path'] = str(self.first)
            self.h.bridge.queue(message)
            with patch('app.controller.monotonic_ns', return_value=NOW):
                self.h.read_bridge()

        observe(1)
        worker, = self.h.jobs
        self.assertEqual(list(self.h.index_pending), [str(self.first)])
        worker.running = False
        worker.errorOccurred.emit(QProcess.ProcessError.FailedToStart)
        observe(2)
        self.assertFalse(self.h.jobs)
        self.assertIn('无法启动', self.h.raw['A']['errorText'])
        self.assertEqual(self.h.raw['A']['errorText'], self.h.raw['B']['errorText'])
        self.assertFalse(self.h.library.record_job.called)
        self.first.write_bytes(b'replaced')
        observe(3)
        self.assertFalse(self.h.raw['A']['errorText'])
        retry, = self.h.jobs
        retry.succeed()
        observe(4)
        self.assertFalse(self.h.file_errors or self.h.failed_file_signatures)
        self.assertTrue(self.h.raw['A']['identityReady'])
        self.assertTrue(self.h.raw['B']['identityReady'])

    @patch('app.controller.QProcess', ControlledWorker)
    def test_shutdown_never_starts_next_worker(self):
        self.h.index_audio(self.first, error_callback=self.errors.append)
        self.h.index_audio(self.second)
        self.h.shutting_down = True
        self.h.jobs[0].succeed()
        self.app.processEvents()
        self.assertFalse(self.errors or self.h.file_proofs or self.h.jobs)
        self.assertEqual(len(self.h.index_queue), 1)


if __name__ == '__main__':
    unittest.main()
