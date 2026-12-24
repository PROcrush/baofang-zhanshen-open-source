"""Synthetic audio, ID3 tags and timed subtitles only. No service access."""
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from app.lyric_cache import lyric_source_label
from app.storage import Library, inspect_audio
from worker.index_audio import inspect_indexed_audio
from worker.local_lyric_sources import find_local_timeline


def make_silence(path, frames=32000):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * frames)
    return inspect_audio(path)


class LocalLyricSourcesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.audio = self.root / '演出版.wav'
        self.track = make_silence(self.audio)
        self.runtime = self.root / 'runtime'
        self.inbox = self.runtime / 'lyrics-inbox'
        self.lrc = self.audio.with_suffix('.lrc')
        self.srt = self.audio.with_suffix('.srt')
        self.srt_text = '1\n00:00:00,500 --> 00:00:01,500\n测试\n'
        self.enterContext(patch('socket.socket', side_effect=AssertionError('no network')))

    def find(self, track=None):
        return find_local_timeline(self.track if track is None else track, self.runtime)

    def test_sidecar_uses_actual_identity_and_preserves_word_times(self):
        source = '[00:00.500]<00:00.500>测<00:01.000>试\n[00:01.500]\n'
        self.lrc.write_text(source, encoding='utf-8-sig')
        track = inspect_indexed_audio(str(self.audio))
        result = self.find(track)
        self.assertEqual(result['versionId'], track['versionId'])
        self.assertEqual(result['durationMs'], 4000)
        self.assertEqual(result['provider'], 'local-sidecar')
        self.assertEqual(result['quality'], 'word')
        self.assertEqual(result['segments'][0]['words'][1], {'text': '试', 'startMs': 1000, 'endMs': 1500})
        self.assertFalse(result['acousticAccuracyVerified'])
        self.assertEqual(lyric_source_label(result), '导入字幕')
        self.assertFalse(self.runtime.exists())
        self.assertEqual(self.lrc.read_text(encoding='utf-8-sig'), source)

    def test_identical_sources_are_one_candidate_but_conflicts_need_manual_review(self):
        self.lrc.write_text('[00:00.500]测试\n[00:01.500]\n')
        self.srt.write_text(self.srt_text)
        self.assertEqual(self.find()['quality'], 'sentence')
        self.srt.write_text(self.srt_text.replace('测试', '其他'))
        self.assertIsNone(self.find())

    def test_reject_bad_encoding_untimed_empty_invisible_or_out_of_range(self):
        for data in (b'', b'[00:00.50]\x81\xfd', b'untimed', b'[00:01.00]\n',
                     '[00:01.00]\ufffd'.encode(), '[00:01.00]\u200b'.encode(),
                     b'[00:06.50]late', b'[00:00.00]A\n[00:00.00]B'):
            with self.subTest(data=data):
                self.lrc.write_bytes(data)
                self.assertIsNone(self.find())
        self.lrc.unlink()
        self.srt.write_text(self.srt_text.replace('01,500', '05,500'))
        self.assertIsNone(self.find())

    def test_different_audio_formats_require_specific_filename(self):
        self.audio.with_suffix('.mp3').write_bytes(b'different file')
        self.lrc.write_text('[00:00.000]不确定')
        self.assertIsNone(self.find())
        (self.root / '演出版.wav.SRT').write_text(self.srt_text)
        self.assertEqual(self.find()['segments'][0]['text'], '测试')

    def test_inbox_requires_full_filename_and_honors_current_deck_collision(self):
        self.inbox.mkdir(parents=True)
        (self.inbox / self.lrc.name).write_text('[00:01.00]不含扩展名')
        self.assertIsNone(self.find())
        (self.inbox / (self.audio.name + '.srt')).write_text(self.srt_text)
        self.assertEqual(self.find()['provider'], 'local-inbox')
        self.assertFalse((self.runtime / 'index.sqlite').exists())
        self.assertIsNone(self.find(dict(self.track, ambiguousFilename=True)))
        self.lrc.write_text('[00:01.00]本地优先')
        self.assertEqual(self.find()['segments'][0]['text'], '本地优先')

    def test_inbox_cannot_choose_between_library_versions(self):
        self.inbox.mkdir(parents=True)
        (self.inbox / (self.audio.name + '.srt')).write_text(self.srt_text)
        library = Library(self.runtime)
        self.addCleanup(library.close)
        library.add_track(self.track)
        self.assertEqual(self.find()['provider'], 'local-inbox')
        other = self.root / '另一版'
        other.mkdir()
        library.add_track(make_silence(other / self.audio.name, 24000))
        self.assertIsNone(self.find())

    def test_no_following_links_or_changed_audio(self):
        target = self.root / '其他.srt'
        target.write_text(self.srt_text)
        self.srt.symlink_to(target)
        self.assertIsNone(self.find())
        self.srt.unlink()
        self.srt.write_text(self.srt_text)
        make_silence(self.audio, 20000)
        self.assertIsNone(self.find())
        self.audio.unlink()
        self.assertIsNone(self.find())

    def test_id3_tag_parser_uses_only_existing_timed_lyrics(self):
        # Tag-only fixtures exercise real TinyTag decoding. The indexed
        # playback duration is supplied separately, never inferred from text.
        mock_file = self.root / '带标签.mp3'
        for frame_id, body, expected in (
                (b'USLT', b'\x03zho\0[00:00.507]' + '已标时间'.encode(), '已标时间'),
                (b'SYLT', b'\x03zho\x02\x01\0' + '原时码'.encode() + b'\0' + (507).to_bytes(4, 'big'), '原时码'),
                (b'SYLT', b'\x03zho\x01\x01\0Frames\0' + (507).to_bytes(4, 'big'), None),
                (b'SYLT', b'\x03zho\x02\x04\0Events\0' + (507).to_bytes(4, 'big'), None),
                (b'USLT', b'\x03zho\0No timestamps', None),
                (b'USLT', b'\x03zho\0[00:00.500]\xff', None)):
            with self.subTest(frame_id=frame_id, text=expected):
                frame = frame_id + len(body).to_bytes(4, 'big') + b'\0\0' + body
                mock_file.write_bytes(b'ID3\x03\0\0' + len(frame).to_bytes(4, 'big') + frame + b'\0' * 128)
                track = dict(inspect_audio(mock_file), audioClockDurationMs=4000)
                result = self.find(track)
                if expected is None:
                    self.assertIsNone(result)
                else:
                    self.assertEqual(result['provider'], 'local-embedded')
                    self.assertEqual(result['segments'], [{'startMs': 507, 'endMs': 4000, 'text': expected}])
                    self.assertIsNone(track['durationMs'])


if __name__ == '__main__':
    unittest.main()
