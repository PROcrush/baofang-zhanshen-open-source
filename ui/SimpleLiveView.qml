import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A single confidence monitor. Source selection and output use the same
// controller as the full desk. Console hints never enter the guest picture.
Item {
    id: view
    objectName: "simpleLiveView"
    required property var panel
    readonly property var session: panel.stateData
    readonly property var deck: panel.lyricDeck
    readonly property bool available: panel.sourceAvailable
    readonly property bool loaded: panel.connected && !!deck.valid && !!deck.title && deck.title !== "未加载曲目"
    readonly property bool empty: !panel.replay && !panel.rekordbox && panel.connected && !loaded
    readonly property bool englishOnly: panel.englishOnly
    readonly property bool warning: panel.outputTone === "amber" || panel.outputTone === "red"
    readonly property bool serato: !panel.replay && !panel.rekordbox
    readonly property bool automatic: serato && session.autoLyrics === true
    readonly property string phase: automatic && panel.missingLyrics ? (session.lyricJobs || {})[deck.versionId] || "" : ""
    readonly property bool preparing: automatic && loaded && !panel.checkVersion &&
        (deck.cacheState === "preparing" || (panel.missingLyrics && ["", "local", "listening", "checking"].indexOf(phase) >= 0))
    readonly property bool finished: available && !deck.playing && duration > 0 && deck.positionMs >= duration - 100
    readonly property bool autoPending: !panel.hiddenLyrics && panel.connected && !available && session.selectedSource === "auto"
            && !panel.replay && !panel.rekordboxAx && session.autoSide !== "A" && session.autoSide !== "B" && (session.selection || {}).selectionBasis !== "single-deck" && !!(panel.deckA.path || panel.deckB.path)
    readonly property string mainHint: {
        if (panel.hiddenLyrics) return "歌词已隐藏"
        if (!panel.connected) return panel.readinessTitle
        if (autoPending) return "请选择 A 盘或 B 盘"
        if (empty) return "等待 Serato 加载曲目"
        if (englishOnly) return "英文字幕已隐藏"
        if (finished) return "播放结束"
        if (serato && available && !panel.lyric.visible && !panel.lyric.waiting && panel.overlayOutput)
            return "等待下一句"
        if (preparing) return phase === "listening" ? "正在本机识别歌词" : phase === "checking" ? "正在校对歌词" :
                        deck.cacheState === "preparing" ? "正在核对歌曲版本" : "正在查找歌词"
        if (phase === "missing") return "没有找到可靠的歌词"
        if (phase === "failed" || phase === "changed") return "歌词准备未完成"
        if (!available) {
            if (panel.checkVersion) return "请核对歌词版本"
            if (panel.axNeedsConfirm) return "请确认当前歌曲"
            if (panel.missingLyrics) return "这首歌还没有歌词"
            return panel.readinessTitle
        }
        return ""
    }
    readonly property string help: {
        if (panel.hiddenLyrics) return "点击下方「恢复歌词」继续跟随"
        if (!panel.connected) return panel.readinessDetail
        if (autoPending) return "推子居中，手动选盘即可跟随"
        if (empty) return automatic ? "在 Serato 载入中文歌，歌词会自动准备" : "在 Serato 中装入歌曲后，这里会显示歌词"
        if (englishOnly) return "取消勾选「隐藏英文字幕」即可显示"
        if (finished) return "再次播放或换歌，歌词会继续跟随"
        if (serato && available) return "已就绪，随 Serato 播放进度显示"
        if (preparing) return "可以继续打碟，准备好后自动跟随当前进度"
        if (phase) return "可重新查找，或将同名 LRC、SRT 放到歌曲旁边"
        if (!available) return panel.readinessDetail
        return ""
    }
    readonly property real duration: Number(deck.durationMs || deck.audioClockDurationMs || 0)
    readonly property bool tight: width < 1180 || height < 745
    readonly property int edge: tight ? 18 : 30
    readonly property string trackName: loaded ? String(deck.title).replace(/\.(mp3|wav|m4a|aif|aiff|flac|aac|ogg)$/i, "") : ""
    readonly property string outputMessage: {
        if (panel.liveError) return panel.liveError
        if (warning) return panel.outputDetail || panel.outputTitle
        if (session.outputOpen) return panel.outputTitle
        return "仅本机预览"
    }
    function label(side) {
        if (side === "auto") return panel.replay ? "跟随当前演示盘" : "按推子自动选盘"
        const d = side === "A" ? panel.deckA : panel.deckB
        return panel.connected && d.valid && d.title ? d.title : "等待曲目"
    }
    function select(side) {
        if (panel.replay && side !== "auto") controller.setDeck(side)
        controller.selectSource(side)
    }
    component DeskButton: ActionButton {
        implicitHeight: 40
        font.pixelSize: 14
        padding: view.tight ? 14 : 19
    }
    component Caption: Text {
        color: Theme.secondary
        font.pixelSize: 13
        textFormat: Text.PlainText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: view.edge
        anchors.rightMargin: view.edge
        anchors.topMargin: view.tight ? 13 : 19
        anchors.bottomMargin: view.tight ? 17 : 25
        spacing: view.tight ? 13 : 19
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            DarkComboBox {
                objectName: "simpleInput"
                Layout.preferredWidth: view.tight ? 157 : 183
                implicitHeight: 36
                font.pixelSize: 14
                model: ["无声演示", "Serato DJ Pro", "rekordbox 测试副本", "rekordbox 原版"]
                currentIndex: panel.inputIndex
                onActivated: function(index) { panel.inputAt(index) }
            }
            Rectangle {
                width: 7; height: 7; radius: 4
                visible: !panel.replay
                color: panel.connected || panel.awaitingTracks ? Theme.green : Theme.amber
            }
            Caption {
                visible: !panel.replay
                text: panel.connected || panel.awaitingTracks ? "已连接" : "未连接"
                color: panel.connected || panel.awaitingTracks ? Theme.green : Theme.amber
            }
            StudioButton {
                objectName: "simpleConnect"
                visible: panel.replay || !panel.connected
                text: panel.replay ? (!panel.connected ? "恢复演示" : session.playing ? "暂停演示" : "播放演示") : "重新连接"
                tone: "primary"
                onClicked: panel.connectInput()
            }
            DarkCheckBox {
                id: autoLyrics
                objectName: "simpleAutoLyrics"
                visible: view.serato
                text: "自动找词"
                checked: view.automatic
                font.pixelSize: 14
                nextCheckState: function() { return autoLyrics.checkState }
                onClicked: controller.setAutoLyrics(!view.automatic)
                Accessible.onToggleAction: controller.setAutoLyrics(!view.automatic)
                Accessible.description: (view.session.offlineLibrary || {}).offlineOnly ?
                    "离线演出，只在本机找词和识别。" : "优先复用缓存。联网校对只查询歌名和歌手，音频留在本机。"
                ToolTip.visible: hovered
                ToolTip.text: Accessible.description
            }
            Item { Layout.fillWidth: true; Layout.minimumWidth: 6 }
            Caption {
                objectName: "simpleOutputStatus"
                Layout.maximumWidth: view.width * .44
                text: view.outputMessage
                color: panel.liveError ? Theme.red : Theme.toneInk(panel.outputTone)
                ToolTip.visible: outputHover.hovered
                ToolTip.text: view.outputMessage
                HoverHandler { id: outputHover }
            }
            StudioButton {
                objectName: "simpleScreens"
                visible: !panel.overlayOutput
                iconName: "film"; text: "显示器"; padding: 7
                onClicked: panel.openScreenSettings()
            }
            StudioButton {
                visible: panel.overlayOutput && view.warning
                text: "连接诊断"; onClicked: panel.diagnosticsRequested()
            }
        }
        Rectangle {
            id: monitor
            objectName: "simpleMonitor"
            Layout.fillWidth: true; Layout.fillHeight: true
            radius: 12; color: "#050506"; border.color: Theme.stroke
            RowLayout {
                id: heading
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: view.tight ? 17 : 25 }
                spacing: 14
                Caption {
                    objectName: "simpleDeckName"
                    text: view.loaded ? panel.lyricDeckId + " 盘" : "歌词预览"
                    color: view.loaded ? (panel.lyricDeckId === "B" ? "#65d5e2" : Theme.accent) : Theme.muted
                    font.pixelSize: 16; font.weight: Font.DemiBold
                }
                Caption {
                    objectName: "simpleTrack"
                    Layout.fillWidth: true
                    text: view.trackName
                    color: Theme.text; font.pixelSize: view.tight ? 17 : 20; font.weight: Font.Medium
                    ToolTip.visible: songHover.hovered && truncated
                    ToolTip.text: text
                    HoverHandler { id: songHover }
                }
                Caption {
                    visible: view.loaded
                    text: view.finished ? "已结束" : deck.playing ? "播放中" : "已暂停"
                    color: deck.playing ? Theme.green : Theme.muted
                }
                Caption {
                    objectName: "simplePosition"
                    visible: view.loaded
                    text: view.finished ? "" : (deck.positionText || "00:00.000").split(".")[0]
                    font.family: Theme.numberFont; font.pixelSize: view.tight ? 16 : 19; color: Theme.text
                }
            }
            Item {
                anchors { top: heading.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; topMargin: 9; bottomMargin: 32 }
                ProgramView {
                    objectName: "simpleProgram"
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 12, parent.height * 16 / 9)
                    height: width * 9 / 16
                    compact: true
                    transparentStage: panel.overlayOutput
                    stateData: view.session
                    visible: !view.mainHint
                }
                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 100, 620)
                    spacing: 12
                    visible: !!view.mainHint
                    AppIcon {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.bottomMargin: 5
                        implicitWidth: 42; implicitHeight: 42
                        visible: !view.preparing && (view.finished || view.empty || view.available)
                        name: "prepare"; ink: Theme.accent
                    }
                    BusyIndicator {
                        Layout.alignment: Qt.AlignHCenter
                        implicitWidth: 38; implicitHeight: 38
                        running: view.preparing && !panel.hiddenLyrics && !view.autoPending
                        visible: running
                    }
                    Caption {
                        objectName: "simpleHint"
                        Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                        text: view.mainHint; color: Theme.text
                        font.pixelSize: 24; font.weight: Font.Medium
                    }
                    Caption {
                        Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                        text: view.help; wrapMode: Text.Wrap; maximumLineCount: 3
                        font.pixelSize: 15
                    }
                    DeskButton {
                        objectName: "simpleFix"
                        Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 6
                        visible: !view.available && !panel.hiddenLyrics && !view.empty && !view.autoPending && !view.englishOnly && !view.finished && !view.preparing
                        text: !panel.connected ? "连接诊断" : panel.axNeedsConfirm ? "确认歌曲" : panel.checkVersion ? "核对版本" : view.phase ? "重新查找" : panel.missingLyrics ? "准备歌词" : "查看原因"
                        onClicked: {
                            if (!panel.connected) panel.diagnosticsRequested()
                            else if (panel.axNeedsConfirm) panel.confirmDeck(panel.lyricDeckId)
                            else if (panel.checkVersion) panel.setlistRequested()
                            else if (view.phase) controller.retryAutoLyrics()
                            else if (panel.missingLyrics) panel.preparationRequested()
                            else panel.diagnosticsRequested()
                        }
                    }
                }
            }
            Caption {
                visible: view.available && !view.englishOnly && (view.serato || panel.needsReview || (panel.overlayOutput && !!panel.qualityText))
                anchors { left: parent.left; bottom: parent.bottom; leftMargin: view.tight ? 17 : 25; bottomMargin: 12 }
                text: view.serato ? (panel.needsReview ? ((deck.lyricSource === "本地识别" ? "本机识别" : deck.lyricSource) + " · 待复核") : (deck.lyricSource || "歌词已就绪"))
                    + (deck.autoFixed > 0 ? " · 已校正 " + deck.autoFixed + " 句" : "") : panel.needsReview ? "歌词待复核" : panel.qualityText
                color: panel.needsReview ? Theme.amber : Theme.muted
                font.pixelSize: 12
            }
            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 12; rightMargin: 12 }
                height: 3; color: Theme.stroke
                visible: view.loaded && view.duration > 0
                Rectangle {
                    height: parent.height; radius: 1
                    width: parent.width * Math.max(0, Math.min(1, (deck.positionMs || 0) / Math.max(1, view.duration)))
                    color: Theme.accent
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: view.tight ? 9 : 13
            Caption { text: "歌词来源"; visible: !view.tight; font.pixelSize: 14 }
            Rectangle {
                Layout.preferredWidth: sources.implicitWidth + 8
                Layout.preferredHeight: 46; radius: 9
                color: Theme.sunken; border.color: Theme.stroke
                Row {
                    id: sources
                    anchors.centerIn: parent; spacing: 3
                    Repeater {
                        model: ["auto", "A", "B"]
                        delegate: StudioButton {
                            required property string modelData
                            visible: modelData !== "auto" || !panel.rekordboxAx
                            objectName: "simpleSource-" + modelData
                            text: modelData === "auto" ? "自动" : modelData + " 盘"
                            selected: session.selectedSource === modelData
                            Accessible.name: modelData === "auto" ? "自动跟随" : "指定 " + text
                            Accessible.checkable: true; Accessible.checked: selected
                            font.pixelSize: 15
                            width: view.tight ? 67 : 88; height: 38
                            hint: view.label(modelData)
                            onClicked: view.select(modelData)
                            background: Rectangle {
                                radius: 6
                                color: parent.selected ? Theme.accentSoft : parent.hovered ? Theme.hoverSurface : "transparent"
                                border.color: parent.activeFocus ? Theme.focus : parent.selected ? Theme.accentLine : "transparent"
                            }
                        }
                    }
                }
            }
            Item { Layout.fillWidth: true }
            EnglishLyricsToggle {
                objectName: "simpleHideEnglish"
                hideEnglish: view.session.hideEnglish !== false
                font.pixelSize: 14
            }
            DeskButton {
                objectName: "simpleHide"
                text: panel.hiddenLyrics ? "恢复歌词" : "隐藏歌词"
                hint: "Ctrl+H"
                tone: panel.hiddenLyrics ? "primary" : "neutral"
                onClicked: panel.toggleLyrics()
            }
            DeskButton {
                objectName: "simpleStandalone"
                visible: !panel.outputWanted || !panel.overlayOutput
                text: panel.outputWanted ? "关闭客屏" : "打开客屏"
                tone: !panel.outputWanted && (panel.replay || panel.rekordbox) ? "primary" : "neutral"
                onClicked: panel.outputWanted ? controller.closeOutput() : controller.openStandaloneOutput()
            }
            DeskButton {
                objectName: "simpleOverlay"
                visible: panel.outputWanted ? panel.overlayOutput : !panel.rekordbox && !panel.replay
                text: panel.outputWanted ? "关闭叠加" : "叠加到 Serato"
                tone: panel.outputWanted ? "neutral" : "primary"
                onClicked: panel.outputWanted ? controller.closeOutput() : controller.openSeratoOverlay()
            }
        }
    }
}
