import QtQuick
import QtQuick.Controls

DarkCheckBox {
    id: option
    required property bool hideEnglish
    text: "隐藏英文字幕"
    checked: hideEnglish
    Accessible.description: "隐藏现场英文整行，保留中文和中英混合句。原歌词不变。"
    ToolTip.visible: hovered
    ToolTip.text: Accessible.description
    nextCheckState: function() { return option.checkState }
    onClicked: controller.setHideEnglish(!option.hideEnglish)
    Accessible.onToggleAction: controller.setHideEnglish(!option.hideEnglish)
}
