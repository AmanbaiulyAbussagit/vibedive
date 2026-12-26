// The widget on the right: clock, Do Not Disturb, notifications.
import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: win
    property var notifications: []      // [{ title, text }]
    property bool quiet: false

    anchors { top: true; right: true }
    margins { top: 70; right: 24 }
    implicitWidth: 360
    implicitHeight: 600
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Bottom

    Rectangle {
        width: parent.width
        height: column.implicitHeight + 48
        radius: 22
        color: "#ee1c1c1e"
        border { width: 1; color: "#22ffffff" }
        Behavior on height { NumberAnimation { duration: 450; easing.type: Easing.OutCubic } }

        Column {
            id: column
            x: 24; y: 24
            width: parent.width - 48
            spacing: 18

            Text { text: "10:24"; color: "#f5f5f7"; font { family: "Inter"; pixelSize: 64; weight: Font.DemiBold } }
            Text { text: "Saturday, January 9"; color: "#aeaeb2"; font { family: "Inter"; pixelSize: 17 } }

            Rectangle {
                width: parent.width; height: 56; radius: 14; color: "#2c2c2e"
                Text { x: 18; anchors.verticalCenter: parent.verticalCenter; text: "Do Not Disturb"; color: "#f5f5f7"; font { family: "Inter"; pixelSize: 16; weight: Font.Medium } }
                Rectangle {
                    anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    width: 46; height: 28; radius: 14; color: win.quiet ? "#f5f5f7" : "#48484a"
                    Rectangle { x: win.quiet ? 21 : 3; y: 3; width: 22; height: 22; radius: 11; color: win.quiet ? "#1c1c1e" : "#f5f5f7" }
                    MouseArea { anchors.fill: parent; onClicked: win.quiet = !win.quiet }
                }
            }

            // notifications
            Rectangle {
                id: notes
                width: parent.width; height: 92; radius: 14; color: "#2c2c2e"
                Text { anchors.centerIn: parent; text: win.notifications.length ? win.notifications[0].title : "No notifications"; color: "#8e8e93"; font { family: "Inter"; pixelSize: 16 } }
            }
        }
    }
}
