import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    objectName: "studioCloseDialog"
    required property var owner
    required property var editor
    readonly property bool busy: !!editor.studioState.busy
    readonly property bool unsaved: !!editor.studioState.dirty || editor.hasLyricDraft
    readonly property bool needsConfirmation: busy || unsaved
    property bool allowClose: false
    property string problem: ""
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 504
    padding: 20
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { radius: Theme.radiusCard; color: Theme.elevated; border.color: Theme.strokeStrong }

    Shortcut {
        sequence: "Ctrl+Q"
        context: Qt.ApplicationShortcut
        enabled: dialog.needsConfirmation && !dialog.visible && !!dialog.owner
        onActivated: dialog.owner.close()
    }

    // The studio stays mounted while the DJ switches to the library or live view.
    Connections {
        target: dialog.owner
        function onClosing(event) {
            if (dialog.allowClose || !dialog.needsConfirmation) return;
            event.accepted = false;
            if (!dialog.visible) {
                dialog.problem = "";
                dialog.open();
            }
        }
    }
    function finish(action) {
        if (busy) return;
        if (action !== "discard" && unsaved) {
            if (!editor.commitPendingLyrics()) {
                problem = editor.studioState.error || "请检查当前歌词，再尝试保存。";
                return;
            }
            var ok = action === "draft" ? editor.studioModel.keepDraft() : editor.studioModel.saveProject();
            if (!ok) {
                problem = editor.studioState.error || "已取消保存，工程仍在编辑中。";
                return;
            }
        }
        dialog.close();
        allowClose = true;
        owner.close();
        allowClose = false;
    }
    contentItem: ColumnLayout {
        spacing: 12
        Text {
            Layout.fillWidth: true
            text: dialog.busy ? "制作任务仍在进行" : dialog.unsaved ? "退出前保存字幕工程？" : "制作任务已结束"
            color: Theme.text
            font.pixelSize: 18
            font.weight: Font.Medium
        }
        Text {
            Layout.fillWidth: true
            visible: !!dialog.editor.studioState.audioTitle
            text: dialog.editor.studioState.audioTitle || ""
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            font.pixelSize: 13
            color: Theme.secondary
        }
        Text {
            Layout.fillWidth: true
            text: dialog.busy ? "等待任务结束，或先取消任务。取消后仍可继续编辑。"
                             : dialog.unsaved ? "保留草稿后，可从“工程 → 恢复本机草稿”继续编辑。请保留原始素材。"
                                              : "可以返回查看结果，或退出包房战神。"
            color: Theme.secondary
            wrapMode: Text.Wrap
            lineHeight: 1.35
            font.pixelSize: 13
        }
        Text {
            objectName: "studioCloseError"
            Layout.fillWidth: true
            visible: !!text
            text: dialog.problem
            textFormat: Text.PlainText
            color: Theme.red
            wrapMode: Text.Wrap
            maximumLineCount: 4
            elide: Text.ElideRight
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 6
            StudioButton {
                objectName: "studioCloseDiscard"
                visible: !dialog.busy && dialog.unsaved
                text: "放弃修改"
                onClicked: dialog.finish("discard")
            }
            StudioButton {
                objectName: "studioCloseStop"
                visible: dialog.busy
                text: "取消任务"
                onClicked: { dialog.close(); dialog.editor.studioModel.cancelJob(); }
            }
            Item { Layout.fillWidth: true }
            StudioButton {
                objectName: "studioCloseCancel"
                text: dialog.busy ? "继续等待" : "继续编辑"
                tone: dialog.busy ? "primary" : "neutral"
                onClicked: dialog.close()
            }
            StudioButton {
                objectName: "studioCloseDraft"
                visible: !dialog.busy && dialog.unsaved
                text: "存为草稿并退出"
                tone: dialog.editor.hasAudio ? "neutral" : "primary"
                onClicked: dialog.finish("draft")
            }
            StudioButton {
                objectName: "studioCloseSave"
                visible: !dialog.busy && (dialog.editor.hasAudio || !dialog.unsaved)
                text: dialog.unsaved ? "保存并退出" : "退出"
                tone: "primary"
                onClicked: dialog.finish("save")
            }
        }
    }
}
