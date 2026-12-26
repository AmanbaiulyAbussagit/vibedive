// Two desktop menus: “Desktop” and “File”.
import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: win
    property var desktop: ["New Folder", "Change Wallpaper", "Use Stacks", "Sort By", "View Options"]
    property var file: ["Open", "Rename", "Import from Phone", "Compress", "Share", "Move to Trash"]

    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Bottom

    component Menu: Rectangle {
        property alias title: head.text
        property alias items: list.model
        width: 320
        height: column.implicitHeight + 24
        radius: 18
        color: "#ee1c1c1e"
        border { width: 1; color: "#22ffffff" }

        Column {
            id: column
            x: 12; y: 12
            width: parent.width - 24

            Text { id: head; leftPadding: 14; height: 40; verticalAlignment: Text.AlignVCenter; color: "#8e8e93"; font { family: "Inter"; pixelSize: 15; weight: Font.DemiBold } }
            Repeater {
                id: list
                Text {
                    required property string modelData
                    text: modelData
                    leftPadding: 14
                    height: 44
                    verticalAlignment: Text.AlignVCenter
                    color: "#f5f5f7"
                    font { family: "Inter"; pixelSize: 18; weight: Font.Medium }
                }
            }
        }
    }

    Menu { x: 295; y: 176; title: "Desktop"; items: win.desktop }
    Menu { x: 665; y: 176; title: "File"; items: win.file }
}
