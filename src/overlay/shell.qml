// The VibeDive pill: a small capsule at the top in the middle, with a card for an answer or a question under it.
// A separate instance of Quickshell that lives only together with the assistant. The data are lines of JSON
// from the socket $VIBEDIVE_SOCK; presses of buttons go back.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    readonly property bool en: Quickshell.env("VIBEDIVE_LANG") === "en"  // the language is chosen in the settings of the assistant
    property bool shown: false
    property string phase: "idle"         // idle | hear | think | act | speak | sleep
    property string mode: ""              // "Claude", "Evolution", "project · session" or empty: who the conversation is with
    property string line: ""              // the text in the pill
    property bool dim: false              // secondary (already heard, thinking)
    property string signal: ""            // "" | warn | error
    property real level: 0
    property string card: ""
    property int read: 0                  // how many characters of the card have been said
    property string question: ""
    property string detail: ""
    property string hint: ""              // what to say in reply if the question is not about “yes” and “no”
    property var options: []
    property var marks: []                // the numbers of the elements
    property bool hold: false             // a conversation is going on: do not let the screen go off
    property bool draw: false             // drawing: the person is drawing over the screen
    property bool bare: false             // a screenshot is being taken: the marks are visible, the toolbar is not
    property bool through: false          // the assistant itself is clicking under the pill: let the mouse through it

    function send(o) { sock.write(JSON.stringify(o) + "\n"); sock.flush(); }

    function handle(m) {
        switch (m.t) {
        case "state":
            if (m.shown !== undefined) shown = m.shown;
            if (m.phase !== undefined) phase = m.phase;
            if (m.mode !== undefined) mode = m.mode;
            if (m.hold !== undefined) hold = m.hold;
            if (m.draw !== undefined) draw = m.draw;
            if (m.bare !== undefined) bare = m.bare;
            if (m.line !== undefined) { line = m.line; dim = !!m.dim; signal = m.signal || ""; }
            break;
        case "level": level = m.v; break;
        case "card": card = m.text; break;
        case "read": read = m.n; break;
        case "ask": question = m.question || ""; detail = m.detail || ""; options = m.options || []; hint = m.hint || ""; break;
        case "ring": ring.pop(m.x, m.y); break;
        case "marks": marks = m.items || []; break;
        case "through": through = true; solid.restart(); break;
        }
    }

    Socket {
        id: sock
        path: Quickshell.env("VIBEDIVE_SOCK")
        connected: true
        parser: SplitParser { onRead: data => root.handle(JSON.parse(data)) }
        onConnectedChanged: if (!connected) Qt.quit()
    }

    Timer { id: solid; interval: 700; onTriggered: root.through = false }
    IdleInhibitor { window: win; enabled: root.shown && root.hold }

    PanelWindow {
        id: win
        screen: Quickshell.screens[0]
        anchors { top: true }
        margins.top: 36                   // under the top bar (28) with a gap of 8
        implicitWidth: 600
        implicitHeight: 460               // the size is constant: only the contents change
        exclusionMode: ExclusionMode.Ignore
        color: "transparent"
        focusable: false
        visible: root.shown || pill.opacity > 0.001 || box.opacity > 0.001
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.namespace: "vibedive"
        mask: Region {
            x: pill.x; y: pill.y; width: root.shown && !root.through ? pill.width : 0; height: pill.height
            Region { x: box.x; y: box.y; width: box.open && !root.through ? box.width : 0; height: box.open ? box.height : 0 }
        }

        // ───────── the pill ─────────
        Rectangle {
            id: pill
            // has to be measured separately: for an elided text of zero width implicitWidth is not computed
            // the name of a session can be long: while there are words in the pill, it makes room for them
            readonly property real tagW: root.mode ? Math.min(Math.ceil(tagSize.advanceWidth) + 1, root.line ? 230 : 480) + 10 : 0
            readonly property real textW: root.line ? Math.min(Math.ceil(lineSize.advanceWidth) + 1, 470, win.width - 48 - bars.width - tagW) + 10 : 0
            property real w: 18 + bars.width + textW + tagW + 18
            width: w
            height: 36
            x: (win.width - width) / 2
            y: 0
            radius: 18
            color: "#1c1c1e"
            border.width: 1
            border.color: "#26ffffff"
            antialiasing: true
            opacity: root.shown ? 1 : 0
            scale: 0.96 + 0.04 * opacity
            transformOrigin: Item.Top
            Behavior on w { NumberAnimation { duration: 145; easing.type: Easing.OutCubic } }
            Behavior on opacity { NumberAnimation { duration: root.shown ? 155 : 110; easing.type: root.shown ? Easing.OutCubic : Easing.InQuad } }

            TextMetrics { id: lineSize; font: label.font; text: root.line }
            TextMetrics { id: tagSize; font: tag.font; text: root.mode }
            Bars {
                id: bars
                x: 18
                y: (pill.height - height) / 2
                phase: root.phase
                level: root.level
                ink: root.signal === "error" ? "#ff453a" : root.signal === "warn" ? "#ffd60a" : "#f5f5f7"
                active: win.visible
            }
            Text {
                id: tag
                visible: root.mode !== ""
                x: bars.x + bars.width + 10
                y: Math.round((pill.height - height) / 2)
                width: Math.max(0, pill.tagW - 10)
                Behavior on width { NumberAnimation { duration: 145; easing.type: Easing.OutCubic } }
                text: root.mode
                color: "#99ffffff"
                elide: Text.ElideRight
                maximumLineCount: 1
                font { family: "Inter"; pixelSize: 13; weight: Font.Medium }
                renderType: Text.NativeRendering
            }
            Text {
                id: label
                x: bars.x + bars.width + (root.mode ? tag.width + 10 : 0) + 10
                y: Math.round((pill.height - height) / 2)
                width: Math.max(0, pill.width - x - 18)
                text: root.line
                color: root.dim ? "#99ffffff" : "#f5f5f7"
                elide: root.phase === "hear" ? Text.ElideLeft : Text.ElideRight
                maximumLineCount: 1
                font { family: "Inter"; pixelSize: 13; weight: Font.Medium }
                renderType: Text.NativeRendering
            }
            MouseArea { anchors.fill: parent; onClicked: root.send({ t: "pill" }) }
        }

        // ───────── the card: Claude's answer or a question ─────────
        Rectangle {
            id: box
            readonly property bool asking: root.question !== ""
            readonly property bool open: root.shown && (asking || root.card !== "")
            property string shownCard: ""
            property string shownQuestion: ""
            onOpenChanged: if (open) { shownCard = root.card; shownQuestion = root.question; }
            Connections {
                target: root
                function onCardChanged() { if (box.open) box.shownCard = root.card; }
                function onQuestionChanged() { if (box.open) box.shownQuestion = root.question; }
            }
            width: 440
            height: Math.min(content.implicitHeight + 28, 400)
            x: (win.width - width) / 2
            y: 44
            radius: 14
            color: "#1c1c1e"
            border.width: 1
            border.color: "#26ffffff"
            antialiasing: true
            enabled: open
            opacity: open ? 1 : 0
            scale: 0.965 + 0.035 * opacity
            transformOrigin: Item.Top
            Behavior on opacity { NumberAnimation { duration: box.open ? 155 : 110; easing.type: box.open ? Easing.OutCubic : Easing.InQuad } }

            Flickable {
                id: flick
                x: 16; y: 14
                width: box.width - 32
                height: box.height - 28
                contentHeight: content.implicitHeight
                // the text scrolls along with the voice: we keep the place being read in the middle of the card
                contentY: Math.max(0, Math.min(contentHeight - height, spoken.implicitHeight - height * 0.6))
                Behavior on contentY { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
                interactive: contentHeight > height
                clip: interactive

                Text {
                    id: spoken
                    visible: false
                    width: flick.width
                    text: root.read > 0 && !box.asking ? box.shownCard.substring(0, root.read) : ""
                    wrapMode: Text.Wrap
                    lineHeight: 1.25
                    font { family: "Inter"; pixelSize: 14 }
                    textFormat: Text.PlainText
                }

                Column {
                    id: content
                    width: flick.width
                    spacing: 10

                    Text {
                        visible: text !== ""
                        width: parent.width
                        text: box.shownQuestion || box.shownCard
                        color: "#f5f5f7"
                        wrapMode: Text.Wrap
                        lineHeight: 1.25
                        font { family: "Inter"; pixelSize: 14; weight: box.shownQuestion ? Font.DemiBold : Font.Normal }
                        renderType: Text.NativeRendering
                        textFormat: Text.PlainText
                    }
                    Text {
                        visible: text !== "" && box.shownQuestion !== ""
                        width: parent.width
                        text: root.detail
                        color: "#99ffffff"
                        wrapMode: Text.WrapAnywhere
                        maximumLineCount: 5
                        elide: Text.ElideRight
                        font { family: "JetBrainsMono Nerd Font"; pixelSize: 11 }
                        renderType: Text.NativeRendering
                        textFormat: Text.PlainText
                    }
                    Repeater {
                        model: box.shownQuestion ? root.options : []
                        Rectangle {
                            id: opt
                            required property int index
                            required property string modelData
                            width: content.width
                            height: 32
                            radius: 7
                            color: tap.pressed ? "#48484a" : "#2c2c2e"
                            Text {
                                x: 12; y: Math.round((opt.height - height) / 2)
                                width: opt.width - 24
                                text: (opt.index + 1) + "   " + opt.modelData
                                color: "#f5f5f7"
                                elide: Text.ElideRight
                                font { family: "Inter"; pixelSize: 13; features: { "tnum": 1 } }
                                renderType: Text.NativeRendering
                            }
                            MouseArea { id: tap; anchors.fill: parent; onClicked: root.send({ t: "answer", text: opt.modelData }) }
                        }
                    }
                    Item {
                        visible: box.shownQuestion !== "" && root.options.length === 0
                        width: parent.width
                        height: 30
                        Text {
                            y: Math.round((parent.height - height) / 2)
                            text: root.hint || (root.en ? "Say “yes” or “no”" : "Скажи «да» или «нет»")
                            color: "#99ffffff"
                            font { family: "Inter"; pixelSize: 12 }
                            renderType: Text.NativeRendering
                        }
                        Choice { visible: !root.hint; x: parent.width - 2 * width - 8; text: root.en ? "No" : "Нет"; onChosen: root.send({ t: "answer", text: root.en ? "no" : "нет" }) }
                        Choice { visible: !root.hint; x: parent.width - width; text: root.en ? "Yes" : "Да"; strong: true; onChosen: root.send({ t: "answer", text: root.en ? "yes" : "да" }) }
                    }
                }
            }
        }
    }

    Ring { id: ring }

    LazyLoader {
        active: root.marks.length > 0
        Marks { items: root.marks }
    }
    LazyLoader {
        active: root.draw
        Draw { bare: root.bare; onDrawn: m => root.send({ t: "drawn", marks: m.marks, stroke: m.stroke }) }
    }
}
