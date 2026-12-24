"""Exercise the default monitor and both live lyric toggles without DJ software."""
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
from scripts.repair_qt_metadata import repair_qt_metadata
repair_qt_metadata()

from PySide6.QtCore import QPointF, QUrl
from PySide6.QtGui import QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app.controller import Controller, FileController
from tools.ui_state_smoke import click, named_items


def main():
    root = Path(__file__).resolve().parents[1]
    target = Path(os.environ.get('BAOFANG_UI_CHECK_DIR', root / 'runtime/simple-live-check'))
    target.mkdir(parents=True, exist_ok=True)
    application = QApplication([])
    application.setFont(QFont('PingFang SC', 13))
    QQuickStyle.setStyle('Basic')
    warnings = []
    sizes = [(1000, 700), (1280, 820), (1440, 900), (1920, 1080)]
    with tempfile.TemporaryDirectory(dir=target) as runtime:
        runtime = Path(runtime)
        owner = Controller(root, runtime)
        guest = FileController(root, runtime)
        engine = QQmlApplicationEngine()
        engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
        engine.rootContext().setContextProperty('controller', owner)
        engine.load(QUrl.fromLocalFile(str(root / 'ui/Main.qml')))
        assert engine.rootObjects(), warnings
        win = engine.rootObjects()[0]

        def item(name):
            obj = named_items(win)[name]
            assert obj.isVisible() and obj.isEnabled(), name
            return obj

        def press(name):
            click(win, item(name))

        def check_view(hidden):
            QTest.qWait(120)
            guest.tick()
            for model in (owner, guest):
                assert model.state['hideEnglish'] == hidden
                assert model.state['lyric']['nextText'] == ('下一句中文' if hidden else 'Test line')
            assert item('simpleHideEnglish').property('checked') == hidden

        try:
            QTest.qWait(450)
            assert win.property('simpleLive') and not owner.state['stale']
            assert not named_items(win)['liveToolbar'].isVisible()
            for w, h in sizes:
                win.resize(w, h)
                QTest.qWait(130)
                assert item('simpleMonitor').height() > h * .6
                last = 0
                for name in ('simpleSource-auto', 'simpleSource-A', 'simpleSource-B',
                             'simpleHideEnglish', 'simpleHide', 'simpleStandalone'):
                    control = item(name)
                    start = control.mapToScene(QPointF(0, 0))
                    end = control.mapToScene(QPointF(control.width(), control.height()))
                    assert last <= start.x() < end.x() <= w and 0 <= start.y() < end.y() <= h, name
                    last = end.x()
                assert win.grabWindow().save(str(target / f'simple-{w}.png'))
            win.resize(1280, 820)
            press('simpleConnect')
            assert owner.state['playing']
            press('simpleConnect')
            assert not owner.state['playing']
            press('simpleSource-B')
            assert owner.state['selectedSource'] == 'B'
            press('simpleSource-A')
            assert owner.state['selectedSource'] == 'A'
            press('simpleHide')
            assert owner.state['selectedSource'] == 'none' and item('simpleHint').property('text') == '歌词已隐藏'
            press('simpleHide')
            assert owner.state['selectedSource'] == 'A'
            owner.setLiveLayout('karaoke')
            owner.timelines['demo:A'] = dict(schemaVersion=1, versionId='demo:A',
                quality='sentence', durationMs=owner.raw['A']['durationMs'],
                segments=[dict(text=t, startMs=i*4000, endMs=(i+1)*4000-100)
                          for i, t in enumerate(('中文 DJ 测试', 'Test line', '下一句中文'))])
            owner.seek(1.2)
            check_view(True)
            press('simpleHideEnglish')
            check_view(False)
            with patch.object(owner, 'save_settings', side_effect=OSError('write test')):
                press('simpleHideEnglish')
                check_view(False)
                assert '英文歌词设置未保存' in item('simpleOutputStatus').property('text')
            press('simpleHideEnglish')
            check_view(True)
            press('simpleStandalone')
            QTest.qWait(300)
            assert owner.state['outputOpen']
            press('liveModeSwitch')
            assert not win.property('simpleLive') and item('liveToolbar').isVisible()
            assert item('proHideEnglish').property('checked')
            press('proHideEnglish')
            assert not owner.state['hideEnglish']
            press('liveModeSwitch')
            check_view(False)
            assert owner.state['outputOpen'] and owner.state['selectedSource'] == 'A'
            press('simpleStandalone')
            assert not owner.state['outputOpen']
            press('simpleHideEnglish')
            check_view(True)
            press('nav-1')
            press('nav-0')
            check_view(True)
            assert win.grabWindow().save(str(target / 'mixed.png'))
            # Exercise the Serato-only control without opening a reader,
            # touching an actual deck or making a reference query.
            owner.stopBridge()
            owner._state.update(mode="serato", inputMode="serato")
            owner.tick()
            win.resize(1000, 700)
            QTest.qWait(100)
            assert item("simpleAutoLyrics").property("checked")
            press("simpleAutoLyrics")
            assert not owner.state["autoLyrics"]
            assert json.loads((runtime / "settings.json").read_bytes())["autoLyrics"] is False
            with patch.object(owner, "save_settings", side_effect=OSError("write test")):
                press("simpleAutoLyrics")
                assert not owner.state["autoLyrics"]
                assert "自动找词设置未保存" in item("simpleOutputStatus").property("text")
            press("simpleAutoLyrics")
            assert owner.state["autoLyrics"]
            assert win.grabWindow().save(str(target / 'serato-1000.png'))
            assert not warnings, warnings
            print(json.dumps(dict(passed=True, sizes=sizes, warnings=warnings)))
        finally:
            owner.shutdown()
            guest.timer.stop()
            win.close()
            application.processEvents()


if __name__ == '__main__':
    main()
