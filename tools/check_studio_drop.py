"""Route native Qt drag events to the actual studio, using isolated silent fixtures."""
import os
from pathlib import Path
import tempfile
import wave

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from app.studio_preview import StudioPreviewProvider
from tests.test_studio import APPLICATION, ROOT, StudioController, wait_idle
from tools.ui_state_smoke import SmokeController, click, named_items, synthetic_state


class LibraryFacade(SmokeController):
    dropped = None

    @Slot('QVariantList')
    def importDroppedPaths(self, urls):
        self.dropped = [QUrl(url).toLocalFile() for url in urls]


def main():
    QQuickStyle.setStyle('Basic')
    target = Path(os.environ.get('BAOFANG_UI_CHECK_DIR', ROOT / 'runtime/studio-drop'))
    target.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        song = base / '晚场 #1 %.wav'
        with wave.open(str(song), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', ''))
            stream.writeframes(bytes(64000))
        sub = base / '晚场 #1 %.srt'
        sub.write_text('1\n00:00:00,250 --> 00:00:01,000\n静音测试\n')
        studio = StudioController(ROOT, base / 'runtime')
        facade = LibraryFacade('replay')
        provider = StudioPreviewProvider(studio)
        engine = QQmlApplicationEngine()
        engine.addImageProvider('studioPreview', provider)
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(r.toString() for r in rows))
        engine.rootContext().setContextProperty('studio', studio)
        engine.rootContext().setContextProperty('controller', facade)
        engine.load(QUrl.fromLocalFile(str(ROOT / 'ui/Main.qml')))
        assert engine.rootObjects(), warnings
        window = engine.rootObjects()[0]
        window.setProperty('currentPage', 5)
        try:
            for width, height in [(1440, 900), (1000, 700)]:
                window.resize(width, height)
                QTest.qWait(180)
                items = named_items(window)
                assert '演示回放' in items['globalLiveStatus'].property('text')
                assert window.property('liveChipTone') != 'green'
                for name in ['studioStartChoose', 'studioStartProject', 'studioStartExample', 'studioFileDrop']:
                    item = items[name]
                    top = item.mapToScene(QPointF())
                    assert item.isVisible() and item.isEnabled() and top.x() >= 0 and top.y() >= 0
                    assert top.y() + item.height() <= height and top.x() + item.width() <= width
                assert window.grabWindow().save(str(target / f'studio-{width}.png'))
            for name in ('appSettingsMenu', 'nav-guide', 'quickGuideGo-1'):
                control = named_items(window)[name]
                assert control.isVisible() and control.isEnabled()
                click(window, control)
                QTest.qWait(130)
            assert window.property('currentPage') == 1
            window.setProperty('currentPage', 5)
            facade.data = synthetic_state('serato')
            for state, title, tone in [
                ({'outputRecovery': {'phase': 'waiting'}}, '重开中', 'amber'),
                ({'outputRecovery': {'phase': 'failed'}}, '恢复失败', 'red'),
                ({'outputRecovery': {}, 'outputOpen': True, 'outputDestination': 'serato_overlay',
                  'overlayStatus': {'phase': 'error'}}, '叠加失败', 'red'),
                ({'outputDestination': 'standalone', 'outputTarget': {'screenName': 'Missing'}}, '屏幕断开', 'amber'),
            ]:
                facade.data.update(state)
                facade.emit_state()
                QTest.qWait(50)
                assert title in items['globalLiveStatus'].property('text'), window.property('liveChipText')
                assert window.property('liveChipTone') == tone
            area = items['studioFileDrop']
            point = area.mapToScene(QPointF(area.width() / 2, area.height() / 2))
            def drop(paths):
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
                for event_type in (QDragEnterEvent, QDragMoveEvent, QDropEvent):
                    event = event_type(point if event_type == QDropEvent else point.toPoint(),
                                       Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
                    APPLICATION.sendEvent(window, event)
                    assert event.isAccepted(), event_type
                assert event.dropAction() == Qt.CopyAction
                wait_idle(studio)
                QTest.qWait(100)
            drop([sub])
            assert not studio.state['audioPath'] and studio.state['error']
            drop([sub, song])
            assert studio.state['audioPath'] == str(song), studio.state['status']
            assert studio.state['segments'][0]['text'] == '静音测试'
            assert not area.isVisible()
            assert song.exists() and sub.exists() and not warnings, warnings
            assert window.grabWindow().save(str(target / 'imported.png'))
            window.setProperty('currentPage', 1)
            QTest.qWait(90)
            drop([song])
            assert facade.dropped == [str(song)], facade.dropped
            assert not warnings, warnings
            print('PASS: studio and library file drop, Unicode, copy-only, invalid input, paired import, output status, 2 sizes, 0 QML warnings')
        finally:
            window.hide()
            provider.shutdown()
            studio.shutdown()


if __name__ == '__main__':
    main()
