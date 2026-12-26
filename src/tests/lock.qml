// A lock for the hidden desktop, for tests/life.py: it holds for 9 seconds and lifts itself.
import QtQuick
import Quickshell
import Quickshell.Wayland

ShellRoot {
    WlSessionLock {
        id: lock
        locked: true
        WlSessionLockSurface { color: "black" }
    }
    Timer { running: true; interval: 9000; onTriggered: { lock.locked = false; bye.start(); } }
    Timer { id: bye; interval: 300; onTriggered: Qt.quit() }
}
