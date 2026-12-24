import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: card
    objectName: "deckCard-" + deckId
    property string deckId: "A"
    property var deck: ({})
    property bool active: false
    property bool replay: true
    property bool observedOnly: false
    property bool versionConflict: false
    // 原版 AX：每盘的实际文件确认状态（来自 controller.state.rekordboxAX.bindings）
    property var binding: ({})
    readonly property bool confirmed: !!binding.versionId
    readonly property bool dense: height < 150
    readonly property bool narrow: width < 285
    readonly property string cacheState: deck.cacheState || (deck.valid ? (deck.quality === "暂无歌词" || deck.quality === "unavailable" ? "missing" : "ready") : "missing")
    readonly property string cacheText: deck.cacheLabel || (cacheState === "ready" ? "缓存就绪" : cacheState === "preparing" ? "准备中" : cacheState === "suspended" ? "已挂起" : cacheState === "error" ? "准备失败" : "待准备")
    readonly property string cacheSummary: {
        if (!deck.valid) return "等待曲目状态"
        if (card.emptyDeck) return "等待上歌"
        if (versionConflict) return "版本待核对"
        if (cacheState === "ready") {
            if (!deck.lyricSource) return deck.needsReview ? "歌词待复核" : "歌词已就绪"
            if (!narrow) return cacheText
            return deck.needsReview ? "歌词待复核" : deck.lyricSource + " · 就绪"
        }
        if (cacheState === "preparing") return "正在核验歌曲"
        if (cacheState === "missing") return "尚无歌词"
        if (cacheState === "error") return "歌曲核验失败"
        return cacheState === "suspended" ? "准备已挂起" : "等待核验"
    }
    signal loadRequested()
    readonly property bool emptyDeck: !replay && !observedOnly && deck.valid === true && !deck.path && deck.title === "未加载曲目"
    signal preparationRequested()
    signal versionRequested()
    signal confirmRequested()
    color: active ? "#201c2a" : "#16171e"
    border.color: active ? Theme.cardTintLine : "#3b3c47"
    border.width: 1
    radius: 13
    implicitHeight: observedOnly ? 142 : 108
    AccentBar {
        visible: card.active; vertical: true
        anchors.left: parent.left; anchors.leftMargin: 1; anchors.verticalCenter: parent.verticalCenter
        width: 2; height: Math.min(40, parent.height - 24)
    }
    ColumnLayout {
        objectName: "deckContents-" + card.deckId
        anchors.fill: parent; anchors.margins: card.dense ? 9 : 14; anchors.leftMargin: card.dense ? 11 : 16; spacing: card.dense ? 4 : 7
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Text { Layout.fillWidth: true; text: card.deckId === "A" ? "DECK 1 · A" : "DECK 2 · B"; Accessible.name: card.deckId + " 盘"; color: card.deckId === "A" ? "#b379ff" : "#39cbd7"; font.family: Theme.numberFont; font.pixelSize: 13; font.bold: true }
            Text { text: card.active ? "当前歌词来源" : "待命"; color: card.active ? Theme.accent : Theme.secondary; font.pixelSize: 11 }
        }
        Text {
            Layout.fillWidth: true
            text: !card.deck.valid && !card.replay ? "等待加载曲目" : (card.deck.title || "等待载入曲目")
            color: Theme.text; font.pixelSize: card.dense ? 13 : 16; font.weight: Font.Medium
            elide: Text.ElideRight; textFormat: Text.PlainText
            ToolTip.visible: titleHover.containsMouse && !!card.deck.title
            ToolTip.text: card.deck.title || ""
            MouseArea { id: titleHover; anchors.fill: parent; acceptedButtons: Qt.NoButton; hoverEnabled: true }
        }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: !card.deck.valid ? "--:--.---" : card.deck.positionText || "--:--.---"
                color: card.deck.valid ? Theme.text : Theme.secondary
                font.family: Theme.numberFont; font.pixelSize: card.dense ? 17 : 26; font.weight: Font.DemiBold
                fontSizeMode: Text.HorizontalFit; minimumPixelSize: 13
            }
            Text { objectName:"deckPlaybackState-"+card.deckId; visible: !!card.deck.valid; text: card.observedOnly ? "位置直读" : card.deck.playing ? "播放中" : "已暂停"; color: card.deck.playing ? Theme.green : Theme.secondary; font.pixelSize: 11 }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 2; color: Theme.strokeStrong
            Rectangle { visible: !!card.deck.valid; height:parent.height; width:parent.width*Math.max(0,Math.min(1,Number(card.deck.positionMs || 0)/Math.max(1,Number(card.deck.durationMs || 0)))); color:card.active ? Theme.accent : Theme.secondary }
        }
        RowLayout {
            visible: card.observedOnly
            Layout.fillWidth: true; spacing: 6
            Rectangle { width: 6; height: 6; radius: 3; color: card.confirmed ? Theme.green : Theme.amber }
            Text {
                objectName: "deckAXBinding-" + card.deckId
                Layout.fillWidth: true
                text: card.confirmed ? "已确认文件" : (card.binding.status || "待确认当前歌曲")
                color: card.confirmed ? Theme.green : Theme.amber; font.pixelSize: 11; elide: Text.ElideRight
                ToolTip.visible: bindingHover.containsMouse && !!card.binding.path
                ToolTip.text: card.binding.path || ""
                MouseArea { id: bindingHover; anchors.fill: parent; acceptedButtons: Qt.NoButton; hoverEnabled: true }
            }
            StudioButton {
                objectName: "bindRekordboxAX-" + card.deckId
                text: card.confirmed ? "重新确认" : "确认 " + card.deckId + " 盘歌曲"
                selected: !card.confirmed
                implicitHeight: card.dense ? 25 : 28; font.pixelSize: 11
                hint: "手动核对 " + card.deckId + " 盘实际音频文件"
                onClicked: card.confirmRequested()
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 2
            StatusPill {
                objectName: "deckCache-" + card.deckId
                implicitHeight: card.dense ? 22 : 24
                text: card.cacheSummary
                tone: !card.deck.valid || card.emptyDeck ? "muted" : card.cacheState === "error" ? "red" : card.cacheState === "ready" && !card.deck.needsReview && !card.versionConflict ? "green" : "amber"
                Accessible.description: card.cacheText
                ToolTip.visible: cacheHover.containsMouse
                ToolTip.text: card.emptyDeck ? "请在 DJ 软件中加载曲目" : card.deck.bindingMessage || card.deck.errorText || card.cacheText
                MouseArea { id: cacheHover; anchors.fill: parent; acceptedButtons: Qt.NoButton; hoverEnabled: true }
            }
            Item { Layout.fillWidth: true }
            StudioButton { objectName:"deckDemo-"+card.deckId; visible:card.replay; enabled:!!card.deck.valid; text:"演示此盘"; padding:6; implicitHeight:card.dense ? 25 : 28; font.pixelSize:11; onClicked:card.loadRequested() }
            StudioButton {
                objectName:"deckPrepare-"+card.deckId
                visible:!card.replay && !!card.deck.valid && (card.versionConflict || (!!card.deck.path && (card.cacheState==="missing" || (card.cacheState==="ready" && !!card.deck.needsReview))))
                text:card.versionConflict ? "核对版本" : card.deck.needsReview ? "复核歌词" : "准备歌词"
                padding:6; implicitHeight:card.dense ? 25 : 28; font.pixelSize:11
                onClicked:card.versionConflict ? card.versionRequested() : card.preparationRequested()
            }
        }
    }
}
