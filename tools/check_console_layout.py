"""Synthetic visual geometry checks; no DJ connection, credentials, or cloud."""
import json
import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')

from scripts.repair_qt_metadata import repair_qt_metadata
repair_qt_metadata()
from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tools.ui_state_smoke import SmokeController, named_items, click, synthetic_state, visual_items


def main():
    root = Path(__file__).resolve().parent.parent
    target = Path(os.environ['BAOFANG_UI_CHECK_DIR']).resolve() if os.environ.get('BAOFANG_UI_CHECK_DIR') else root / 'runtime/ui-user-20261014/layout'
    target.mkdir(parents=True, exist_ok=True)
    application = QApplication([])
    application.setFont(QFont('PingFang SC', 13))
    QQuickStyle.setStyle('Basic')
    model = SmokeController('replay')
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))
    engine.rootContext().setContextProperty('controller', model)
    engine.load(QUrl.fromLocalFile(str(root / 'ui/Main.qml')))
    assert engine.rootObjects(), 'Main.qml did not load'
    window = engine.rootObjects()[0]
    window.setProperty('simpleLive', False)
    checks, screenshots = [], []

    def bounds(item):
        point = item.mapToScene(QPointF(0, 0))
        return point.x(), point.y(), point.x() + item.width(), point.y() + item.height()

    def check_deck_bounds(items):
        for deck in ('A', 'B'):
            card = items['deckCard-' + deck]
            content = items['deckContents-' + deck]
            assert content.implicitHeight() <= content.height() + 1, f'Deck {deck} status clipped: required {content.implicitHeight()}, available {content.height()}, card {card.height()}'
            for key in ('deckContents-', 'deckPlaybackState-', 'deckCache-', 'deckDemo-', 'deckPrepare-'):
                part = items[key + deck]
                if part.isVisible():
                    assert bounds(card)[0] <= bounds(part)[0] < bounds(part)[2] <= bounds(card)[2], key + deck + ' spills over the deck'

    # Actual controller badges include both the source and a possible review flag.
    model.data['deckA'].update(lyricSource='来源未标记', cacheLabel='来源未标记 · 已缓存')
    model.data['deckB'].update(cacheState='ready', lyricSource='云端识别', cacheLabel='云端识别 · 已缓存 · 待复核', needsReview=True)
    model.emit_state()
    for width, height in [(1000, 700), (1280, 820), (1440, 900), (1920, 1080)]:
        window.resize(width, height)
        window.setProperty('currentPage', 0)
        QTest.qWait(100)
        items = named_items(window)
        if not items['programPreviewFrame'].isVisible():
            click(window, items['liveMonitorToggle'])
        preview, rail, source = (items[name] for name in ('programPreviewFrame', 'monitorRail', 'sourceControlBar'))
        p, r, s = bounds(preview), bounds(rail), bounds(source)
        assert preview.width() >= 320, 'Guest preview collapsed'
        assert abs(p[0] - r[0]) < 1 and abs(p[2] - r[2]) < 1, 'Monitor and preview must align'
        assert r[3] < p[1] and p[2] < s[0], 'Preview overlaps monitor or inspector'
        assert s[2] <= width + 1 and max(p[3], r[3], s[3]) <= height + 1, 'Workspace extends beyond window'
        connection = bounds(items['liveToolbar'])
        header = bounds(items['liveLinkHeader'])
        routing = bounds(items['liveRoutingCard'])
        assert connection[2] < header[0] and header[3] < r[1]
        assert r[3] < routing[1] and routing[3] < p[1]
        a, b = (bounds(items['deckCard-' + deck]) for deck in ('A', 'B'))
        assert abs(a[1] - b[1]) < 1 and a[2] < b[0], 'Decks must be side by side'
        check_deck_bounds(items)
        program = next(node for node in visual_items(preview) if node.objectName() == 'programView')
        assert program.height() >= 100, 'Live monitor too small to review: ' + str(program.height())
        # 歌暮式右栏：来源与隐藏常驻，同步 / 样式 / 插字在标签页里
        for tab, names in (('liveTab-sync', ('liveTapSync', 'liveOffsetLater', 'source-auto', 'source-A', 'source-B', 'clearOutputButton', 'playbackButton', 'liveOverlayButton', 'liveOutputButton', 'liveOutputStatus', 'liveOutputDetail', 'livePreshowButton', 'liveKeyHelpButton', 'liveUpcomingLyric')),
                           ('liveTab-style', ('liveQuickKaraoke', 'liveLyricSweep', 'liveStyleSettings', 'liveDuetColors', 'clearOutputButton')),
                           ('liveTab-message', ('screenTextInput', 'screenTextApply', 'screenExtrasHide', 'clearOutputButton'))):
            click(window, items[tab])
            QTest.qWait(60)
            for name in names:
                assert items[name].isVisible(), name + ' hidden under ' + tab
                b = bounds(items[name])
                assert 0 <= b[0] < b[2] <= width and 0 <= b[1] < b[3] <= height, name + ' is outside the viewport'
        click(window, items['liveTab-sync'])
        QTest.qWait(30)
        for page, control in [(0, 'nav-0'), (5, 'nav-5'), (1, 'nav-1'), (4, 'nav-4'), (3, 'nav-3'), (2, 'nav-2')]:
            if control not in items or not items[control].isVisible():
                click(window, items['appSettingsMenu'])
                QTest.qWait(120)
                items.update(named_items(window))
            click(window, items[control])
            QTest.qWait(30)
            assert window.property('currentPage') == page, 'Navigation missed ' + control
            if page == 5:
                studio_preview = bounds(items['studioPreviewFrame'])
                studio_inspector = bounds(items['studioInspector'])
                studio_timeline = bounds(items['studioTimeline'])
                assert all(items[name].isVisible() for name in ('studioLibrary', 'studioInspector', 'studioTimeline'))
                assert studio_preview[2] <= studio_inspector[0] + 1
                assert max(studio_preview[3], studio_inspector[3]) < studio_timeline[1]
            path = target / (str(width) + '-' + str(page) + '.png')
            assert window.grabWindow().save(str(path))
            screenshots.append(str(path))
        window.setProperty('currentPage', 0)
        QTest.keyClick(window, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(50)
        assert window.property('currentPage') == 4, 'Keyboard preparation shortcut failed'
        checks.append({'viewport': [width, height], 'previewWidth': round(preview.width(), 2),
                       'railWidth': rail.width(), 'navigation': 'six real clicks and keyboard shortcut passed',
                       'overlap': False, 'deckClipping': False})
    # Lyrics being ready must not imply that a guest output is open.
    window.resize(1000, 700)
    window.setProperty('currentPage', 0)
    QTest.qWait(100)
    click(window, named_items(window)['liveMonitorToggle'])
    assert not items['programPreviewFrame'].isVisible()
    check_deck_bounds(items)
    model.data = synthetic_state('serato')
    model.data.update(outputOpen=False)
    model.emit_state()
    QTest.qWait(80)
    items = named_items(window)
    assert items['liveOutputStatus'].property('text') == '输出未开启'
    assert items['liveOutputDetail'].isVisible() and '仅本机预览' in items['liveOutputDetail'].property('text')
    output_button_y = bounds(items['liveOutputButton'])[1]
    assert '正在跟随' in items['liveReadinessTitle'].property('text')
    screenshots.append(str(target / '1000-output-closed.png'))
    assert window.grabWindow().save(screenshots[-1])
    for name in ('liveInputModeCombo', 'connectSeratoButton', 'bridgeStopButton', 'liveDiagnosticsButton', 'liveScreenSettings', 'liveOverlayButton', 'liveOutputButton'):
        b = bounds(items[name])
        assert 0 <= b[0] < b[2] <= 1000 and 0 <= b[1] < b[3] <= 700, name+' clipped in Serato mode'
    model.data.update(outputOpen=True, outputScreens=[{'name': 'local', 'label': '本机'}],
                      outputTarget={'screenName': 'missing-display', 'fullScreen': True})
    model.emit_state()
    QTest.qWait(80)
    assert items['liveOutputStatus'].property('text') == '显示器已断开'
    assert items['liveOutputStatus'].property('tone') == 'amber'
    assert '普通窗口' in items['liveOutputDetail'].property('text')
    model.data.update(outputTarget={'screenName': 'local', 'fullScreen': False})
    model.emit_state()
    QTest.qWait(80)
    assert items['liveOutputStatus'].property('tone') == 'amber'
    assert '第二块屏' in items['liveOutputDetail'].property('text')
    model.data.update(outputOpen=False, outputRequested=True, outputRecovery={'phase':'waiting','detail':'输出进程意外退出，2 秒后重开（2/3）。'})
    model.emit_state()
    QTest.qWait(80)
    assert '2/3' in items['liveOutputDetail'].property('text') and items['liveOutputDetail'].isVisible()
    assert items['liveOutputButton'].property('text') == '关闭客屏'
    assert abs(bounds(items['liveOutputButton'])[1] - output_button_y) < 1, 'Recovery text moved the close button'
    for code in ('lyrics_ambiguous', 'lyrics_invalid', 'lyrics_version_mismatch'):
        model.data.update(effectiveSource='none', selection={'reasonCode':code})
        model.data['deckA'].update(cacheState='missing', lyricMatchReason='ambiguous' if code == 'lyrics_ambiguous' else '')
        model.emit_state()
        QTest.qWait(80)
        assert items['liveNextAction'].property('text') == '去曲库核对'
        assert items['deckPrepare-A'].property('text') == '核对版本'
        check_deck_bounds(items)
        click(window, items['deckPrepare-A' if code == 'lyrics_ambiguous' else 'liveNextAction'])
        assert window.property('currentPage') == 1
        window.setProperty('currentPage', 0)
    # A cached diagnostic from Serato must not redirect replay to version review.
    model.data.update(inputMode='replay', mode='replay')
    model.emit_state()
    QTest.qWait(80)
    assert items['liveNextAction'].property('text') == '准备这首歌'
    model.data = synthetic_state('serato')
    model.data.update(outputOpen=True, outputDestination='serato_overlay', overlayStatus={'phase':'waiting','detail':'请打开 Serato Video Output'})
    model.emit_state()
    QTest.qWait(80)
    assert items['liveOutputStatus'].property('tone') == 'amber'
    assert items['liveOutputStatus'].property('text') == '等待 Serato 视频窗口'
    model.data['overlayStatus'] = {'phase':'error','detail':'合成错误：无法访问视频窗口'}
    model.emit_state()
    QTest.qWait(80)
    assert items['liveOutputStatus'].property('text') == '字幕叠加失败'
    assert items['liveOutputStatus'].property('tone') == 'red'
    model.data['overlayStatus'] = {'phase':'attached','detail':'字幕已叠加'}
    model.emit_state()
    QTest.qWait(80)
    assert items['liveOutputStatus'].property('text') == 'Serato 字幕已叠加'
    model.data.update(selectedSource='none', effectiveSource='none')
    model.emit_state()
    QTest.qWait(80)
    assert items['liveUpcomingLyric'].property('text') != model.data['lyric']['nextText'], 'Hidden lyrics leak into the next-line monitor'
    model.data.update(selectedSource='auto', effectiveSource='A', stale=True)
    model.emit_state()
    QTest.qWait(80)
    assert items['liveUpcomingLyric'].property('text') != model.data['lyric']['nextText'], 'Stale lyrics remain in the next-line monitor'
    window.resize(1496,885)
    model.data.update(deckA={}, deckB={}, outputOpen=False, effectiveSource='none', selectedSource='auto',
                      videoFader=-1, bridgeRunning=False, bridgeStatus='尚未连接', outputDestination='standalone',
                      preparation={'route': 'domestic'}, style=dict(model.data['style'], dynamicBackground=False))
    model.emit_state()
    click(window, items['liveTab-style'])
    assert not items['programPreviewFrame'].isVisible()
    assert items['liveFontCombo'].isVisible() and items['videoFaderMeter'].property('value') == -1
    assert window.grabWindow().save(str(target / 'Serato-88104.png'))
    click(window, items['liveMonitorToggle'])
    assert items['programPreviewFrame'].isVisible()
    click(window, items['liveMonitorToggle'])
    click(window, items['exitLiveLink'])
    assert window.property('currentPage') == 5 and model.data['stale']
    checks.append({'outputStates':'closed, missing screen, single screen, recovering, waiting, failed and attached remain distinct from lyric readiness',
                   'versionConflicts':'ambiguous, invalid and mismatched lyrics lead to the library',
                   'hiddenAndStale':'upcoming lyric monitor clears immediately'})
    assert not warnings, '\n'.join(warnings)
    report = {'passed': True, 'syntheticOnly': True, 'realDJValidated': False,
              'checks': checks, 'warnings': warnings, 'screenshots': screenshots}
    (target / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({key: value for key, value in report.items() if key != 'screenshots'}, ensure_ascii=False, indent=2))
    window.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
