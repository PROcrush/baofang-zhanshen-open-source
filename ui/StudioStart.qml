import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: start
    required property var editor
    readonly property bool songReady: editor.hasAudio
    readonly property bool compact: height < 235 || width < 435
    objectName: "studioStart"
    radius: 8
    gradient: Gradient {
        GradientStop { position: 0; color: "#201c2d" }
        GradientStop { position: 1; color: "#101117" }
    }
    border.color: files.containsDrag ? Theme.accent : "#363044"
    border.width: files.containsDrag ? 2 : 1
    Column {
        anchors.centerIn: parent
        width: parent.width - 20
        spacing: start.compact ? 8 : 13

        // A static brand mark. Actual waveform analysis lives on the audio track.
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 4
            height: start.compact ? 30 : 54
            visible: start.height >= 165
            Repeater {
                model: [0.12,0.18,0.10,0.23,0.42,0.28,0.18,0.56,0.92,0.67,0.35,0.53,1,0.77,0.38,0.24,0.52,0.28,0.11,0.19,0.09]
                delegate: Rectangle {
                    required property real modelData
                    required property int index
                    anchors.verticalCenter: parent.verticalCenter
                    width: start.compact ? 3 : 4
                    radius: 2
                    height: Math.round(parent.height * modelData)
                    color: Qt.rgba(.55 + index * .016, .53, 1, .25 + modelData * .75)
                }
            }
        }
        Text {
            objectName: "studioDropTitle"
            anchors.horizontalCenter: parent.horizontalCenter
            text: files.containsDrag ? "松开导入文件" : start.songReady ? "添加这首歌的歌词" : "拖入歌曲，开始制作"
            font.pixelSize: start.compact ? 17 : 22
            font.weight: Font.Medium
            color: Theme.text
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: start.songReady ? "将对应的 SRT、LRC 或 JSON 文件拖到这里" : "可以同时拖入一首歌和一份歌词，或直接拖入工程"
            font.pixelSize: start.compact ? 11 : 13
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        Row {
            topPadding: start.compact ? 3 : 8
            spacing: 9
            anchors.horizontalCenter: parent.horizontalCenter
            StudioButton {
                objectName: "studioStartChoose"
                tone: "primary"
                text: start.songReady ? "导入歌词" : "选择歌曲"
                iconName: start.songReady ? "lyrics" : "import"
                enabled: start.editor.editable
                onClicked: start.songReady ? start.editor.studioModel.chooseSubtitles() : start.editor.studioModel.chooseAudio()
            }
            StudioButton {
                objectName: "studioStartProject"
                text: "打开工程"
                iconName: "project"
                enabled: start.editor.editable
                visible: !start.songReady
                onClicked: start.editor.studioModel.openProject()
            }
        }
    }
    DropArea {
        id: files
        objectName: "studioFileDrop"
        enabled: start.editor.editable && start.visible
        anchors.fill: parent
        onEntered: function(drag) { drag.accepted = drag.hasUrls && !!(drag.supportedActions & Qt.CopyAction) }
        onDropped: function(drop) {
            if (!drop.hasUrls || !(drop.supportedActions & Qt.CopyAction)) return
            var urls = []
            for (var i = 0; i < drop.urls.length; ++i) urls.push(drop.urls[i].toString())
            drop.accept(Qt.CopyAction)
            start.editor.studioModel.importDroppedFiles(urls)
        }
    }
}
