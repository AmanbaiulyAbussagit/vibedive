"""The key from install/hyprland.lua in a hidden Hyprland: insert the block with another command and clean up afterwards."""
import os
import subprocess
import time

from vibedive.keys import US, Keys
from vibedive.vendor.hypruse_wire import VK_DESTROY

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = f"{os.environ['XDG_RUNTIME_DIR']}/vibedive-nest/hyprland.lua"
ALT, SPACE, CTRL, A, B = 56, 57, 29, 30, 48
MODS = {ALT: 8, CTRL: 4}


class Hotkey:
    def __init__(self, command: str, extra: str = ""):
        self.old = open(CONF).read()
        block = open(f"{ROOT}/install/hyprland.lua").read().replace("~/.local/bin/vibedive ", command + " ")
        self._write(self.old + "\n" + block + extra)
        self.k = Keys()
        self.kb = self.k._new_keyboard()
        self.k._upload_keymap(self.kb, US)
        self.k._roundtrip()
        self.mods = 0

    @staticmethod
    def _write(text: str) -> None:
        with open(CONF, "w") as f:
            f.write(text)
        subprocess.run(["hyprctl", "reload"], capture_output=True)
        time.sleep(0.4)
        if err := subprocess.run(["hyprctl", "configerrors"], capture_output=True, text=True).stdout.strip():
            raise SystemExit("config error: " + err)

    def key(self, code: int, down: bool) -> None:
        self.k._key(self.kb, code, int(down))
        if m := MODS.get(code):
            self.mods = self.mods | m if down else self.mods & ~m
            self.k._mods(self.kb, self.mods)
        self.k._roundtrip()
        time.sleep(0.015)

    def tap(self, *codes: int) -> None:
        for c in codes:
            self.key(c, True)
        for c in reversed(codes):
            self.key(c, False)

    def close(self) -> None:
        self.k._send(self.kb, VK_DESTROY)
        self.k._roundtrip()
        self._write(self.old)
