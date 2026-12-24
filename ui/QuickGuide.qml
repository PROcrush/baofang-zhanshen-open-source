import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: guide
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 612
    padding: 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    objectName: "quickGuide"
    signal navigate(int page)
    signal checkRequested()
    background: Rectangle { color: Theme.surface; border.color: Theme.strokeStrong; radius: 12 }

    contentItem: ColumnLayout {
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            AppIcon { name: "prepare"; ink: Theme.accent; Layout.preferredWidth: 24; Layout.preferredHeight: 24 }
            Text {
                text: "包房战神"; font.pixelSize: 19; font.weight: Font.Medium; color: Theme.text
                Accessible.role: Accessible.Heading; Accessible.name: text
            }
            Text { text: Qt.application.version; font.pixelSize: 12; color: Theme.muted }
            Item { Layout.fillWidth: true }
            StudioButton { objectName: "quickGuideDone"; text: "关闭"; implicitHeight: 30; onClicked: guide.close() }
        }
        Repeater {
            model: [
                { page: 5, title: "制作一首字幕视频", action: "字幕制作",
                  detail: "把歌曲和对应歌词一起拖入播放器。空格试听，点歌词校对。用 ⌘S 保存可编辑工程，再导出视频。下次从“工程”恢复草稿。" },
                { page: 1, title: "准备今晚的歌", action: "歌曲库",
                  detail: "导入演出用的音频版本，核验后加入今晚歌单。批量识别前先选范围，确认曲目与费用后再启动。已有匹配歌词可离线复用。" },
                { page: 0, title: "跟随打碟机", action: "现场联动",
                  detail: "演示回放只用于练习。演出时选择 DJ 来源，确认盘号和歌词版本。选择显示器、打开客屏，再到电视前核对画面。用 Ctrl+H 隐藏或恢复现场歌词。" }
            ]
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 10
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.stroke }
                RowLayout {
                    Layout.fillWidth: true; spacing: 18
                    ColumnLayout {
                        spacing: 4; Layout.fillWidth: true
                        Text { text: modelData.title; color: Theme.text; font.pixelSize: 14; font.weight: Font.Medium }
                        Text {
                            Layout.fillWidth: true; text: modelData.detail
                            font.pixelSize: 13; lineHeight: 1.28; wrapMode: Text.Wrap; color: Theme.secondary
                        }
                    }
                    StudioButton {
                        objectName: "quickGuideGo-" + modelData.page
                        text: modelData.action; selected: true; implicitWidth: 92
                        onClicked: { guide.close(); guide.navigate(modelData.page) }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.stroke }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true; text: "制作工程和现场歌词库分开保存。演出前请检查曲库和客屏。"
                font.pixelSize: 12; wrapMode: Text.Wrap; color: Theme.muted
            }
            StudioButton {
                objectName: "quickGuideCheck"; text: "开场自检"; tone: "primary"; implicitWidth: 92
                onClicked: { guide.close(); guide.checkRequested() }
            }
        }
    }
}
