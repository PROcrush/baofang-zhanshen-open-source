"""Exercise draft protection through the real Qt controls in an isolated runtime."""
import json
import os
import sys
import tempfile
import wave
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from app.studio import StudioController
from app.studio_preview import StudioPreviewProvider
from tests.test_studio import APPLICATION, ROOT, wait_idle
from tools.ui_state_smoke import SmokeController, click, named_items


def main():
    QQuickStyle.setStyle('Basic')
    APPLICATION.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        audio = folder / '静音测试.wav'
        with wave.open(str(audio), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', ''))
            stream.writeframes(bytes(64000))
        lyrics = folder / '测试.srt'
        lyrics.write_text('1\n00:00:00,100 --> 00:00:00,900\n第一句\n\n2\n00:00:01,000 --> 00:00:01,900\n第二句\n')
        studio = StudioController(ROOT, folder / 'runtime')
        provider = StudioPreviewProvider(studio)
        engine = QQmlApplicationEngine()
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))
        controller = SmokeController('replay')
        engine.rootContext().setContextProperty('controller', controller)
        engine.rootContext().setContextProperty('studio', studio)
        engine.addImageProvider('studioPreview', provider)
        engine.load(QUrl.fromLocalFile(str(ROOT / 'ui/Main.qml')))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        studio.protectQuit(window)
        window.resize(1000, 700)
        window.setProperty('currentPage', 5)
        QTest.qWait(120)

        def item(name):
            return named_items(window)[name]

        def tap(name):
            button = item(name)
            assert button.isVisible() and button.isEnabled(), name
            click(window, button)

        def request_close():
            assert not window.close()
            QTest.qWait(100)
            assert window.isVisible() and item('studioCloseCancel').isVisible()

        try:
            assert window.close()
            window.show()
            QTest.qWait(100)
            studio.chooseAudio(str(audio))
            wait_idle(studio)
            studio.chooseSubtitles(str(lyrics))
            wait_idle(studio)
            QTest.qWait(100)
            item('studioLyricEditor').setProperty('text', '已修改第一句')
            window.requestActivate()
            QTest.qWait(100)
            QTest.keyClick(window, Qt.Key.Key_Q, Qt.KeyboardModifier.ControlModifier)
            QTest.qWait(100)
            tap('studioCloseCancel')
            assert item('studioLyricEditor').property('text') == '已修改第一句'
            tap('studioNextLine')
            assert studio.state['segments'][0]['text'] == '已修改第一句'
            assert item('studioLyricEditor').property('text') == '第二句'
            item('studioLyricEditor').setProperty('text', '时间轴换句')
            tap('timeline-lyrics-0')
            assert studio.state['segments'][1]['text'] == '时间轴换句'
            tap('studioSourcesTab-1')
            item('studioLyricEditor').setProperty('text', '通过左栏换句')
            tap('studioLyricRow-1')
            assert studio.state['segments'][0]['text'] == '通过左栏换句'
            item('studioLyricEditor').setProperty('text', ' ')
            tap('studioPreviousLine')
            assert item('studioWorkspace').property('selectedSegment') == 1
            request_close()
            tap('studioCloseSave')
            assert '不能为空' in item('studioCloseError').property('text')
            tap('studioCloseCancel')
            item('studioLyricEditor').setProperty('text', '已修改第二句')
            request_close()
            with patch('app.studio.QFileDialog.getSaveFileName', return_value=('', '')):
                tap('studioCloseSave')
            assert window.isVisible() and studio.state['dirty']
            with patch.object(studio, '_save_dirty_recovery', side_effect=OSError('空间不足')):
                tap('studioCloseDraft')
            assert window.isVisible() and '空间不足' in item('studioCloseError').property('text')
            project = folder / '完整制作.bfstudio.json'
            with patch('app.studio.QFileDialog.getSaveFileName', return_value=(str(project), '')):
                tap('studioCloseSave')
            assert not window.isVisible()
            saved = project.read_bytes()
            assert [row['text'] for row in json.loads(saved)['segments']] == ['通过左栏换句', '已修改第二句']
            window.show()
            window.resize(1440, 900)
            QTest.qWait(100)
            tap('studioReturnSimple')
            tap('simpleLyric-0')
            tap('simpleEditLyrics')
            item('simpleLyricEditor').setProperty('text', '简洁制作的草稿')
            assert not studio.state['dirty']
            window.setProperty('currentPage', 1)
            # A system Quit must be intercepted even off the studio page,
            # with a new lyric still in the text field and no model changes.
            QTimer.singleShot(20, APPLICATION.quit)
            QTimer.singleShot(300, lambda: APPLICATION.exit(42))
            assert APPLICATION.exec() == 42
            assert window.isVisible() and item('studioCloseCancel').isVisible()
            tap('studioCloseDraft')
            assert not window.isVisible() and project.read_bytes() == saved
            draft, = (studio.runtime / 'studio-recovery').glob('*.bfstudio.json')
            assert json.loads(draft.read_bytes())['segments'][0]['text'] == '简洁制作的草稿'
            window.show()
            window.setProperty('currentPage', 5)
            studio.openProject(str(project))
            QTest.qWait(100)
            tap('simpleProjectMenu')
            with patch('app.studio.QFileDialog.getOpenFileName', return_value=(str(draft), '')):
                tap('simpleOpenDraft')
            assert studio.state['openedRecovery'] and not studio.state['dirty']
            assert studio.state['segments'][0]['text'] == '简洁制作的草稿'
            assert window.close()
            window.show()
            QTest.qWait(100)
            studio._start_job('正在测试取消流程')
            studio._launch(sys.executable, ['-c', 'import time; time.sleep(10)'], lambda _: None)
            request_close()
            assert not item('studioCloseDiscard').isVisible()
            tap('studioCloseStop')
            wait_idle(studio)
            assert window.isVisible() and '已取消' in studio.state['status']
            studio.updateSegment(0, '这一次放弃')
            request_close()
            # A confirmed close must still end the event loop with the normal Qt policy.
            APPLICATION.setQuitOnLastWindowClosed(True)
            QTimer.singleShot(50, lambda: tap('studioCloseDiscard'))
            QTimer.singleShot(1200, lambda: APPLICATION.exit(43))
            assert APPLICATION.exec() == 0
            assert not window.isVisible() and project.read_bytes() == saved
            assert json.loads(draft.read_bytes())['segments'][0]['text'] == '简洁制作的草稿'
            assert not warnings, warnings
            print('换句、退出快捷键、应用退出、取消任务、保存失败、正式保存、跨页草稿恢复与放弃修改通过，QML 警告 0')
        finally:
            provider.shutdown()
            studio.shutdown()
            window.hide()
            APPLICATION.processEvents()


if __name__ == '__main__':
    main()
