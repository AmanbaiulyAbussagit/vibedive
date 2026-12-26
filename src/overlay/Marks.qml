// Numbers on the buttons: “show numbers” → “click twelve”.
import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: marks
    property var items: []
    screen: Quickshell.screens[0]
    anchors { top: true; left: true; right: true; bottom: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    focusable: false
    mask: Region {}
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "vibedive"

    Repeater {
        model: marks.items
        Rectangle {
            id: m
            required property var modelData
            x: Math.max(0, modelData.x - 4)
            y: Math.max(0, modelData.y - 6)
            width: Math.max(16, n.implicitWidth + 8)
            height: 16
            radius: 4
            color: "#f5f5f7"
            border.width: 1
            border.color: "#661c1c1e"
            antialiasing: true
            Text {
                id: n
                x: Math.round((m.width - width) / 2); y: Math.round((m.height - height) / 2)
                text: m.modelData.n
                color: "#1c1c1e"
                font { family: "Inter"; pixelSize: 11; weight: Font.DemiBold; features: { "tnum": 1 } }
                renderType: Text.NativeRendering
            }
        }
    }
}
