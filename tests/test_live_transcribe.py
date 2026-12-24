"""Offline recognition boundaries. All child I/O and model results are mocked."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from app.lyric_cache import lyric_source_label, portable_timeline
from app.storage import inspect_audio, timeline_needs_review, validate_timeline
from worker import live_transcribe as asr


def rows():
    return [{'startMs': 1000 + n * 3000, 'endMs': 3000 + n * 3000, 'text': text}
            for n, text in enumerate(('第一段时码测试', '第二段句子检查', '第三段数据校验'))]


class OfflineTransferTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / 'test.mp3'
        self.path.write_bytes(b'not audio')
        self.track = inspect_audio(self.path)

    def test_verified_file_with_fenced_decoder_and_private_environment(self):
        marker = b'x' * 320000
        with patch.object(asr, '_interpreter', return_value='/installed/python'), \
                patch('worker.studio_render.find_ffmpeg', return_value='/installed/ffmpeg'), \
                patch.object(asr, '_run', side_effect=[marker, json.dumps(rows()).encode()]) as run:
            result = asr.transcribe(self.track)
        self.assertEqual(len(run.call_args_list), 2)
        decoder, recognize = [call.args for call in run.call_args_list]
        argv = decoder[0]
        self.assertEqual(argv[argv.index('-protocol_whitelist') + 1], 'file')
        self.assertEqual(argv[argv.index('-format_whitelist') + 1], 'aiff,flac,mov,mp3,ogg,wav')
        self.assertEqual(argv[argv.index('-i') + 1], str(self.path))
        self.assertEqual(recognize[0][:3], ['/installed/python', '-I', '-B'])
        self.assertNotIn(str(self.path), recognize[0])
        self.assertIs(recognize[-1], marker)
        self.assertNotIn(str(self.path), json.dumps(result))
        saved = portable_timeline(result)
        validate_timeline(saved, self.track['versionId'], 10000)
        self.assertTrue(timeline_needs_review(saved))
        self.assertEqual(lyric_source_label(saved), '本地识别')
        self.assertFalse(saved['acousticAccuracyVerified'])
        self.assertEqual(saved['quality'], 'sentence')

    def test_rejects_nonfiles_wrong_types_links_and_outdated_identity(self):
        link = self.root / 'link.mp3'
        link.symlink_to(self.path)
        unsupported = self.root / 'test.m3u'
        unsupported.write_bytes(b'not a playlist')
        with patch.object(asr, '_interpreter', side_effect=AssertionError('must not launch')):
            for path in ('https://example.invalid/track.mp3', 'relative.mp3', str(self.root),
                         str(unsupported), str(link), str(self.root / 'missing.mp3')):
                self.assertIsNone(asr.transcribe(dict(self.track, path=path)))
            self.assertIsNone(asr.transcribe(dict(self.track, versionId='demo:A')))
            self.assertIsNone(asr.transcribe(self.track, cancelled=lambda: True))
            self.path.write_bytes(b'a changed file')
            self.assertIsNone(asr.transcribe(self.track))

    def test_changed_after_decode_abstains(self):
        def changed(*args):
            if len(args) == 3:
                return b'x' * 320000
            self.path.write_bytes(b'a changed file')
            return json.dumps(rows()).encode()
        with patch.object(asr, '_interpreter', return_value='/installed/python'), \
                patch('worker.studio_render.find_ffmpeg', return_value='/installed/ffmpeg'), \
                patch.object(asr, '_run', side_effect=changed):
            self.assertIsNone(asr.transcribe(self.track))

    def test_missing_optional_runtime_and_model_links_fail_closed(self):
        root = self.root / 'runtime'
        with patch.object(asr, '_runtime', return_value=root), \
                patch.object(asr, '_run', side_effect=AssertionError('must not launch')):
            self.assertIsNone(asr.transcribe(self.track))
            python = root / '.venv/bin/python'
            python.parent.mkdir(parents=True)
            python.write_bytes(b'placeholder')
            python.chmod(0o700)
            (root / 'models').mkdir()
            for name in asr.MODELS:
                (root / 'models' / name).write_bytes(b'placeholder')
            self.assertEqual(asr._interpreter(), str(python))
            model = root / 'models' / asr.MODELS[0]
            model.unlink()
            model.symlink_to(self.path)
            self.assertIsNone(asr.transcribe(self.track))

    def test_cancellation_reaps_child_without_inheriting_environment(self):
        with patch.dict(os.environ, {'DYLD_INSERT_LIBRARIES': 'unwanted', 'PYTHONHOME': 'unwanted'}), \
                patch.object(asr.subprocess, 'Popen') as launch:
            child = launch.return_value.__enter__.return_value
            child.communicate.side_effect = subprocess.TimeoutExpired('worker', .2)
            child.poll.return_value = None
            states = iter((False, False, True))
            self.assertIsNone(asr._run(['worker'], 30, lambda: next(states), b'input'))
            env = launch.call_args.kwargs['env']
            self.assertFalse(any(key.startswith(('PYTHON', 'DYLD')) for key in env))
            child.kill.assert_called_once()
            child.wait.assert_called_once()

    def test_token_times_bound_draft_and_ignore_context(self):
        tokens = list('首检测片段，继续检查尾')
        stamps = [0, .3, .5, .7, .9, 1.1, 1.2, 1.4, 1.6, 1.8, 2.5]
        draft = asr._lines(tokens, stamps, 1000, 1200, 3100)
        self.assertEqual([row['text'] for row in draft], ['检测片段', '继续检查'])
        self.assertGreaterEqual(draft[0]['startMs'], 1200)
        self.assertLessEqual(draft[-1]['endMs'], 3100)
        self.assertEqual(asr._lines(tokens, [], 0, 0, 2000), [])

    def test_sparse_repetitive_mistimed_and_background_results_abstain(self):
        for text in ('', '纯', '谢谢观看', '啊啊呀啦呀', '欢迎欢迎欢迎', 'music', '...'):
            self.assertFalse(asr._plausible(text, 2200))
        for result in ([], rows()[:1], [rows()[0]] * 10):
            self.assertIsNone(asr._timeline(self.track, result, 10000))
        self.assertIsNone(asr._timeline(self.track, rows(), 200000))
        self.assertIsNone(asr._timeline(dict(self.track, durationMs=9000), rows(), 10000))


if __name__ == '__main__':
    unittest.main()
