// A ring where the assistant clicked. The mouse goes through it.
import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: ring
    property real cx: 0
    property real cy: 0
    function pop(x, y) { cx = x; cy = y; on = true; run.restart(); }
    property bool on: false
    screen: Quickshell.screens[0]
    anchors { top: true; left: true }
    margins { left: Math.round(cx - 32); top: Math.round(cy - 32) }
    implicitWidth: 64
    implicitHeight: 64
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    focusable: false
    mask: Region {}
    visible: on
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "vibedive"

    Rectangle {
        id: c
        x: 8; y: 8; width: 48; height: 48; radius: 24
        color: "transparent"
        border.width: 3
        border.color: "#f5f5f7"
        antialiasing: true
        Rectangle { x: 3; y: 3; width: 42; height: 42; radius: 21; color: "transparent"; border.width: 1; border.color: "#661c1c1e"; antialiasing: true }
    }
    ParallelAnimation {
        id: run
        NumberAnimation { target: c; property: "scale"; from: 0.35; to: 1; duration: 260; easing.type: Easing.OutCubic }
        SequentialAnimation {
            PropertyAction { target: c; property: "opacity"; value: 1 }
            PauseAnimation { duration: 120 }
            NumberAnimation { target: c; property: "opacity"; to: 0; duration: 180; easing.type: Easing.InQuad }
        }
        onFinished: ring.on = false
    }
}
