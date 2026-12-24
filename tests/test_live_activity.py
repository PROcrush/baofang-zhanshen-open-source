"""App Nap activity tests. No UI, live bridge, music or runtime files."""
import gc
import sys
import unittest
from unittest.mock import call, patch

from app import live_activity


class LiveActivityTests(unittest.TestCase):
    def setUp(self):
        platform = patch.object(live_activity.sys, 'platform', 'darwin')
        platform.start()
        self.addCleanup(platform.stop)
        foundation = patch.object(live_activity, '_Foundation')
        self.foundation = foundation.start()
        self.addCleanup(foundation.stop)
        self.api = self.foundation.return_value
        self.activity = live_activity.LiveActivity('测试现场字幕')
        self.addCleanup(self.activity.close)

    def test_preserves_both_sleep_options(self):
        self.assertEqual(live_activity._OPTIONS & ((1 << 20) | (1 << 40)), 0)

    def test_scope_is_reusable(self):
        self.api.begin.side_effect = [21, 22]
        self.assertFalse(self.activity.active)
        self.activity.close()
        self.foundation.assert_not_called()
        for token in (21, 22):
            for _ in range(50):
                self.activity.set_active(True)
            self.assertTrue(self.activity.active)
            self.activity.set_active(False)
            self.activity.close()
            self.assertFalse(self.activity.active)
            self.api.end.assert_called_with(token)
        self.assertEqual(self.api.begin.call_args_list, [call('测试现场字幕')] * 2)
        self.assertEqual(self.api.end.call_args_list, [call(21), call(22)])

    def test_unavailable_framework_is_nonfatal_and_retries_next_session(self):
        self.foundation.side_effect = [OSError('unavailable'), self.api]
        with self.assertLogs(live_activity.__name__, 'WARNING') as logs:
            for _ in range(10):
                self.activity.set_active(True)
        self.assertEqual(len(logs.output), 1)
        self.assertFalse(self.activity.active)
        self.activity.close()
        self.api.end.assert_not_called()
        self.activity.set_active(True)
        self.assertTrue(self.activity.active)

    def test_registration_failure_returns_native_token(self):
        self.api.begin.return_value = 42
        with patch.object(live_activity, 'finalize', side_effect=RuntimeError('unavailable')):
            with self.assertLogs(live_activity.__name__, 'WARNING'):
                self.activity.set_active(True)
        self.assertFalse(self.activity.active)
        self.api.end.assert_called_once_with(42)

    def test_cleanup_after_failed_end(self):
        self.api.end.side_effect = RuntimeError('unavailable')
        self.activity.set_active(True)
        with self.assertLogs(live_activity.__name__, 'WARNING'):
            self.activity.close()
        self.assertFalse(self.activity.active)
        self.activity.close()
        self.api.end.assert_called_once()

    def test_abandoned_token_ends_once(self):
        self.api.begin.return_value = 42
        temporary = live_activity.LiveActivity('temporary')
        temporary.set_active(True)
        del temporary
        gc.collect()
        self.api.end.assert_called_once_with(42)

    def test_no_loading_on_other_platforms(self):
        with patch.object(live_activity.sys, 'platform', 'linux'):
            self.activity.set_active(True)
            self.assertFalse(self.activity.active)
            self.activity.close()
        self.foundation.assert_not_called()


@unittest.skipUnless(sys.platform == 'darwin', 'Foundation is macOS-only')
class NativeActivityTests(unittest.TestCase):
    def test_native_lifetimes_are_independent(self):
        control = live_activity.LiveActivity('测试现场进度')
        renderer = live_activity.LiveActivity('测试现场扫色')
        self.addCleanup(control.close)
        self.addCleanup(renderer.close)
        control.set_active(True)
        self.assertTrue(control.active)
        for _ in range(5):
            renderer.set_active(True)
            self.assertTrue(renderer.active)
            renderer.close()
            self.assertFalse(renderer.active)
            self.assertTrue(control.active)
        control.close()
        self.assertFalse(control.active)
