"""A virtual keyboard for real apps.

How it differs from vendor/hypruse_wire.py:
- characters are put only on the codes of ordinary letter keys. There the first character got code 1 (Escape),
  and Brave lost it;
- shortcuts use the real places of the US keys and declare the modifiers: otherwise Ctrl+A
  typed the letter “a”;
- after typing, the app gets back the person's layout, Caps Lock and Num Lock.
"""

from __future__ import annotations

import json
import struct
import time

from .lang import tr
from .vendor.hypruse_wire import (KEYCODE_BASE, MOD_KEYS, PRESSED, RELEASED, VK_DESTROY, VK_KEY, VK_MODIFIERS, VirtualKeyboard,
                                  WireError, _now_ms, mod_mask)

SAFE = [*range(16, 28), *range(30, 42), *range(44, 54), *range(2, 14), 43]      # 47 printable keys
CODE = {"Escape": 1, "BackSpace": 14, "Tab": 15, "Return": 28, "space": 57, "minus": 12, "plus": 13, "equal": 13, "Home": 102,
        "Up": 103, "Prior": 104, "Left": 105, "Right": 106, "End": 107, "Down": 108, "Next": 109, "Insert": 110, "Delete": 111,
        "Print": 99, **{f"F{i}": 58 + i for i in range(1, 11)}, "F11": 87, "F12": 88,
        **{c: i for i, c in enumerate("1234567890", 2)}, "-": 12, "=": 13, "+": 13,
        **{c: i for i, c in enumerate("qwertyuiop[]", 16)}, **{c: i for i, c in enumerate("asdfghjkl;'`", 30)}, "\\": 43,
        **{c: i for i, c in enumerate("zxcvbnm,./", 44)}, " ": 57}
SHIFTED = {"plus", "+"}
US = (b'xkb_keymap {\n xkb_keycodes { include "evdev+aliases(qwerty)" };\n xkb_types { include "complete" };\n'
      b' xkb_compat { include "complete" };\n xkb_symbols { include "pc+us+inet(evdev)" };\n};\n')


def _keymap(index: dict[str, int]) -> bytes:
    """Every character has its own key, without Shift; space and Tab are in their places."""
    codes, syms = [], []
    for ch, code in index.items():
        codes.append(f"  <K{code}> = {code + KEYCODE_BASE};")
        syms.append(f"  key <K{code}> {{ [ {'space' if ch == ' ' else 'Tab' if ch == chr(9) else f'U{ord(ch):04X}'} ] }};")
    return ("xkb_keymap {\n xkb_keycodes {\n  minimum = 8;\n  maximum = 255;\n" + "\n".join(codes)
            + '\n };\n xkb_types { include "complete" };\n xkb_compat { include "complete" };\n xkb_symbols "(unnamed)" {\n'
            + "\n".join(syms) + "\n };\n};\n").encode()


class Keys(VirtualKeyboard):
    """hypr: the IPC function of Hyprland, needed to find out the person's layout and to bring it back."""

    hypr = None

    def _key(self, kb: int, code: int, state: int) -> None:
        self._send(kb, VK_KEY, struct.pack("<III", _now_ms(), code, state))

    def _mods(self, kb: int, mask: int) -> None:
        self._send(kb, VK_MODIFIERS, struct.pack("<IIII", mask, 0, 0, 0))

    @staticmethod
    def _parts(text: str):
        """The text in parts and the layout for each: it has no more different characters than there are printable keys."""
        text = text.replace("\r", "").replace("\u00a0", " ")
        i = 0
        while i < len(text):
            index: dict[str, int] = {}
            j, free = i, iter(SAFE)
            while j < len(text):
                ch = text[j]
                if ch not in index:
                    code = 57 if ch == " " else 15 if ch == "\t" else next(free, None)
                    if code is None:
                        break
                    index[ch] = code
                j += 1
            yield index, text[i:j]
            i = j

    def type_text(self, text: str, pause: float = 0.0) -> None:
        for index, part in self._parts(text):
            kb = self._new_keyboard()
            self._upload_keymap(kb, _keymap(index))
            self._mods(kb, 0)
            for n, ch in enumerate(part):
                self._key(kb, index[ch], PRESSED)
                self._key(kb, index[ch], RELEASED)
                if n % 8 == 7:
                    self._roundtrip()
                if pause:
                    time.sleep(pause)
            self._roundtrip()
            self._send(kb, VK_DESTROY)
            self._roundtrip()
        self._give_back()

    # ── into a window that has no focus ───────────────────────────────────────────────
    def _press_in(self, address: str, keymap: bytes, codes: list[int], mods: str = "") -> None:
        """Our layout becomes the current one, and Hyprland itself passes the keys to the window: the focus and the clipboard do not change.
        One request for the whole part, so that the person's own key presses do not land in the middle."""
        kb = self._new_keyboard()
        self._upload_keymap(kb, keymap)
        self._mods(kb, 0)
        self._roundtrip()
        r = self.hypr(f'eval for _, c in ipairs({{ {", ".join(str(c + KEYCODE_BASE) for c in codes)} }}) do '
                      f'hl.dispatch(hl.dsp.send_shortcut({{ mods = "{mods}", key = "code:" .. c, window = "address:{address}" }})) end')
        self._send(kb, VK_DESTROY)
        self._roundtrip()
        if r != "ok":
            raise WireError(r[:200])

    def type_in(self, address: str, text: str) -> None:
        for index, part in self._parts(text):
            self._press_in(address, _keymap(index), [index[ch] for ch in part])
        self._give_back()

    def tap_in(self, address: str, key: str, mods: str = "") -> None:
        self._press_in(address, US, [CODE[key]], mods)
        self._give_back()

    def key_combo(self, mods: list[str], key: str | None, times: int = 1) -> None:
        mods = list(mods)
        if key in SHIFTED and "shift" not in mods:
            mods.append("shift")
        if key and len(key) == 1 and key.isupper():
            key = key.lower()
        code = CODE.get(key) if key else None
        if key and code is None:
            raise WireError(tr("неизвестная клавиша", "unknown key") + f" {key}")
        kb = self._new_keyboard()
        self._upload_keymap(kb, US)
        for m in mods:
            self._key(kb, MOD_KEYS[m], PRESSED)
        self._mods(kb, mod_mask(mods))
        for _ in range(times if code else 0):
            self._key(kb, code, PRESSED)
            self._key(kb, code, RELEASED)
            self._roundtrip()
        for m in reversed(mods):
            self._key(kb, MOD_KEYS[m], RELEASED)
        self._mods(kb, 0)
        self._roundtrip()
        self._send(kb, VK_DESTROY)
        self._roundtrip()
        self._give_back()

    def _give_back(self) -> None:
        """The app must believe again that the person has their own layout and their own Num Lock."""
        if self.hypr is None:
            return
        try:
            kbs = [k for k in json.loads(self.hypr("j/devices"))["keyboards"] if "virtual" not in k["name"]]
            main = next((k for k in kbs if k.get("main")), kbs[0] if kbs else None)
            if main:
                locked = (2 if main.get("capsLock") else 0) | (16 if main.get("numLock") else 0)
                self.restore_locks(locked, int(main.get("active_layout_index", 0)))
        except (WireError, OSError, KeyError, ValueError):
            pass
