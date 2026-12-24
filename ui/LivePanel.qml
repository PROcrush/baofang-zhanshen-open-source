import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Item {
    id: live
    property var stateData: ({})
    property bool simpleMode: true
    signal requestSimpleMode(bool value)
    signal preparationRequested()
    signal styleRequested()
    signal diagnosticsRequested()
    signal editorRequested()
    signal apiRequested()
    signal setlistRequested()
    signal preshowRequested()
    function openScreenSettings() { controller.refreshOutputScreens(); screenPopup.open(); }
    function openGuestWishes() { openScreenContent(); contentPanel.tab = 2; contentPanel.previewActive = false; }
    function openScreenContent() { requestSimpleMode(false); rightTab = 2; }
    function confirmDeck(key) { axBinding.openFor(key) }
    function connectInput() {
        if (replay) {
            monitorRequested = true
            if (!connected) controller.reconnect()
            else controller.togglePlayback()
        } else if (rekordboxAx) controller.connectRekordboxAX()
        else if (rekordbox) controller.connectRekordbox()
        else controller.connectSerato()
    }
    function inputAt(index) { controller.setInputMode(["replay","serato","rekordbox","rekordbox_ax"][index]) }
    readonly property int inputIndex: replay ? 0 : rekordboxAx ? 3 : rekordbox ? 2 : 1
    readonly property var setlist: stateData.setlist || ({})
    readonly property var setlistNext: setlist.next || null
    readonly property var guestMessage: stateData.guestMessage || ({})
    readonly property var guestQr: stateData.guestQr || ({})
    readonly property var guestInbox: stateData.guestInbox || []
    readonly property bool canTap: ready && !hiddenLyrics
    // 输入框有焦点时不抢单键
    readonly property bool typing: !!live.Window.window && !!live.Window.window.activeFocusItem && typeof live.Window.window.activeFocusItem.cursorPosition !== "undefined"
    readonly property bool replay: stateData.inputMode ? stateData.inputMode === "replay" : stateData.mode === "replay"
    readonly property bool rekordboxAx: stateData.inputMode === "rekordbox_ax" || stateData.mode === "rekordbox_ax"
    readonly property bool rekordbox: rekordboxAx || stateData.inputMode === "rekordbox" || stateData.mode === "rekordbox"
    readonly property var axState: stateData.rekordboxAX || ({})
    readonly property string djName: rekordbox ? "rekordbox" : "Serato"
    readonly property bool small: height < 740
    readonly property bool compact: width < 1180
    readonly property int controlWidth: Math.max(265, Math.round(width * .25))
    readonly property bool hiddenLyrics: stateData.selectedSource === "none"
    readonly property var deckA: stateData.deckA || ({})
    readonly property var deckB: stateData.deckB || ({})
    readonly property var lyric: stateData.lyric || ({})
    readonly property var settings: stateData.style || ({})
    readonly property string positionDeckId: stateData.activeDeck || "A"
    readonly property string lyricDeckId: stateData.lyricAdjustmentDeck || (stateData.effectiveSource === "B" ? "B" : stateData.effectiveSource === "A" ? "A" : positionDeckId)
    readonly property var lyricDeck: lyricDeckId === "B" ? deckB : deckA
    readonly property var positionDeck: positionDeckId === "B" ? deckB : deckA
    readonly property bool connected: !stateData.stale
    readonly property bool awaitingTracks: rekordbox && !!stateData.readerConnected && !stateData.readerHasTracks && !connected
    readonly property bool ready: connected && !!lyricDeck.valid && lyricDeck.cacheState === "ready"
    readonly property bool needsReview: ready && !!lyricDeck.needsReview
    readonly property bool singleLine: settings.outputMode === "dynamic" || settings.lineMode === "single"
    readonly property bool traditional: !singleLine && settings.lineMode === "karaoke"
    // 回放直接按演示盘选词，不沿用之前真实联动留下的核验结果。
    readonly property string sourceReason: replay ? "" : (stateData.selection || {}).reasonCode || ""
    readonly property bool checkVersion: ["lyrics_ambiguous", "lyrics_invalid", "lyrics_version_mismatch"].indexOf(sourceReason) >= 0
    readonly property bool missingLyrics: lyricDeck.cacheState === "missing" || sourceReason === "lyrics_missing"
    readonly property bool sourceAvailable: ready && !hiddenLyrics && !stateData.outputBlocked && (stateData.effectiveSource === "A" || stateData.effectiveSource === "B")
    readonly property real duration: Number(positionDeck.durationMs || 0)
    readonly property int offset: Number(stateData.lyricOffsetMs || 0)
    readonly property real speed: typeof stateData.speed === "number" ? stateData.speed : (replay ? 1 : 0)
    readonly property real fader: typeof stateData.videoFader === "number" ? stateData.videoFader : -1
    readonly property var target: stateData.outputTarget || ({screenName:"", fullScreen:false})
    readonly property bool overlayOutput: stateData.outputDestination === "serato_overlay"
    readonly property var overlayStatus: stateData.overlayStatus || ({phase:"idle",detail:"尚未打开 Serato 字幕叠加"})
    readonly property var screens: stateData.outputScreens || []
    readonly property var screenLabels: ["当前显示器"].concat(screens.map(function(row){return row.label;}))
    readonly property int screenIndex: {
        if (!target.screenName) return 0;
        for (var i=0;i<screens.length;i++) if(screens[i].name===target.screenName)return i+1;
        return 0;
    }
    readonly property bool missingScreen: !!target.screenName && screenIndex===0
    readonly property var outputRecovery: stateData.outputRecovery || ({phase:"idle", detail:""})
    readonly property bool outputWanted: !!stateData.outputOpen || !!stateData.outputRequested
    readonly property bool needsScreen: missingScreen || screens.length < 2 || !target.screenName
    readonly property string outputTitle: {
        if (outputRecovery.phase === "waiting") return "输出正在重开"
        if (outputRecovery.phase === "failed") return "输出恢复失败"
        if (!stateData.outputOpen) return "输出未开启"
        if (overlayOutput) return overlayStatus.phase === "attached" ? "Serato 字幕已叠加" : overlayStatus.phase === "error" ? "字幕叠加失败" : "等待 Serato 视频窗口"
        if (missingScreen) return "显示器已断开"
        return target.fullScreen ? "客屏全屏已请求" : "客屏窗口已打开"
    }
    readonly property string outputDetail: {
        if (!stateData.outputOpen) {
            if (outputRecovery.detail) return outputRecovery.detail
            if (missingScreen) return "原显示器已断开，请重新选择显示器。"
            if (screens.length === 1 && target.fullScreen) return "只检测到一块屏，全屏会遮住控制台。"
            return "当前仅本机预览。"
        }
        if (overlayOutput) return overlayStatus.detail || "请打开 Serato Video Output"
        if (missingScreen) return "客屏已退回普通窗口，请重新选择显示器。"
        if (outputRecovery.detail) return outputRecovery.detail
        if (screens.length < 2) return "未检测到第二块屏，请检查电视连接。"
        if (!target.screenName) return "使用当前显示器。请确认电视画面或选择显示器。"
        return "请核对客屏画面 · " + target.screenName
    }
    readonly property string outputTone: {
        if (outputRecovery.phase === "failed") return "red"
        if (outputRecovery.phase === "waiting") return "amber"
        if (!stateData.outputOpen) return missingScreen || (screens.length === 1 && target.fullScreen) ? "amber" : "muted"
        if (overlayOutput) return overlayStatus.phase === "attached" ? "green" : overlayStatus.phase === "error" ? "red" : "amber"
        return needsScreen ? "amber" : "green"
    }
    readonly property string upcomingText: hiddenLyrics ? "恢复歌词后继续跟随" : !connected ? "连接恢复后显示下一句" : !sourceAvailable ? (checkVersion ? "请先核对歌词版本" : "来源就绪后显示下一句") : lyric.nextText || "等待下一句歌词"
    readonly property bool englishOnly: sourceAvailable && !!lyric.allEnglishHidden && stateData.hideEnglish !== false
    readonly property string qualityText: lyric.sweepTiming==="sentence" && settings.sweepMode!=="sentence" ? "按句估算扫色" : lyric.quality==="word" ? "字级" : lyric.quality==="sentence" ? "句级" : ""
    readonly property string readinessTitle: hiddenLyrics ? "歌词已手动隐藏" : awaitingTracks ? "rekordbox 已连接，等待曲目" : !connected ? (replay ? "回放状态已中断" : (rekordboxAx ? "等待原版 rekordbox 跟随" : rekordbox ? "等待连接 rekordbox" : "等待连接 Serato Video")) : !sourceAvailable ? "当前歌词来源未就绪" : englishOnly ? "英文字幕已隐藏" : needsReview ? lyricDeckId + " 盘歌词待复核" : lyric.waiting ? "歌词已就绪，等待开唱" : lyric.visible ? "歌词正在跟随 " + lyricDeckId + " 盘" : "歌词已就绪，等待下一句"
    readonly property string liveError: /^(自动找词设置未保存|英文歌词设置未保存|同步微调未保存|客屏设置未保存|歌曲同步设置已满|字幕布局未保存|歌词走带未保存)/.test(stateData.notice || "") ? stateData.notice : ""
    readonly property string readinessDetail: {
        if (liveError) return liveError
        if (hiddenLyrics) return "恢复时沿用原歌词来源。"
        if (awaitingTracks) return "请在 rekordbox 装入本地歌曲。"
        if (!connected) {
            if (replay) return "恢复后继续无声演示。"
            const instruction = rekordboxAx ? "打开原版并授权辅助功能。" : rekordbox ? "打开 7.2.19 测试副本。" : "请先在 Serato 打开 Video 面板。"
            return instruction + (stateData.bridgeStatus || "")
        }
        if (!sourceAvailable) {
            if (checkVersion) return "请在曲库的「歌词版本」核对。"
            return stateData.selectionReason || (rekordboxAx ? "先确认实际歌曲，再指定 A / B 盘。" : "选择已准备歌词的盘，或前往歌曲准备。")
        }
        if (englishOnly) return "在「字体文本」取消勾选「隐藏英文字幕」即可显示。"
        if (needsReview) return "可显示，文字待核对。"
        if (replay) return stateData.selectedSource === "auto" ? "自动跟随当前演示盘。" : "手动指定 " + lyricDeckId + " 盘，回放控制 " + positionDeckId + " 盘。"
        if (rekordboxAx) return "按原版位置跟随，换歌后重新确认文件。"
        if (stateData.selectedSource !== "auto") return "已手动指定 " + lyricDeckId + " 盘。切歌后按实际音频版本匹配歌词。"
        return rekordbox ? "按内部混音推子选盘，外部混音请指定 A / B。" : "按视频推子选盘，人声混音请手动接管。"
    }

    readonly property bool axNeedsConfirm: rekordboxAx && connected && !sourceAvailable && !((axState.bindings || {})[lyricDeckId] || {}).versionId
    readonly property string bannerTone: hiddenLyrics || liveError ? "red" : !connected || !sourceAvailable || needsReview ? "amber" : "green"
    function toggleLyrics() { hiddenLyrics ? controller.restoreOutput() : controller.clearOutput(); }
    function versionConflictFor(key, deck) {
        if (replay || !connected || !deck.valid) return false
        return (checkVersion && lyricDeckId === key) || deck.lyricMatchReason === "ambiguous" || deck.lyricMatchReason === "duration_mismatch"
    }
    Shortcut { sequence: "Ctrl+Shift+O"; enabled: live.visible; onActivated: live.outputWanted ? controller.closeOutput() : controller.openOutput() }
    Shortcut { sequence: "Ctrl+Alt+0"; enabled: live.visible && !live.rekordboxAx; onActivated: controller.selectSource("auto") }
    Shortcut { sequence: "Ctrl+Alt+1"; enabled: live.visible; onActivated: controller.selectSource("A") }
    Shortcut { sequence: "Ctrl+Alt+2"; enabled: live.visible; onActivated: controller.selectSource("B") }
    Shortcut { sequence: Qt.platform.os === "osx" ? "Meta+Alt+K" : "Ctrl+Alt+K"; enabled:live.visible; onActivated:controller.setLyricSweep(live.settings.sweepMode==="sentence") }
    // 现场单键：DJ 两手在打碟机上，一个键就够
    Shortcut { objectName:"liveTapShortcut"; sequence: "T"; enabled:live.visible && !live.typing && live.canTap; onActivated: controller.tapLyricSync() }
    Shortcut { sequence: "Shift+T"; enabled: live.visible && !live.typing && !!(stateData.lyricTap || {}).canUndo; onActivated: controller.undoLyricTap() }
    Shortcut { sequence: "["; enabled: live.visible && !live.typing && live.ready && live.offset>-3000; onActivated: controller.setLyricOffset(live.offset-100) }
    Shortcut { sequence: "]"; enabled: live.visible && !live.typing && live.ready && live.offset<3000; onActivated: controller.setLyricOffset(live.offset+100) }
    Shortcut { sequence: "\\"; enabled: live.visible && !live.typing && live.ready && live.offset!==0; onActivated: controller.setLyricOffset(0) }
    Shortcut { sequences: ["?", "F1"]; enabled: live.visible && !live.typing; onActivated: keyHelp.opened ? keyHelp.close() : keyHelp.open() }

    property Item commandHost
    property int leftTab: 0
    property int rightTab: 1
    property bool monitorRequested: false
    readonly property bool showMonitor: monitorRequested || rightTab === 2
    readonly property bool compactMonitor: showMonitor && small
    readonly property bool drafting: rightTab === 2 && contentPanel.previewAvailable && contentPanel.previewActive
    readonly property string sourceKeys: Qt.platform.os === "osx" ? "⌘⌥" : "Ctrl+Alt+"
    readonly property string routingLabel: {
        if (hiddenLyrics) return "歌词已隐藏"
        if (!connected) return replay ? "演示中断" : "等待连接"
        if (!sourceAvailable) return "来源未就绪"
        const selection = stateData.selectedSource === "auto" ? "自动跟随" : "手动指定"
        return selection + " " + lyricDeckId + " 盘" + (qualityText ? " · " + qualityText : "")
    }
    readonly property var preparation: stateData.preparation || ({})
    readonly property var config: preparation.config || ({})
    component ToolLink: StudioButton { implicitHeight: 30; font.pixelSize: 12; padding: 9 }
    component HeaderLine: Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Theme.hairline }

    RowLayout {
        parent: live.commandHost
        visible: live.visible && !!live.commandHost
        anchors.fill: parent; spacing: 4
        ToolLink { visible: !live.simpleMode; text:"歌曲准备"; iconName:"audio"; onClicked:live.preparationRequested() }
        ToolLink { visible: !live.simpleMode; text:"字幕特效"; iconName:"tools"; onClicked:live.styleRequested() }
        Item { Layout.fillWidth:true }
        ToolLink { visible: !live.simpleMode && !live.compact; text:"缓存曲库"; iconName:"library"; onClicked:live.setlistRequested() }
        ToolLink { visible: !live.simpleMode && !live.compact; text:"识别配置"; onClicked:live.apiRequested() }
        ToolLink {
            objectName: "liveModeSwitch"
            text: live.simpleMode ? "更多设置" : "返回简洁模式"
            iconName: live.simpleMode ? "tools" : "stage"
            hint: live.simpleMode ? "打开完整控制台，调整字幕、同步、客屏和连接" : "收起完整控制台，保持当前联动"
            onClicked: live.requestSimpleMode(!live.simpleMode)
        }
    }
    Rectangle { anchors.fill: parent; color: live.simpleMode ? Theme.canvas : "#252936" }
    Loader {
        anchors.fill: parent
        active: live.simpleMode && live.visible
        sourceComponent: Component { SimpleLiveView { panel: live } }
    }
    ColumnLayout {
        visible: !live.simpleMode
        anchors.fill: parent; anchors.margins: live.compact ? 7 : 13
        spacing: 4
        RowLayout {
            visible: !!stateData.outputOpen && live.overlayOutput
            Layout.fillWidth: true; Layout.preferredHeight: 24; spacing: 8
            Rectangle { width: 6; height: 6; radius: 3; color: live.overlayStatus.phase === "attached" ? Theme.green : live.overlayStatus.phase === "error" ? Theme.red : Theme.amber }
            Text { objectName:"liveOverlayStatus"; Layout.fillWidth: true; text: live.overlayStatus.detail || "正在定位视频输出窗口"; color: live.overlayStatus.phase === "attached" ? Theme.green : Theme.secondary; font.pixelSize: 11; elide: Text.ElideRight }
            StudioButton { objectName:"liveOverlayStyle"; text:"字幕特效"; implicitHeight: 25; onClicked:live.styleRequested() }
        }
        GridLayout {
            objectName: "liveWorkspace"
            Layout.fillWidth: true; Layout.fillHeight: true
            columns: 3; rowSpacing: 8; columnSpacing: live.compact ? 8 : 14
            ScrollView {
                objectName: "liveToolbar"; id: leftControls
                Layout.row: 0; Layout.column: 0; Layout.rowSpan: 5
                Layout.preferredWidth: Math.round(live.width*.27); Layout.fillHeight: true
                clip: true; contentWidth: availableWidth
                ColumnLayout {
                    width: leftControls.availableWidth; spacing: 10
                    LiveControlGroup {
                        inset:live.small ? 9 : 12
                        title: "联动控制"; detail: live.replay ? "回放演示" : live.connected || live.awaitingTracks ? "已连接" : "未连接"
                        DarkComboBox {
                            objectName:"liveInputModeCombo"; Layout.fillWidth:true; implicitHeight:30
                            model:["回放体验 · 无声音", "Serato 现场跟随", "rekordbox 测试副本", "rekordbox 原版跟随"]
                            currentIndex: live.inputIndex
                            onActivated: function(index) { live.inputAt(index) }
                        }
                        ActionButton {
                            objectName: "connectSeratoButton"; Layout.fillWidth:true; tone:"primary"
                            text: live.replay ? (!live.connected ? "恢复回放" : stateData.playing ? "暂停演示" : "播放无声演示")
                                              : live.connected ? "重新连接" : "连接并读取"
                            hint: live.replay ? "使用本机回放，不连接 DJ 软件。切到现场请在上方选择输入源。" : "只读连接 " + live.djName
                            onClicked: live.connectInput()
                        }
                        GridLayout {
                            Layout.fillWidth: true; columns: 2; columnSpacing: 5; rowSpacing: 5
                            ActionButton {
                                objectName:"bridgeStopButton"; Layout.fillWidth:true; implicitHeight:30
                                text: live.replay ? "回到起点" : "停止跟随"
                                enabled: live.replay ? live.connected : stateData.bridgeRunning !== false
                                onClicked: live.replay ? controller.seek(0) : controller.stopBridge()
                            }
                            ActionButton { objectName:"clearOutputButton"; Layout.fillWidth:true; text:live.hiddenLyrics ? "恢复歌词" : "隐藏歌词"; hint:live.hiddenLyrics ? "恢复之前的歌词来源，未就绪的歌曲继续隐藏" : "立即隐藏歌词，背景继续显示"; tone:live.hiddenLyrics ? "primary" : "danger"; implicitHeight:30; onClicked:live.toggleLyrics() }
                            ActionButton { Layout.fillWidth:true; text: "刷新曲库"; implicitHeight:30; onClicked: controller.rescanLibrary() }
                            ActionButton { objectName: "liveDiagnosticsButton"; Layout.fillWidth:true; text:"连接诊断"; implicitHeight:30; onClicked: live.diagnosticsRequested() }
                        }
                    }
                    LiveControlGroup {
                        inset:live.small ? 9 : 12
                        RowLayout {
                            Layout.fillWidth:true
                            Text { Layout.fillWidth:true; text:"字幕输出"; color:Theme.text; font.pixelSize:15; font.weight:Font.DemiBold }
                            StatusPill { objectName:"liveOutputStatus"; text:live.outputTitle; tone:live.outputTone }
                        }
                        Text {
                            // 为重开提示预留第二行，避免状态变化时下方的关闭按钮移位。
                            objectName:"liveOutputDetail"; Layout.fillWidth:true; Layout.preferredHeight:34
                            verticalAlignment:Text.AlignVCenter
                            text: live.outputDetail; textFormat:Text.PlainText
                            color: live.outputTone === "red" || live.outputTone === "amber" ? Theme.toneInk(live.outputTone) : Theme.secondary
                            font.pixelSize:12; wrapMode:Text.Wrap; maximumLineCount:2; elide:Text.ElideRight
                            Accessible.role:Accessible.StaticText; Accessible.name:text
                            ToolTip.visible: outputDetailHover.containsMouse && truncated; ToolTip.text:text
                            MouseArea { id:outputDetailHover; anchors.fill:parent; acceptedButtons:Qt.NoButton; hoverEnabled:true }
                        }
                        RowLayout {
                            Layout.fillWidth:true; spacing:2
                            StudioButton { objectName:"liveQuickKaraoke"; Layout.fillWidth:true; padding:3; text:"传统 KTV"; selected:live.traditional; onClicked:controller.setLiveLayout("karaoke") }
                            StudioButton { objectName:"liveQuickStandard"; Layout.fillWidth:true; padding:3; text:"简洁双行"; selected:!live.singleLine && !live.traditional; onClicked:controller.setLiveLayout("double") }
                            StudioButton { objectName:"liveQuickDynamic"; Layout.fillWidth:true; padding:3; text:"单行大字"; selected:live.singleLine; onClicked:controller.setLiveLayout("single") }
                        }
                        DarkCheckBox { text:"独立客屏动态背景"; checked:!!live.settings.dynamicBackground; onClicked:controller.setStyle("dynamicBackground",checked) }
                        GridLayout {
                            Layout.fillWidth:true; columns:2; columnSpacing:3; rowSpacing:2
                            ActionButton { Layout.fillWidth:true; objectName:"liveOutputButton"; implicitHeight:30; font.pixelSize:12; padding:12; text:live.outputWanted && !live.overlayOutput ? "关闭客屏" : live.compact ? "打开客屏" : "打开独立客屏"; tone:!live.overlayOutput && !live.outputWanted ? "primary" : "neutral"; selected:!live.overlayOutput && live.outputWanted; hint:"在独立窗口显示包房战神背景与字幕"; onClicked:live.outputWanted && !live.overlayOutput ? controller.closeOutput() : controller.openStandaloneOutput() }
                            ToolLink { Layout.fillWidth:true; objectName:"liveOverlayButton"; visible:!live.rekordbox; text:live.compact ? (live.outputWanted && live.overlayOutput ? "关闭叠加" : "Serato 叠加") : live.outputWanted && live.overlayOutput ? "关闭 Serato 字幕" : "叠加到 Serato"; selected:live.overlayOutput && live.outputWanted; hint:"将透明字幕叠加到 Serato Video Output 窗口"; onClicked:live.outputWanted && live.overlayOutput ? controller.closeOutput() : controller.openSeratoOverlay() }
                            ToolLink { id:screenButton; Layout.fillWidth:true; objectName:"liveScreenSettings"; iconName:"film"; text:"显示器"; onClicked:live.openScreenSettings() }
                            ToolLink { Layout.fillWidth:true; objectName:"liveLayersButton"; iconName:"lyrics"; text:"客屏内容"; selected:live.rightTab===2; hint:"喊话、DJ 标识和扫码祝福"; onClicked:live.openScreenContent() }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth:true
                        ToolLink { Layout.fillWidth:true; objectName:"livePreshowButton"; text:"开场自检"; onClicked:live.preshowRequested() }
                        ToolLink { Layout.fillWidth:true; objectName:"liveKeyHelpButton"; text:"快捷键"; onClicked:keyHelp.open() }
                    }
                    LiveControlGroup {
                        inset:live.small ? 9 : 12
                        title: "识别设置"
                        detail: live.config.provider === "bailian" ? "百炼识别" : "仅用于新任务"
                        RowLayout {
                            visible:live.config.provider !== "bailian"
                            Layout.fillWidth:true
                            Repeater {
                                model: [{key:"domestic",title:"国内路线"}, {key:"international",title:"国际路线"}]
                                delegate: ActionButton {
                                    required property var modelData
                                    Layout.fillWidth:true; text:modelData.title; implicitHeight:30
                                    selected:live.preparation.route === modelData.key
                                    onClicked:controller.setRecognitionRoute(modelData.key)
                                }
                            }
                        }
                        Text { Layout.fillWidth:true; text:"优先复用已有歌词。新识别需审阅后手动提交。"; color:Theme.secondary; font.pixelSize:11; wrapMode:Text.Wrap }
                        ToolLink { Layout.fillWidth:true; text:"歌曲准备与纠错"; onClicked:live.preparationRequested() }
                    }
                }
            }
            LiveControlGroup {
                objectName:"liveLinkHeader"; Layout.row:0; Layout.column:1
                inset:live.compactMonitor ? 6 : 12
                RowLayout {
                    Layout.fillWidth:true
                    Rectangle { visible:!live.compactMonitor; implicitWidth:38; implicitHeight:38; radius:10; color:"#30243f"; AppIcon { anchors.centerIn:parent; width:23; height:23; name:"stage"; ink:Theme.accent } }
                    ColumnLayout {
                        Layout.fillWidth:true; spacing:2
                        Text { Layout.fillWidth:true; text:live.replay ? "无声回放" : live.djName + " 联动"; color:Theme.text; font.pixelSize:live.compactMonitor ? 16 : live.compact ? 20 : 25; font.bold:true }
                        Text { visible:!live.compactMonitor; Layout.fillWidth:true; text:live.replay ? "切换输入源可连接打碟机。" : live.rekordboxAx ? "原版只读 · 手动确认歌曲并指定来源" : "只读跟随 · 播放和混音请在 " + live.djName + " 操作"; color:Theme.secondary; font.pixelSize:12; elide:Text.ElideRight }
                    }
                    ActionButton { objectName:"exitLiveLink"; text:"退出联动"; implicitHeight:live.compactMonitor ? 26 : 32; onClicked:{if (!live.replay) controller.stopBridge(); live.editorRequested();} }
                }
                    Rectangle {
                        objectName:"liveReadinessBanner"
                        Layout.fillWidth:true; Layout.preferredHeight:32
                        color:"transparent"
                        HeaderLine {}
                        RowLayout {
                            anchors.fill:parent; anchors.leftMargin:14; anchors.rightMargin:8; spacing:10
                            Rectangle { width:7; height:7; radius:4; color:Theme.toneInk(live.bannerTone) }
                            Text { objectName:"liveReadinessTitle"; text:live.liveError ? "设置未保存，请检查" : live.readinessTitle; color:Theme.text; font.pixelSize:14; font.weight:Font.Medium; elide:Text.ElideRight; Layout.maximumWidth:parent.width*.56; Accessible.role:Accessible.StaticText; Accessible.name:text }
                            Text {
                                objectName:"liveReadinessDetail"; Layout.fillWidth:true; text:live.readinessDetail; textFormat:Text.PlainText; color:live.liveError ? Theme.red : Theme.muted; font.pixelSize:11; elide:Text.ElideRight
                                Accessible.role:Accessible.StaticText; Accessible.name:text
                                ToolTip.visible:readinessHover.containsMouse; ToolTip.text:text
                                MouseArea { id:readinessHover; anchors.fill:parent; acceptedButtons:Qt.NoButton; hoverEnabled:true }
                            }
                            ActionButton {
                                objectName:"liveNextAction"; visible:live.hiddenLyrics || !live.connected || !live.sourceAvailable || live.needsReview
                                text:live.hiddenLyrics ? "恢复歌词" : live.axNeedsConfirm ? "确认 " + live.lyricDeckId + " 盘歌曲" : !live.connected ? (live.replay ? "恢复回放" : "查看连接帮助") : live.checkVersion ? "去曲库核对" : live.sourceAvailable && live.needsReview ? "复核歌词" : live.ready ? "指定 " + live.lyricDeckId + " 盘" : live.missingLyrics ? "准备这首歌" : "查看原因"
                                tone:"primary"; implicitHeight:30; font.pixelSize:12; padding:12
                                onClicked:{
                                    if(live.hiddenLyrics)controller.restoreOutput();
                                    else if(live.axNeedsConfirm)axBinding.openFor(live.lyricDeckId);
                                    else if(!live.connected)live.replay ? controller.reconnect() : live.diagnosticsRequested();
                                    else if(live.checkVersion)live.setlistRequested();
                                    else if(live.sourceAvailable && live.needsReview)live.preparationRequested();
                                    else if(live.ready)controller.selectSource(live.lyricDeckId);
                                    else if(live.missingLyrics)live.preparationRequested();
                                    else live.diagnosticsRequested();
                                }
                            }
                        }
                    }
            }
            PanelCard {
                objectName: "monitorRail"
                Layout.row: 1; Layout.column: 1; Layout.fillWidth: true; color:"transparent"; border.width:0
                Layout.preferredHeight: live.rekordboxAx ? 205 : live.showMonitor ? (live.small ? 164 : 181) : 202
                ColumnLayout {
                    anchors.fill:parent; spacing:0
                    Item {
                        Layout.fillWidth: true; Layout.preferredHeight: 34
                        RowLayout {
                            anchors.fill: parent; spacing: 2
                            TextTab { objectName:"liveLeftTab-decks"; text:"双盘监看"; Layout.preferredWidth:88; selected:live.leftTab===0; onClicked:live.leftTab=0 }
                            TextTab { objectName:"liveLeftTab-setlist"; text:"今晚歌单"; Layout.preferredWidth:88; selected:live.leftTab===1; onClicked:live.leftTab=1 }
                            Rectangle {
                                objectName:"liveSetlistCard"; Layout.fillWidth:true; Layout.fillHeight:true
                                color:setlistHover.containsMouse ? Theme.wash : "transparent"
                                Accessible.role:Accessible.Button; Accessible.name:"今晚歌单，" + setlistLine.text
                                MouseArea { id:setlistHover; anchors.fill:parent; hoverEnabled:true; cursorShape:Qt.PointingHandCursor; onClicked:live.leftTab=1 }
                                RowLayout {
                                    anchors.fill:parent; anchors.leftMargin:12; anchors.rightMargin:12; spacing:6
                                    Rectangle { visible:!!live.setlistNext; width:7; height:7; radius:4; color:Theme.toneInk(!live.setlistNext ? "muted" : live.setlistNext.state==="ready" ? "green" : live.setlistNext.state==="review" ? "amber" : "red") }
                                    Text { id:setlistLine; objectName:"liveSetlistNext"; Layout.fillWidth:true; text:live.setlistNext ? "下一首 · " + live.setlistNext.title : Number(live.setlist.total||0) ? "歌单已放完" : "到曲库排好今晚的歌"; color:live.setlistNext ? Theme.text : Theme.muted; font.pixelSize:12; elide:Text.ElideRight }
                                    Text { objectName:"liveSetlistProgress"; text:Number(live.setlist.total||0) ? Number(live.setlist.played||0) + " / " + Number(live.setlist.total||0) : ""; color:Theme.muted; font.pixelSize:11; font.family: Theme.numberFont }
                                }
                            }
                            StudioButton { objectName:"rekordboxAXAccessButton"; visible:live.rekordboxAx; text:"辅助功能权限"; implicitHeight:26; onClicked:controller.requestRekordboxAXAccess() }
                        }
                        HeaderLine {}
                    }
                    StackLayout {
                        Layout.fillWidth:true; Layout.fillHeight:true; currentIndex:live.leftTab
                        ColumnLayout {
                            spacing: 3
                            RowLayout {
                                Layout.fillWidth: true; Layout.fillHeight: true
                                Layout.margins: 5; spacing: 6
                                Repeater {
                                    model: ["A", "B"]
                                    delegate: DeckCard {
                                        required property string modelData
                                        Layout.fillWidth:true; Layout.fillHeight:true; Layout.preferredWidth:1
                                        deckId:modelData
                                        deck:live.connected ? (deckId==="A" ? live.deckA : live.deckB) : ({})
                                        active:live.sourceAvailable && stateData.effectiveSource===deckId
                                        versionConflict:live.versionConflictFor(deckId, deck)
                                        replay:live.replay; observedOnly:live.rekordboxAx
                                        binding:(live.axState.bindings || {})[deckId] || ({})
                                        onLoadRequested:controller.setDeck(deckId)
                                        onPreparationRequested:live.preparationRequested()
                                        onVersionRequested:live.setlistRequested()
                                        onConfirmRequested:axBinding.openFor(deckId)
                                    }
                                }
                            }
                        }
                        ColumnLayout {
                            spacing:6
                            RowLayout {
                                Layout.fillWidth:true; Layout.leftMargin:12; Layout.rightMargin:8; Layout.topMargin:8
                                Text { Layout.fillWidth:true; text:Number(live.setlist.total||0) ? "已放 " + Number(live.setlist.played||0) + " / " + Number(live.setlist.total||0) : "还没排歌"; color:Theme.muted; font.pixelSize:11 }
                                StudioButton { objectName:"liveSetlistEdit"; text:"去曲库排歌"; implicitHeight:26; font.pixelSize:11; padding:9; onClicked:live.setlistRequested() }
                            }
                            ListView {
                                objectName:"liveSetlistList"
                                Layout.fillWidth:true; Layout.fillHeight:true; clip:true; spacing:2
                                model:live.setlist.items || []
                                delegate: Rectangle {
                                    required property var modelData
                                    width:ListView.view.width; height:36
                                    color:modelData.onDeck ? Theme.wash : "transparent"
                                    opacity:modelData.played ? 0.5 : 1
                                    RowLayout {
                                        anchors.fill:parent; anchors.leftMargin:12; anchors.rightMargin:10; spacing:8
                                        Text { text:String(modelData.index+1); color:Theme.muted; font.family:Theme.numberFont; font.pixelSize:11; Layout.preferredWidth:16; horizontalAlignment:Text.AlignRight }
                                        Rectangle { width:6; height:6; radius:3; color:Theme.toneInk(modelData.state==="ready" ? "green" : modelData.state==="review" ? "amber" : "red") }
                                        Text { Layout.fillWidth:true; text:modelData.title; color:Theme.text; font.pixelSize:12; font.strikeout:modelData.played; elide:Text.ElideRight }
                                        Text { text:modelData.onDeck ? "在盘上" : modelData.played ? "已放" : modelData.state==="ready" ? "" : modelData.label; color:modelData.onDeck ? Theme.accent : Theme.muted; font.pixelSize:10 }
                                    }
                                }
                                Text { anchors.centerIn:parent; visible:(live.setlist.items || []).length===0; text:"在曲库点「加入歌单」"; color:Theme.muted; font.pixelSize:12 }
                            }
                        }
                    }
                }
            }
            LiveControlGroup {
                objectName:"liveRoutingCard"; Layout.row:2; Layout.column:1
                inset:live.compactMonitor ? 6 : 12
                title:live.rekordboxAx ? "歌词来源" : live.rekordbox ? "混音交叉推子" : "视频交叉推子"
                detail:live.routingLabel
                VideoFader { objectName:"videoFaderMeter"; visible:!live.rekordboxAx; Layout.fillWidth:true; Layout.preferredHeight:26; value:live.connected ? live.fader : -1; sourceLabel:live.rekordbox ? "混音推子" : "视频推子" }
                RowLayout {
                    Layout.fillWidth:true; spacing:4
                        Rectangle {
                            Layout.fillWidth:true; Layout.preferredHeight:30; radius:Theme.radiusControl; color:Theme.wash; border.color:Theme.hairline
                            RowLayout {
                                anchors.fill:parent; anchors.margins:3; spacing:2
                                Repeater {
                                    model:[{key:"auto",label:"自动",hint:(live.replay ? "跟随演示盘" : "按视频推子选盘，混合人声需人工判断") + " · " + live.sourceKeys + "0"},{key:"A",label:"A 盘",hint:"只显示 A 盘歌词 · " + live.sourceKeys + "1"},{key:"B",label:"B 盘",hint:"只显示 B 盘歌词 · " + live.sourceKeys + "2"}]
                                    delegate:StudioButton {
                                        required property var modelData
                                        Layout.fillWidth:true; Layout.fillHeight:true
                                        objectName:"source-"+modelData.key; text:modelData.label; enabled:!(live.rekordboxAx && modelData.key === "auto"); hint:modelData.key === "auto" && live.rekordboxAx ? "原版跟随本轮请手动指定 A / B 盘" : modelData.key === "auto" && live.rekordbox ? "按内部混音推子选盘；THRU、同侧分配和外部混音时请指定 A / B" : modelData.hint
                                        selected:stateData.selectedSource===modelData.key
                                        Accessible.name:modelData.key === "auto" ? "自动跟随" : "指定 " + modelData.label
                                        onClicked:controller.selectSource(modelData.key)
                                    }
                                }
                            }
                        }

                    StudioButton { objectName:"liveMonitorToggle"; visible:live.rightTab!==2; text:live.replay ? "回放监看" : "客屏监看"; selected:live.monitorRequested; onClicked:live.monitorRequested=!live.monitorRequested }
                }
                Text { visible:!live.showMonitor; Layout.fillWidth:true; text:live.replay ? "选「自动」跟随演示盘，指定 A / B 只切换歌词来源。" : live.rekordboxAx ? "确认实际歌曲后，手动指定 A 或 B 盘。" : live.rekordbox ? "按当前混音路由跟随，需要时可手动接管。" : "中间 48–52% 保持原侧，选中侧未就绪时隐藏歌词。"; color:Theme.secondary; font.pixelSize:12; wrapMode:Text.Wrap }
            }
            Item { Layout.row:4; Layout.column:1; Layout.fillHeight:true; visible:!live.showMonitor }
            PanelCard {
                Layout.row: 3; Layout.column: 1; Layout.rowSpan:2; visible:live.showMonitor
                objectName:"programPreviewFrame"; Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumWidth:320
                ColumnLayout {
                    anchors.fill:parent; spacing:0
                    Rectangle {
                        Layout.fillWidth:true; Layout.fillHeight:true; color:Theme.sunken
                        ColumnLayout {
                            anchors.fill:parent; spacing:0
                            RowLayout {
                                visible:live.rightTab===2 && contentPanel.previewAvailable
                                Layout.fillWidth:true; Layout.preferredHeight:28; Layout.leftMargin:10; Layout.rightMargin:10
                                TextTab { objectName:"screenPreviewLive"; text:"现场画面"; selected:!contentPanel.previewActive; onClicked:contentPanel.previewActive=false }
                                TextTab { objectName:"screenPreviewDraft"; text:"待上屏"; selected:contentPanel.previewActive; onClicked:contentPanel.previewActive=true }
                                Text { objectName:"screenPreviewLabel"; Layout.fillWidth:true; text:contentPanel.previewActive ? (contentPanel.previewExample ? "模板示例 · 请先填写或导入素材" : "仅本机可见 · 点击上屏才发布") : live.outputTitle; color:contentPanel.previewActive ? Theme.amber : Theme.toneInk(live.outputTone); font.pixelSize:10; elide:Text.ElideRight }
                            }
                            Item {
                                Layout.fillWidth:true; Layout.fillHeight:true
                                ProgramView {
                                    id:liveProgramPreview; anchors.centerIn:parent; width:Math.max(0,Math.min(parent.width-8,(parent.height-8)*16/9)); height:width*9/16
                                    stateData:live.drafting ? contentPanel.previewState : live.stateData
                                    compact:true; transparentStage:live.overlayOutput; radius:6
                                    Rectangle {
                                        objectName:"screenLyricSafeGuide"; visible:live.drafting
                                        x:parent.width*.045; y:Math.max(0,Math.min(.7,(Number(live.settings.verticalPosition || 56)/100)-.1))*parent.height
                                        width:parent.width*.91; height:parent.height*.26; color:"transparent"; border.color:"#667E718C"; radius:4
                                        Text { anchors.right:parent.right; anchors.bottom:parent.bottom; anchors.margins:4; text:"歌词区域 · 注意避让"; color:Theme.muted; font.pixelSize:9 }
                                    }
                                }
                            }
                        }
                    }
                    ControlSlider {
                        id:playhead; objectName:"playheadSlider"; Layout.fillWidth:true; Layout.preferredHeight:18; Layout.leftMargin:10; Layout.rightMargin:10; Layout.topMargin:4
                        visible:live.duration>0 && !live.drafting; from:0; to:Math.max(1,live.duration/1000); value:Number(live.positionDeck.positionMs||0)/1000
                        enabled:live.replay && live.connected
                        Accessible.name:live.replay ? "回放播放位置" : "只读源播放位置"
                        onMoved:controller.seek(value)
                    }
                    // 播放条：时间在左，播放键居中，速度在右（同歌暮播放器）
                    Item {
                        Layout.fillWidth:true; id: liveTransport; readonly property bool stacked: width < 570 && live.replay
                        visible:!live.drafting
                        Layout.preferredHeight: stacked ? 64 : 40
                        RowLayout {
                            anchors.left:parent.left; anchors.leftMargin:14; anchors.verticalCenter:parent.verticalCenter; anchors.verticalCenterOffset:liveTransport.stacked ? -15 : 0; spacing:6
                            Text { objectName:"sourcePositionTitle"; text:live.positionDeckId + " 盘" + (live.replay ? " · 回放" : " · 只读"); color:Theme.muted; font.pixelSize:11 }
                            Text { text:live.positionDeck.positionText || "--:--.---"; color:Theme.accent; font.family: Theme.numberFont; font.pixelSize:12 }
                            Text { objectName:"unknownDurationNotice"; visible:live.duration<=0; text:"总时长未解析"; color:Theme.muted; font.pixelSize:11 }
                        }
                        Row {
                            anchors.centerIn:parent; anchors.verticalCenterOffset:liveTransport.stacked ? 15 : 0; spacing:4
                            visible:live.replay
                            StudioButton { objectName:"replayRestartButton"; iconName:"previous"; iconOnly:true; text:"回到起点"; implicitHeight:30; enabled:live.replay && live.connected; onClicked:controller.seek(0) }
                            ActionButton { objectName:"playbackButton"; text:stateData.playing ? "暂停演示" : "播放演示"; tone:"primary"; implicitHeight:30; font.pixelSize:12; padding:12; enabled:live.replay && live.connected; onClicked:controller.togglePlayback() }
                            StudioButton { objectName:"loopButton"; text:"循环"; hint:"循环 8–16 秒"; implicitHeight:30; font.pixelSize:12; selected:!!stateData.loopEnabled; enabled:live.replay && live.connected; onClicked:controller.toggleLoop() }
                        }
                        Text { objectName:"speedValueText"; visible:!live.replay && !live.rekordboxAx; anchors.centerIn:parent; text:"速度 " + live.speed.toFixed(2)+"×"; color:Theme.secondary; font.family: Theme.numberFont; font.pixelSize:12 }
                        Text { objectName:"rekordboxAXPlaybackNotice"; visible:live.rekordboxAx; anchors.centerIn:parent; text:"播停与速度未提供"; color:Theme.muted; font.pixelSize:11 }
                        RowLayout {
                            anchors.right:parent.right; anchors.rightMargin:8; anchors.verticalCenter:parent.verticalCenter; anchors.verticalCenterOffset:liveTransport.stacked ? -15 : 0; spacing:6
                            visible:live.replay
                            ControlSlider { objectName:"speedSlider"; Layout.preferredWidth:live.compact ? 54 : 80; Layout.preferredHeight:22; from:0.8; to:1.2; stepSize:0.01; value:live.speed; enabled:live.replay && live.connected; Accessible.name:"回放速度"; onMoved:controller.setSpeed(value) }
                            Text { text:live.speed.toFixed(2)+"×"; color:Theme.secondary; font.family: Theme.numberFont; font.pixelSize:11 }
                            StudioButton { objectName:"disconnectButton"; text:stateData.stale ? "恢复" : "模拟中断"; implicitHeight:26; font.pixelSize:11; padding:8; hint:"只用于演示失联后的隐藏行为"; onClicked:stateData.stale ? controller.reconnect() : controller.simulateDisconnect() }
                        }
                    }
                    Rectangle { Layout.fillWidth:true; Layout.preferredHeight:1; color:Theme.hairline }
                    RowLayout {
                        Layout.fillWidth:true; Layout.preferredHeight:40; Layout.leftMargin:14; Layout.rightMargin:10; spacing:8
                        Text { text:"下一句"; color:Theme.muted; font.pixelSize:11 }
                        Text {
                            objectName:"liveUpcomingLyric"; Layout.fillWidth:true; text:live.upcomingText; textFormat:Text.PlainText; color:live.sourceAvailable && !live.hiddenLyrics && live.lyric.nextText ? Theme.text : Theme.secondary; font.pixelSize:14; font.weight:Font.Medium; elide:Text.ElideRight
                            Accessible.role:Accessible.StaticText; Accessible.name:"下一句，"+text
                            ToolTip.visible:upcomingHover.containsMouse; ToolTip.text:text
                            MouseArea { id:upcomingHover; anchors.fill:parent; acceptedButtons:Qt.NoButton; hoverEnabled:true }
                        }
                        Text { visible:!live.compact; text:live.sourceAvailable && !live.hiddenLyrics ? live.lyricDeckId + " 盘" + (live.qualityText ? " · " + live.qualityText : "") : "歌词未显示"; color:Theme.muted; font.pixelSize:11 }

                    }
                }
            }
            PanelCard {
                Layout.row: 0; Layout.column: 2; Layout.rowSpan: 5
                objectName:"sourceControlBar"; Layout.preferredWidth:live.controlWidth; Layout.minimumWidth:live.controlWidth; Layout.maximumWidth:live.controlWidth; Layout.fillHeight:true
                ColumnLayout {
                    anchors.fill:parent; spacing:0
                    Text { objectName:"liveInspectorTitle"; Layout.fillWidth:true; Layout.margins:10; text:live.rightTab === 2 ? "客屏内容 · 确认后发布" : live.rightTab === 0 ? "歌词同步" : "字体文本 · 实时生效"; color:Theme.text; font.pixelSize:15; font.weight:Font.DemiBold }
                    Item {
                        Layout.fillWidth:true; Layout.preferredHeight:40
                        Rectangle { anchors.top:parent.top; width:parent.width; height:1; color:Theme.hairline }
                        RowLayout {
                            anchors.fill:parent; spacing:0
                            TextTab { objectName:"liveTab-sync"; Layout.fillWidth:true; text:"同步"; selected:live.rightTab===0; onClicked:live.rightTab=0 }
                            TextTab { objectName:"liveTab-style"; Layout.fillWidth:true; text:"字体文本"; selected:live.rightTab===1; onClicked:live.rightTab=1 }
                            TextTab { objectName:"liveTab-message"; Layout.fillWidth:true; text:"客屏内容"; selected:live.rightTab===2; onClicked:live.rightTab=2 }
                        }
                        HeaderLine {}
                    }
                    StackLayout {
                        Layout.fillWidth:true; Layout.fillHeight:true; currentIndex:live.rightTab
                        ColumnLayout {
                            spacing:8
                            Text { Layout.fillWidth:true; Layout.leftMargin:12; Layout.rightMargin:12; Layout.topMargin:10; text:live.lyricDeckId + " 盘 · 只存当前歌曲"; color:Theme.muted; font.pixelSize:11; elide:Text.ElideRight }
                            ActionButton {
                                objectName:"liveTapSync"; Layout.fillWidth:true; Layout.leftMargin:12; Layout.rightMargin:12; text:"打拍对齐  T"; tone:"primary"; implicitHeight:38
                                enabled:live.canTap
                                hint:"听到一句刚开唱时按一下，整首歌词对齐到这一刻，不改歌词时码"
                                onClicked:controller.tapLyricSync()
                            }
                            RowLayout {
                                Layout.fillWidth:true; Layout.leftMargin:12; Layout.rightMargin:12; spacing:4
                                StudioButton { objectName:"liveOffsetEarlier"; Layout.fillWidth:true; text:"提前 0.1s"; hint:"歌词比人声慢时使用 · [ 键"; enabled:live.ready && live.offset>-3000; implicitHeight:30; onClicked:controller.setLyricOffset(live.offset-100) }
                                Text { objectName:"liveOffsetValue"; Layout.preferredWidth:56; horizontalAlignment:Text.AlignHCenter; text:(live.offset>0 ? "+" : "")+live.offset+" ms"; color:live.offset===0 ? Theme.secondary : Theme.accent; font.family: Theme.numberFont; font.pixelSize:12 }
                                StudioButton { objectName:"liveOffsetLater"; Layout.fillWidth:true; text:"延后 0.1s"; hint:"歌词比人声快时使用 · ] 键"; enabled:live.ready && live.offset<3000; implicitHeight:30; onClicked:controller.setLyricOffset(live.offset+100) }
                            }
                            RowLayout {
                                Layout.fillWidth:true; Layout.leftMargin:12; Layout.rightMargin:12; spacing:4
                                StudioButton { objectName:"liveTapUndo"; text:"撤销打拍"; hint:"撤销上一次打拍 · Shift+T"; enabled:!!(stateData.lyricTap || {}).canUndo; implicitHeight:28; font.pixelSize:12; onClicked:controller.undoLyricTap() }
                                Item { Layout.fillWidth:true }
                                StudioButton { objectName:"liveOffsetReset"; text:"归零"; hint:"同步微调归零 · \\ 键"; enabled:live.ready && live.offset!==0; implicitHeight:28; font.pixelSize:12; onClicked:controller.setLyricOffset(0) }
                            }
                            Item { Layout.fillHeight:true }
                        }
                        LiveTypeInspector { Layout.fillWidth:true; Layout.fillHeight:true; Layout.margins:6; settings:live.settings; duet:!!stateData.duetColors; hideEnglish:stateData.hideEnglish !== false; onPresetsRequested:live.styleRequested() }
                        ScreenContentPanel { id:contentPanel; stateData:live.stateData }
                    }
                }
            }
        }
    }
    RekordboxAxBinding {
        id:axBinding; axState:live.axState
        width:Math.min(680,live.width-28); x:(live.width-width)/2; y:Math.max(12,(live.height-height)/2)
    }
    Popup {
        id:screenPopup; objectName:"liveScreenPopup"; width:355; height:238; padding:16
        x:Math.max(14,live.width-width-14); y:54
        closePolicy:Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background:Rectangle { color:Theme.elevated; radius:Theme.radiusCard; border.color:Theme.strokeStrong }
        ColumnLayout {
            anchors.fill:parent; spacing:10
            Text { text:"客屏显示器"; color:Theme.text; font.pixelSize:16; font.weight:Font.Medium }
            DarkComboBox { objectName:"liveOutputScreenCombo"; Layout.fillWidth:true; model:live.screenLabels; currentIndex:live.screenIndex; onActivated:controller.setOutputTarget(index===0 ? "" : live.screens[index-1].name, live.target.fullScreen) }
            DarkCheckBox { objectName:"liveFullscreenToggle"; text:"全屏显示客屏"; checked:!!live.target.fullScreen; palette.windowText:Theme.text; onClicked:controller.setOutputTarget(live.target.screenName,checked) }
            Text { Layout.fillWidth:true; text:live.missingScreen ? "保存的显示器已断开，客屏退回普通窗口。请重新选择。" : "设置立即作用于独立输出窗口。断开显示器时返回普通窗口。"; color:live.missingScreen ? Theme.amber : Theme.secondary; font.pixelSize:11; wrapMode:Text.Wrap }
            RowLayout {
                Layout.fillWidth:true
                StudioButton { objectName:"liveRefreshScreens"; text:"刷新显示器"; onClicked:controller.refreshOutputScreens() }
                Item { Layout.fillWidth:true }
                StudioButton { text:"完成"; tone:"primary"; onClicked:screenPopup.close() }
            }
        }
    }
    Popup {
        id:keyHelp; objectName:"liveKeyHelp"; width:Math.min(420, live.width-28); padding:18
        x:(live.width-width)/2; y:Math.max(12,(live.height-height)/2); modal:true
        closePolicy:Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background:Rectangle { color:Theme.elevated; radius:Theme.radiusCard; border.color:Theme.strokeStrong }
        readonly property string mod: Qt.platform.os === "osx" ? "⌃" : "Ctrl+"
        contentItem: ColumnLayout {
            spacing:8
            Text { text:"现场快捷键"; color:Theme.text; font.pixelSize:16; font.weight:Font.Medium }
            Repeater {
                model:[
                    {k:"T", d:"打拍对齐：一句刚开唱时按"},
                    {k:"Shift+T", d:"撤销上一次打拍"},
                    {k:"[  /  ]", d:"歌词提前 / 延后 0.1 秒"},
                    {k:"\\", d:"同步微调归零"},
                    {k:keyHelp.mod+"H", d:"隐藏 / 恢复歌词"},
                    {k:live.sourceKeys+"1 / 2", d:"指定 A / B 盘"},
                    {k:live.sourceKeys+"0", d:live.rekordboxAx ? "原版跟随需手动选盘" : "自动跟随"},
                    {k:(Qt.platform.os === "osx" ? "⌃⌥K" : "Ctrl+Alt+K"), d:"歌词走带开关"},
                    {k:(Qt.platform.os === "osx" ? "⌘⇧O" : "Ctrl+Shift+O"), d:"打开 / 关闭客屏"},
                    {k:"?", d:"打开这张表"},
                    {k:"MIDI", d:"设置与帮助 → MIDI 控制器"}]
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth:true; spacing:12
                    Rectangle {
                        Layout.preferredWidth:116; Layout.preferredHeight:24; radius:5; color:Theme.sunken
                        Text { anchors.centerIn:parent; text:modelData.k; color:Theme.accent; font.family: Theme.numberFont; font.pixelSize:12 }
                    }
                    Text { Layout.fillWidth:true; text:modelData.d; color:Theme.text; font.pixelSize:13; elide:Text.ElideRight }
                }
            }
            RowLayout {
                Layout.fillWidth:true; Layout.topMargin:4
                Text { Layout.fillWidth:true; text:"单键只在现场页有效。"; color:Theme.muted; font.pixelSize:11 }
                StudioButton { objectName:"liveKeyHelpClose"; text:"知道了"; tone:"primary"; onClicked:keyHelp.close() }
            }
        }
    }
}
