"""Hold a process-local App Nap assertion only while live captions need it."""
import ctypes as C
from contextlib import contextmanager
import logging
import sys
from threading import Lock
from weakref import finalize


# Foundation/NSProcessInfo.h. Keep both idle sleep and display sleep allowed.
_USER_INITIATED_ALLOWING_IDLE_SYSTEM_SLEEP = 0x00FFFFFF & ~(1 << 20)
_LATENCY_CRITICAL = 0xFF00000000
_OPTIONS = _USER_INITIATED_ALLOWING_IDLE_SYSTEM_SLEEP | _LATENCY_CRITICAL
_LOG = logging.getLogger(__name__)


class _Foundation:
    """Minimal Foundation binding, including for readers without Qt or PyObjC."""

    def __init__(self):
        self.foundation = C.CDLL('/System/Library/Frameworks/Foundation.framework/Foundation')
        self.objc = C.CDLL('/usr/lib/libobjc.A.dylib')
        ptr = C.c_void_p
        lookup = C.CFUNCTYPE(ptr, C.c_char_p)(('objc_getClass', self.objc))
        self.selector = C.CFUNCTYPE(ptr, C.c_char_p)(('sel_registerName', self.objc))

        # Each selector needs its real, nonvariadic ABI on Apple Silicon.
        def send(result, *args):
            return C.CFUNCTYPE(result, ptr, ptr, *args)(('objc_msgSend', self.objc))

        self.object = send(ptr)
        self.string = send(ptr, C.c_char_p)
        self.start = send(ptr, C.c_uint64, ptr)
        self.finish = send(None, ptr)
        self.drain = send(None)
        self.retain = C.CFUNCTYPE(ptr, ptr)(('objc_retain', self.objc))
        self.release = C.CFUNCTYPE(None, ptr)(('objc_release', self.objc))
        self.pool = lookup(b'NSAutoreleasePool')
        self.strings = lookup(b'NSString')
        self.info = lookup(b'NSProcessInfo')
        if not (self.pool and self.strings and self.info):
            raise RuntimeError('Foundation classes unavailable')

    @contextmanager
    def _process(self):
        pool = self.object(self.pool, self.selector(b'new'))
        try:
            yield self.object(self.info, self.selector(b'processInfo'))
        finally:
            self.drain(pool, self.selector(b'drain'))

    def begin(self, reason):
        with self._process() as process:
            name = self.string(self.strings, self.selector(b'stringWithUTF8String:'), reason.encode('utf-8'))
            if not name:
                raise RuntimeError('Invalid activity reason')
            token = self.start(process, self.selector(b'beginActivityWithOptions:reason:'), _OPTIONS, name)
            if not token:
                raise RuntimeError('NSProcessInfo did not return an activity')
            # The returned object is autoreleased. Own a reference until end().
            return self.retain(token)

    def end(self, token):
        try:
            with self._process() as process:
                self.finish(process, self.selector(b'endActivity:'), token)
        finally:
            self.release(token)


def _end(api, token):
    try:
        api.end(token)
    except Exception:
        _LOG.warning('无法结束现场字幕后台活动', exc_info=True)


class LiveActivity:
    """Reversible protection for one live session, independent of window visibility."""

    def __init__(self, reason: str):
        self._reason = reason
        self._lock = Lock()
        self._api = None
        self._finalizer = None
        self._requested = False

    @property
    def active(self) -> bool:
        with self._lock:
            return self._finalizer is not None and self._finalizer.alive

    def set_active(self, enabled: bool) -> None:
        if sys.platform != 'darwin':
            return
        with self._lock:
            if self._requested == bool(enabled):
                return
            self._requested = bool(enabled)
            if not enabled:
                if self._finalizer is not None:
                    self._finalizer()
                    self._finalizer = None
                return
            try:
                if self._api is None:
                    self._api = _Foundation()
                token = self._api.begin(self._reason)
                try:
                    self._finalizer = finalize(self, _end, self._api, token)
                except Exception:
                    _end(self._api, token)
                    raise
            except Exception:
                # Fail open. Retry on the next session, never on every frame.
                _LOG.warning('无法启用现场字幕后台活动', exc_info=True)

    def close(self) -> None:
        self.set_active(False)
