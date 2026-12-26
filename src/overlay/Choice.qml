import QtQuick

Rectangle {
    id: b
    property alias text: t.text
    property bool strong: false
    signal chosen()
    width: 72
    height: 30
    radius: 7
    antialiasing: true
    color: strong ? (m.pressed ? "#d0d0d2" : "#f5f5f7") : (m.pressed ? "#48484a" : "#3a3a3c")
    Text {
        id: t
        x: Math.round((b.width - width) / 2); y: Math.round((b.height - height) / 2)
        color: b.strong ? "#1c1c1e" : "#f5f5f7"
        font { family: "Inter"; pixelSize: 13; weight: Font.Medium }
        renderType: Text.NativeRendering
    }
    MouseArea { id: m; anchors.fill: parent; onClicked: b.chosen() }
}
