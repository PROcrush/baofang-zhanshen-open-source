"""Serato-only preparation. The controller owns the sole library writer."""
import json
import sqlite3
import sys
import unicodedata
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer

from app.clock import monotonic_ns
from app.messages import validate_program_timelines
from app.serato_adapter import proof_is_current
from app.storage import validate_timeline


def wanted(owner, now):
    state = owner._state
    if (owner.shutting_down or state['mode'] != 'serato' or not state.get('bridgeRunning')
            or not state.get('autoLyrics')):
        return {}
    pending = {}
    for deck in owner.raw.values():
        if (not deck.get('identityReady') or deck.get('lyricMatchReason') != 'missing'
                or not deck['capturedNs'] <= now <= deck['validUntilNs']):
            continue
        key = deck['versionId']
        path = deck['identityProof']['path']
        track = owner.file_proofs.get(path) or owner._serato_indexed_proofs.get(path)
        if (key not in owner.timelines and track and track['versionId'] == key and
                proof_is_current(track, deck['path'])):
            pending[key] = track
    return pending


def collision(owner, track, *, check_library=False):
    def name(path):
        return unicodedata.normalize('NFC', Path(path).name).casefold()
    if check_library and any(version != track['versionId'] and name(path) == name(track['path'])
                             for path, version in owner.library.bindings().items()):
        return True
    return any(d.get('path') and d['versionId'] != track['versionId']
               and name(d['path']) == name(track['path']) for d in owner.raw.values())


def publish(owner, track, result):
    """Never promote a stale result over a switched deck, cache or manual edit."""
    key = track['versionId']
    if (wanted(owner, monotonic_ns()).get(key) != track or
            not proof_is_current(track, track['path']) or owner.library.timeline(key) is not None):
        return False
    timeline = result['timeline']
    validate_timeline(timeline, key, track.get('durationMs'))
    validate_program_timelines({key: timeline}, bounded=True)
    if timeline.get('provider') == 'local-inbox' and collision(owner, track, check_library=True):
        return False
    owner.library.add_track(track)
    owner.library.add_timeline(timeline, track)
    owner.timelines[key] = timeline
    owner.refresh_library()
    return True


class AutomaticLyrics(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.active = {}
        self.stopped = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(300)

    def poll(self):
        pending = wanted(self.owner, monotonic_ns())
        offline = self.owner.preparation.offline_only
        for key, job in list(self.active.items()):
            if (job['track'] != pending.get(key) or job['offline'] != offline
                    or job['epoch'] != self.owner._state.get('bridgeEpoch')):
                self.cancel(key)
        for key, (track, mode, _) in list(self.stopped.items()):
            if track != pending.get(key) or mode != offline:
                del self.stopped[key]
        for key, track in pending.items():
            if key not in self.active and key not in self.stopped:
                self.start(track, offline)
        self.update_status()

    def update_status(self):
        status = {key: job['phase'] for key, job in self.active.items()}
        status.update({key: entry[2] for key, entry in self.stopped.items()})
        self.owner._state['lyricJobs'] = status

    def start(self, track, offline):
        key = track['versionId']
        process = QProcess(self)
        process.setWorkingDirectory(str(self.owner.root))
        job = dict(track=track, offline=offline, epoch=self.owner._state.get('bridgeEpoch'),
                   process=process, phase='local', result=None)
        self.active[key] = job
        timer = QTimer(process)
        timer.setSingleShot(True)
        timer.setInterval(120_000)

        def read():
            while process.canReadLine() and self.active.get(key) is job:
                try:
                    response = json.loads(bytes(process.readLine()))
                    phase = response['phase']
                    if phase in ('local', 'checking', 'listening'):
                        job['phase'] = phase
                        self.update_status()
                    elif phase in ('ready', 'missing', 'changed', 'failed'):
                        job['result'] = response
                except (ValueError, KeyError, TypeError):
                    job['result'] = None

        def finish(code, *_):
            if self.active.get(key) is not job:
                return
            timer.stop()
            read()
            self.active.pop(key)
            process.deleteLater()
            if (offline != self.owner.preparation.offline_only or job['epoch'] != self.owner._state.get('bridgeEpoch')
                    or wanted(self.owner, monotonic_ns()).get(key) != track):
                self.update_status()
                return
            reply = job['result'] if not code else None
            phase = reply['phase'] if reply else 'failed'
            if phase == 'ready':
                try:
                    if not publish(self.owner, track, reply):
                        phase = 'changed'
                except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                    phase = 'failed'
            if phase != 'ready' and wanted(self.owner, monotonic_ns()).get(key) == track:
                self.stopped[key] = (track, offline, phase)
            self.update_status()

        timer.timeout.connect(process.kill)
        process.readyReadStandardOutput.connect(read)
        process.finished.connect(finish)
        process.errorOccurred.connect(lambda err: finish(1) if err == QProcess.ProcessError.FailedToStart else None)
        request = dict(track=dict(track, ambiguousFilename=collision(self.owner, track)),
                       runtime=str(self.owner.runtime), offline=offline)
        timer.start()
        process.start(sys.executable, ['-m', 'worker.live_lyrics'])
        process.write(json.dumps(request, ensure_ascii=False).encode())
        process.closeWriteChannel()

    def cancel(self, key, wait=False):
        process = self.active.pop(key)['process']
        process.kill()
        if wait:
            process.waitForFinished(1000)
        if process.state() == QProcess.ProcessState.NotRunning:
            process.deleteLater()
        else:
            process.finished.connect(process.deleteLater)

    def shutdown(self):
        self.timer.stop()
        for key in list(self.active):
            self.cancel(key, wait=True)
        self.stopped.clear()
        self.update_status()
