// Drawing: a transparent layer over the live screen. Circle a place and say what to do with it.
// One colour is one number.
import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: win
    property bool bare: false           // a screenshot: hide the toolbar, leave the marks
    signal drawn(var m)                 // { marks: [{ type, color, box, to }], stroke: is the person drawing now }

    readonly property var palette: [
        { id: "red", color: "#ff453a", ink: "#ffffff" }, { id: "yellow", color: "#ffd60a", ink: "#1c1c1e" },
        { id: "green", color: "#30d158", ink: "#1c1c1e" }, { id: "blue", color: "#0a84ff", ink: "#ffffff" },
        { id: "purple", color: "#bf5af2", ink: "#ffffff" }]
    readonly property bool en: Quickshell.env("VIBEDIVE_LANG") === "en"
    readonly property var tools: [{ id: "pen", name: en ? "Pencil" : "Карандаш" }, { id: "box", name: en ? "Box" : "Рамка" }, { id: "arrow", name: en ? "Arrow" : "Стрелка" }]
    property string tool: "pen"
    property string paint: "red"
    property var marks: []              // { type, color, pts: [[x, y], …] } in logical screen pixels
    property var cur: null              // is being drawn now
    readonly property var groups: marks.concat(cur ? [cur] : []).reduce((g, m) => g.includes(m.color) ? g : g.concat([m.color]), [])

    function look(c) { return palette.find(p => p.id === c); }
    function tell() {                   // the assistant does not need the lines themselves: they will be on the screenshot
        drawn({ stroke: cur !== null, marks: marks.map(m => {
            const X = m.pts.map(p => p[0]), Y = m.pts.map(p => p[1]);
            return { type: m.type, color: m.color, box: [Math.min(...X), Math.min(...Y), Math.max(...X), Math.max(...Y)], to: m.pts[m.pts.length - 1] };
        }) });
    }
    function undo() { marks = marks.slice(0, -1); tell(); }
    function outline(m) {               // the polyline for the pencil, the box and the arrow
        const P = m.pts, a = P[0], b = P[P.length - 1];
        if (m.type === "box") return [a, [b[0], a[1]], b, [a[0], b[1]], a].map(p => Qt.point(p[0], p[1]));
        if (m.type === "arrow") {
            const t = Math.atan2(b[1] - a[1], b[0] - a[0]);
            const h = s => [b[0] - 16 * Math.cos(t + s), b[1] - 16 * Math.sin(t + s)];
            return [a, b, h(0.5), b, h(-0.5)].map(p => Qt.point(p[0], p[1]));
        }
        return P.map(p => Qt.point(p[0], p[1]));
    }

    screen: Quickshell.screens[0]
    anchors { left: true; right: true; top: true; bottom: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "vibedive"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive      // Ctrl+Z and the digits go to the drawing and not to the app under it
    Component.onCompleted: tell()

    Item {
        anchors.fill: parent
        focus: true
        Keys.onPressed: e => {          // Esc is handled by the assistant itself; Z by the code of the key: with another layout e.key is different
            if ((e.modifiers & Qt.ControlModifier) && e.nativeScanCode === 52) win.undo();
            else if (e.key >= Qt.Key_1 && e.key <= Qt.Key_3) win.tool = win.tools[e.key - Qt.Key_1].id;
            else if (e.key >= Qt.Key_5 && e.key <= Qt.Key_9) win.paint = win.palette[e.key - Qt.Key_5].id;
            e.accepted = true;
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.CrossCursor
            function pt(m) { return [Math.round(Math.max(0, Math.min(width, m.x))), Math.round(Math.max(0, Math.min(height, m.y)))]; }
            onPressed: m => { win.cur = { type: win.tool, color: win.paint, pts: [pt(m)] }; win.tell(); }
            onPositionChanged: m => {
                if (!win.cur) return;
                const p = pt(m), P = win.cur.pts;
                win.cur = { type: win.cur.type, color: win.cur.color, pts: win.cur.type === "pen" ? P.concat([p]) : [P[0], p] };
            }
            onReleased: {
                const c = win.cur;
                win.cur = null;
                if (!c) return;
                const X = c.pts.map(p => p[0]), Y = c.pts.map(p => p[1]);
                // an accidental click is not a mark
                if (Math.max(Math.max(...X) - Math.min(...X), Math.max(...Y) - Math.min(...Y)) > 4) win.marks = win.marks.concat([c]);
                win.tell();
            }
            onCanceled: { win.cur = null; win.tell(); }
        }

        Repeater {
            model: win.cur ? win.marks.concat([win.cur]) : win.marks
            Item {
                id: mark
                required property var modelData
                readonly property var look: win.look(modelData.color)
                readonly property var line: win.outline(modelData)
                Shape {
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {         // a contrasting border: can be seen on any background
                        strokeColor: mark.look.ink; strokeWidth: 5.5; fillColor: "transparent"
                        capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                        PathPolyline { path: mark.line }
                    }
                    ShapePath {
                        strokeColor: mark.look.color; strokeWidth: 3; fillColor: "transparent"
                        capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                        PathPolyline { path: mark.line }
                    }
                }
                Rectangle {
                    width: 24; height: 24; radius: 12
                    x: Math.max(0, Math.min(win.width - width, mark.modelData.pts[0][0] - 12))
                    y: Math.max(0, Math.min(win.height - height, mark.modelData.pts[0][1] - 12))
                    color: mark.look.color
                    border { width: 2; color: mark.look.ink }
                    Text { anchors.centerIn: parent; text: win.groups.indexOf(mark.modelData.color) + 1; color: mark.look.ink
                           font { family: "Inter"; pixelSize: 13; weight: Font.Bold } }
                }
            }
        }

        Rectangle {
            visible: !win.bare && !win.cur
            anchors { bottom: parent.bottom; bottomMargin: 12; horizontalCenter: parent.horizontalCenter }
            width: bar.width + 12; height: 42; radius: 12
            color: "#262628"
            border { width: 1; color: "#26ffffff" }
            MouseArea { anchors.fill: parent }
            Row {
                id: bar
                x: 6; y: 6; spacing: 4
                Repeater {
                    model: win.tools
                    Rectangle {
                        id: btn
                        required property var modelData
                        width: name.width + 24; height: 30; radius: 7
                        color: win.tool === modelData.id ? "#48484a" : "transparent"
                        Text { id: name; anchors.centerIn: parent; text: btn.modelData.name; color: "#f5f5f7"; font { family: "Inter"; pixelSize: 13; weight: Font.Medium } }
                        MouseArea { anchors.fill: parent; onClicked: win.tool = btn.modelData.id }
                    }
                }
                Item { width: 8; height: 1 }
                Repeater {
                    model: win.palette
                    Item {
                        id: dot
                        required property var modelData
                        width: 30; height: 30
                        Rectangle { anchors.centerIn: parent; width: 26; height: 26; radius: 13; color: "transparent"
                                    border { width: 2; color: win.paint === dot.modelData.id ? "#f5f5f7" : "transparent" } }
                        Rectangle { anchors.centerIn: parent; width: 16; height: 16; radius: 8; color: dot.modelData.color }
                        MouseArea { anchors.fill: parent; onClicked: win.paint = dot.modelData.id }
                    }
                }
                Item { width: 8; height: 1 }
                Text {
                    height: 30; rightPadding: 10
                    verticalAlignment: Text.AlignVCenter
                    text: win.en ? "Circle something and say what to do  ·  right Ctrl to close" : "Обведи и скажи, что сделать  ·  Ctrl справа — убрать"
                    color: "#99ffffff"
                    font { family: "Inter"; pixelSize: 13 }
                }
            }
        }
    }
}
