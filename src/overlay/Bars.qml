// Five bars: dots: listening, a wave: a voice is heard or the assistant is talking, a running light: thinking.
import QtQuick

Item {
    id: bars
    property string phase: "idle"
    property real level: 0
    property color ink: "#f5f5f7"
    property bool active: true
    readonly property var weight: [0.55, 0.85, 1.0, 0.8, 0.5]
    width: 5 * 3 + 4 * 3
    height: 18

    Repeater {
        model: 5
        Rectangle {
            id: bar
            required property int index
            property real swing: 0
            readonly property real loud: bars.phase === "hear" ? Math.min(1, bars.level * 1.15) * bars.weight[index]
                                       : bars.phase === "speak" ? 0.18 + 0.62 * swing * bars.weight[index] : 0
            x: index * 6
            width: 3
            height: 3 + loud * 15
            y: (bars.height - height) / 2
            radius: 1.5
            antialiasing: true
            color: bars.ink
            opacity: bars.phase === "sleep" ? 0.3 : bars.phase === "idle" ? 0.55 : bars.phase === "think" || bars.phase === "act" ? 0.35 + 0.65 * swing : 1
            Behavior on height { NumberAnimation { duration: 90; easing.type: Easing.OutQuad } }

            SequentialAnimation on swing {
                running: bars.active && (bars.phase === "think" || bars.phase === "act" || bars.phase === "speak")
                loops: Animation.Infinite
                PauseAnimation { duration: bar.index * 90 }
                NumberAnimation { to: 1; duration: 220; easing.type: Easing.InOutQuad }
                NumberAnimation { to: 0; duration: 260; easing.type: Easing.InOutQuad }
                PauseAnimation { duration: (4 - bar.index) * 90 }
                onStopped: bar.swing = 0
            }
        }
    }
}
