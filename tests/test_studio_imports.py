"""Local drop imports must keep the current project intact on failure."""
import tempfile
import unittest
import wave
from pathlib import Path

from PySide6.QtCore import QUrl

from app.studio_imports import dropped_files
from tests.test_studio import ROOT, StudioController, wait_idle


class StudioImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.song = self.folder / '晚场 #1 %.WAV'
        with wave.open(str(self.song), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', ''))
            stream.writeframes(bytes(64000))
        self.text = self.folder / '晚场 #1 %.lrc'
        self.text.write_text('[00:00.10]片段一\n[00:01.00]片段二\n')
        self.studio = StudioController(ROOT, self.folder / 'runtime')
        self.addCleanup(self.studio.shutdown)

    def urls(self, *files):
        return [QUrl.fromLocalFile(str(path)).toString() for path in files]

    def test_pair_in_reverse_order_uses_actual_duration_and_preserves_inputs(self):
        urls = self.urls(self.text, self.song)
        before = self.text.read_bytes()
        self.studio.importDroppedFiles(urls)
        wait_idle(self.studio)
        state = self.studio.state
        self.assertEqual(state['audioPath'], str(self.song), state['status'])
        self.assertEqual([row['text'] for row in state['segments']], ['片段一', '片段二'])
        self.assertEqual(state['segments'][1]['endMs'], state['durationMs'])
        self.assertFalse(state['segments'][0].get('characters'))
        self.assertTrue(state['dirty'])
        self.assertEqual(self.text.read_bytes(), before)

    def test_invalid_subtitles_do_not_partially_load_pair(self):
        self.text.write_text('不是时间轴')
        self.studio.importDroppedFiles(self.urls(self.song, self.text))
        wait_idle(self.studio)
        self.assertTrue(self.studio.state['error'])
        self.assertFalse(self.studio.state['audioPath'])
        self.assertFalse(self.studio.state['dirty'])
        self.studio.importDroppedFiles(self.urls(self.song))
        wait_idle(self.studio)
        self.assertEqual(self.studio.state['audioPath'], str(self.song))
        self.assertFalse(self.studio.state['segments'])

    def test_reject_ambiguous_or_remote_files_before_loading(self):
        project = self.folder / '继续.bfstudio.json'
        project.touch()
        for urls in ([], self.urls(project, self.song), self.urls(self.song, self.song),
                     self.urls(self.text), self.urls(self.folder), ['https://example.invalid/demo.mp3'],
                     ['file://server/test.mp3'], self.urls(self.song, self.text, project)):
            with self.subTest(urls=urls), self.assertRaises(ValueError):
                dropped_files(urls)
        self.assertEqual(dropped_files(self.urls(project)), {'project': str(project)})

    def test_lyrics_only_on_loaded_song_is_undoable_and_redrop_cannot_change_song(self):
        self.studio.importDroppedFiles(self.urls(self.song))
        wait_idle(self.studio)
        self.studio.importDroppedFiles(self.urls(self.text))
        self.assertEqual(len(self.studio.state['segments']), 2)
        other = self.folder / '另一首.wav'
        other.write_bytes(self.song.read_bytes())
        self.studio.importDroppedFiles(self.urls(other))
        self.assertIn('更换歌曲', self.studio.state['error'])
        self.assertEqual(self.studio.state['audioPath'], str(self.song))
        self.studio.undo()
        self.assertEqual(self.studio.state['segments'], [])
