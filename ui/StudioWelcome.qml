import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: welcome
    property var studioModel
    property var stateData
    signal subtitlesRequested()
    signal apiRequested()
    readonly property bool editable: !!studioModel && !stateData.busy
    readonly property bool hasAudio: !!stateData.audioPath
    readonly property var recent: stateData.recentProjects || []
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 9
        Text {
            text: welcome.hasAudio ? "添加歌词" : "继续制作"
            color: Theme.text
            font.pixelSize: 15
            font.weight: Font.Medium
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.stroke }
        ColumnLayout {
            visible: welcome.hasAudio
            Layout.fillWidth: true
            spacing: 10
            Text { Layout.topMargin: 6; text: "已有歌词文件"; font.pixelSize: 13; color: Theme.secondary }
            Text {
                Layout.fillWidth: true
                text: "选用与这首歌版本一致的字幕，保留原有时码。"
                font.pixelSize: 12; color: Theme.muted; wrapMode: Text.Wrap
            }
            StudioButton {
                objectName: "studioWelcomeSubtitles"; text: "导入字幕"; iconName: "import"
                selected: true; enabled: welcome.editable; onClicked: welcome.subtitlesRequested()
            }
            Text { Layout.topMargin: 8; text: "没有歌词文件"; font.pixelSize: 13; color: Theme.secondary }
            Text {
                Layout.fillWidth: true
                text: "云端识别需要上传音频。确认费用并提交后才开始识别。"
                font.pixelSize: 12; color: Theme.muted; wrapMode: Text.Wrap
            }
            StudioButton {
                objectName: "studioCloudRecognition"; iconName: "audio"; text: "查看云端识别"
                selected: true; enabled: welcome.editable; onClicked: welcome.apiRequested()
            }
        }
        StudioButton {
            visible: !welcome.hasAudio && !!welcome.stateData.hasDrafts
            objectName: "studioResumeDraft"; text: "恢复本机草稿"; iconName: "undo"; selected: true
            enabled: welcome.editable; onClicked: welcome.studioModel.openDraft()
        }
        Text {
            visible: !welcome.hasAudio && !welcome.recent.length
            Layout.fillWidth: true; Layout.topMargin: 5; font.pixelSize: 12
            text: "保存过的工程会显示在这里。"; color: Theme.muted; wrapMode: Text.Wrap
        }
        ListView {
            id: projects
            visible: !welcome.hasAudio && welcome.recent.length > 0
            Layout.fillWidth: true; Layout.fillHeight: true
            model: welcome.recent; clip: true; spacing: 4
            ScrollBar.vertical: ScrollBar {}
            delegate: StudioButton {
                required property var modelData
                required property int index
                objectName: "studioResume-" + index
                text: (modelData.available ? "" : "未找到 · ") + modelData.title
                width: projects.width - 6; textAlignment: Text.AlignLeft
                hint: modelData.path; iconName: "project"; padding: 5
                enabled: welcome.editable && modelData.available
                onClicked: welcome.studioModel.openProject(modelData.path)
            }
        }
        Item { visible: !projects.visible; Layout.fillHeight: true }
        ColumnLayout {
            visible: !welcome.hasAudio
            Layout.fillWidth: true
            spacing: 8
            Text { text: "第一次使用"; color: Theme.secondary; font.pixelSize: 13; font.weight: Font.Medium }
            Text {
                Layout.fillWidth: true
                text: "用 12 秒静音示例试试逐句改词、传统 KTV 扫色和视频导出。"
                font.pixelSize: 12; wrapMode: Text.Wrap; lineHeight: 1.25; color: Theme.muted
            }
            StudioButton {
                objectName: "studioStartExample"; iconName: "play"; selected: true
                text: "打开示例工程"; enabled: welcome.editable
                onClicked: welcome.studioModel.openExampleProject()
            }
        }
    }
}
