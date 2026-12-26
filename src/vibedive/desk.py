"""The Hyprland desktop: windows, workspaces, mouse, keyboard, screenshots. Without root and portals.

All functions are synchronous and fast (the IPC socket of Hyprland takes a fraction of a millisecond); run them from one
worker thread, so that actions go strictly in order.
"""

from __future__ import annotations

import io
import json
import os
import re
import shlex
import socket
import subprocess
import time

from .keys import Keys
from .lang import tr
from .vendor.hypruse_wire import PRESSED, RELEASED, WireError

HOME = os.path.expanduser("~")


class DeskError(RuntimeError):
    pass


def hypr(command: str, timeout: float = 3) -> str:
    """A command to the IPC of Hyprland without starting the hyprctl process."""
    runtime = os.getenv("XDG_RUNTIME_DIR")
    instance = os.getenv("HYPRLAND_INSTANCE_SIGNATURE")
    if not runtime or not instance:
        raise OSError(tr("Нет активного сеанса Hyprland", "No active Hyprland session"))
    path = os.path.join(runtime, "hypr", instance, ".socket.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(path)
        s.sendall(command.encode())
        out = []
        while b := s.recv(65536):
            out.append(b)
    return b"".join(out).decode(errors="replace").strip()


def hj(what: str):
    try:
        return json.loads(hypr("j/" + what) or "null")
    except json.JSONDecodeError:
        return None


def locked() -> bool:
    r = hj("locked")
    return not isinstance(r, dict) or bool(r.get("locked"))      # the answer is unclear: assume it is locked, typing blindly is not allowed


LAYOUTS = {"en": {"us", "gb", "au", "nz", "ie", "uk", "en"}, "ru": {"ru", "ruplus"}}


def switch_layout(language: str) -> None:
    if language == "next":
        hypr("switchxkblayout all next")
        return
    keyboards = (hj("devices") or {}).get("keyboards", [])
    changes = []
    for kb in keyboards:
        layouts = [x.strip().lower() for x in kb.get("layout", "").split(",")]
        index = next((i for i, x in enumerate(layouts) if x in LAYOUTS.get(language, {language})), None)
        name = kb.get("name", "")
        if index is not None and re.fullmatch(r"[a-zA-Z0-9_.:-]+", name):
            changes.append((name, index))
        elif kb.get("main"):
            raise DeskError(tr("Раскладка не настроена", "Keyboard layout not configured"))
    if not changes:
        raise DeskError(tr("Раскладка не настроена", "Keyboard layout not configured"))
    for name, index in changes:
        result = hypr(f"switchxkblayout {name} {index}")
        if result != "ok":
            raise DeskError(result)


def data_dirs() -> list[str]:
    """XDG precedence, with Flatpak exports as fallbacks for sessions missing their profile script."""
    roots = (os.getenv("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    roots.extend([f"{HOME}/.local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share"])
    return list(dict.fromkeys(os.path.normpath(p) for p in roots if os.path.isabs(p)))


def default_browser() -> str:
    try:
        app = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        app = ""
    return app.removesuffix(".desktop")


def lua(s: str) -> str:
    return '"' + "".join("\\" + c if c in '\\"' else f"\\{ord(c):03d}" if ord(c) < 32 else c for c in s) + '"'


def dispatch(expr: str) -> None:
    r = hypr("dispatch " + expr)
    if r and r != "ok":
        raise DeskError(r[:200])


def launch(argv: list[str]) -> None:
    """Start on behalf of Hyprland: the window will outlive the assistant."""
    if argv[0] == "gtk-launch":
        # Hyprland can have an older environment than the assistant.
        argv = ["env", "XDG_DATA_DIRS=" + ":".join(data_dirs()), *argv]
    dispatch(f"hl.dsp.exec_cmd({lua(shlex.join(argv))})")


def run(*argv: str, timeout: float = 3) -> str:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL).stdout.strip()


class Hands:
    """A virtual mouse and keyboard. held: what we are holding down now."""

    def __init__(self):
        self.dev: Keys | None = None
        self.held: list[str] = []
        self.placed: tuple[int, int] | None = None      # where we put the pointer ourselves
        self.esc_at = 0.0                               # when we pressed Escape ourselves
        self.uncover = lambda x, y: False               # the point is under our pill: let the mouse through it

    def _do(self, name: str, *a, **kw):
        if name != "nudge" and not (name == "button" and a[1] == RELEASED) and locked():
            raise DeskError(tr("экран заблокирован", "the screen is locked"))       # otherwise the text would end up in the password field
        for attempt in (0, 1):
            try:
                if self.dev is None:
                    self.dev = Keys()
                    self.dev.hypr = hypr
                return getattr(self.dev, name)(*a, **kw)
            except (WireError, OSError) as e:
                self.close()
                if attempt:
                    raise DeskError(tr("ввод недоступен", "input isn’t available") + f": {e}") from e

    @staticmethod
    def cursor() -> tuple[int, int]:
        x, y = hypr("cursorpos").replace(" ", "").split(",")
        return int(float(x)), int(float(y))

    def taken_over(self, slack: int = 4) -> bool:
        """Has the person moved the mouse since we did?"""
        if self.placed is None:
            return False
        x, y = self.cursor()
        return abs(x - self.placed[0]) > slack or abs(y - self.placed[1]) > slack

    def _clear(self) -> None:
        """The click must land where the pointer is, but the pill may be on top."""
        if self.uncover(*self.cursor()):
            self._do("nudge")

    def move(self, x: float, y: float) -> None:
        self.uncover(x, y)
        dispatch(f"hl.dsp.cursor.move({{ x = {round(x)}, y = {round(y)} }})")
        self._do("nudge")                               # a real movement: the app sees that the pointer has arrived
        self.placed = self.cursor()

    def click(self, button: str = "left", count: int = 1) -> None:
        self._clear()
        self._do("click", button, count=count)

    def button(self, name: str, down: bool) -> None:
        self._do("button", name, PRESSED if down else RELEASED)
        if down:
            self.held.append(name)
        elif name in self.held:
            self.held.remove(name)

    def scroll(self, dy: float = 0, dx: float = 0) -> None:
        self._clear()
        self._do("scroll", dy=dy, dx=dx)

    def type(self, text: str) -> None:
        for i, line in enumerate(text.split("\n")):
            if i:
                self.key(["shift", "Return"])
            if line:
                self._do("type_text", line)

    def type_in(self, address: str, text: str) -> None:
        """Type in a window without moving the focus to it."""
        self._do("type_in", address, text)

    def tap_in(self, address: str, key: str, mods: str = "") -> None:
        self._do("tap_in", address, key, mods)

    def key(self, keys: list[str], times: int = 1) -> None:
        mods = [k for k in keys if k in ("ctrl", "alt", "shift", "logo")]
        rest = [k for k in keys if k not in mods]
        if "Escape" in rest:
            self.esc_at = time.monotonic()
        self._do("key_combo", mods, rest[0] if rest else None, times=times)

    def release_all(self) -> None:
        for b in list(self.held):
            try:
                self.button(b, False)
            except Exception:
                pass
        self.held.clear()

    def close(self) -> None:
        if self.dev is not None:
            try:
                self.dev.close()
            except Exception:
                pass
            self.dev = None


class Desk:
    def __init__(self, browser: list[str] | None = None):
        self.hands = Hands()
        self.browser = browser or ["xdg-open"]
        self.shell_minimize = "quickshell:minimize" in hypr("globalshortcuts")

    # ── state ────────────────────────────────────────────────────────────
    @staticmethod
    def visible() -> tuple[bool, str]:
        """Can we act now: the screen is on and not locked."""
        if locked():
            return False, tr("экран заблокирован", "the screen is locked")
        mons = hj("monitors") or []
        if not any(m.get("dpmsStatus", True) and not m.get("disabled") for m in mons):
            return False, tr("экран выключен", "the screen is off")
        return True, ""

    @staticmethod
    def windows() -> list[dict]:
        return [w for w in hj("clients") or [] if w.get("mapped", True) and not w.get("hidden")]

    @staticmethod
    def active() -> dict | None:
        w = hj("activewindow")
        return w if w and w.get("address") else None

    @staticmethod
    def monitor() -> dict:
        mons = hj("monitors") or []
        return next((m for m in mons if m.get("focused")), mons[0] if mons else {})

    @staticmethod
    def wsid(w: dict) -> str:
        ws = w.get("workspace") or {}
        return str(ws.get("id") or ws.get("address") or ws.get("name") or "")

    def app_windows(self, classes: list[str]) -> list[dict]:
        cl = {c.lower() for c in classes}
        ws = [w for w in self.windows() if (w.get("class") or "").lower() in cl or (w.get("initialClass") or "").lower() in cl]
        return sorted(ws, key=lambda w: w.get("focusHistoryID", 99))

    # ── windows ─────────────────────────────────────────────────────────────────
    def focus(self, w: dict) -> None:
        ws = (w.get("workspace") or {}).get("name", "")
        if ws.startswith("special:minimized"):            # something minimized: bring it back to the current workspace
            cur = self.monitor().get("activeWorkspace", {})
            dispatch(f"hl.dsp.window.move({{ workspace = {lua(str(cur.get('id') or cur.get('name') or 1))}, follow = false, window = \"address:{w['address']}\" }})")
        dispatch(f"hl.dsp.focus({{ window = \"address:{w['address']}\" }})")

    def close(self, w: dict | None = None) -> None:
        w = w or self.active()
        if w:
            dispatch(f"hl.dsp.window.close({{ window = \"address:{w['address']}\" }})")

    def minimize(self) -> None:
        w = self.active()
        if not w:
            return
        if self.shell_minimize:
            dispatch('hl.dsp.global("quickshell:minimize")')
        else:
            dispatch(f"hl.dsp.window.move({{ workspace = \"special:minimized\", follow = false, window = \"address:{w['address']}\" }})")

    def restore(self) -> None:
        if self.shell_minimize:
            dispatch('hl.dsp.global("quickshell:restore")')
            return
        ws = [w for w in self.windows() if (w.get("workspace") or {}).get("name") == "special:minimized"]
        if ws:
            self.focus(min(ws, key=lambda w: w.get("focusHistoryID", 99)))

    def fullscreen(self, on: bool) -> None:
        w = self.active()
        state = w.get("fullscreen", 0) if w else 0            # 1: maximized with gaps, 2: the whole screen
        if w and ((on and state != 2) or (not on and state)):
            dispatch('hl.dsp.window.fullscreen_state({ internal = 2, client = 0, action = "toggle" })' if on or state == 2
                     else 'hl.dsp.window.fullscreen({ mode = "maximized" })')

    def float(self) -> None:
        dispatch('hl.dsp.window.float({ action = "toggle" })')

    def focus_dir(self, d: str) -> None:
        dispatch(f'hl.dsp.focus({{ direction = "{ {"l": "left", "r": "right", "u": "up", "d": "down"}[d]}" }})')

    def cycle(self, back: bool = False) -> None:
        cur = self.active()
        vis = [w for w in self.windows() if not (w.get("workspace") or {}).get("name", "").startswith("special")]
        here = sorted((w for w in vis if cur and self.wsid(w) == self.wsid(cur)), key=lambda w: (w["at"], w["address"]))
        if cur and len(here) > 1:
            i = next((i for i, w in enumerate(here) if w["address"] == cur["address"]), 0)
            self.focus(here[(i + (-1 if back else 1)) % len(here)])
        else:
            other = sorted((w for w in vis if not cur or w["address"] != cur["address"]), key=lambda w: w.get("focusHistoryID", 99))
            if other:
                self.focus(other[0])

    # ── workspaces: counted in order, as with Super+number ────────────────────────────
    def _workspaces(self) -> list[int]:
        mon = self.monitor()
        out = []
        for w in hj("workspaces") or []:
            i = w.get("id") if isinstance(w.get("id"), int) else int(w["name"]) if str(w.get("name", "")).isdigit() else 0
            if i > 0 and w.get("monitor") == mon.get("name"):
                out.append(i)
        return sorted(out)

    def _cur_ws(self) -> int:
        a = self.monitor().get("activeWorkspace") or {}
        return a["id"] if isinstance(a.get("id"), int) else int(a["name"]) if str(a.get("name", "")).isdigit() else 0

    def workspace_id(self, to) -> int:
        ids = self._workspaces()
        cur = self._cur_ws()
        i = ids.index(cur) if cur in ids else 0
        if to == "new":
            return (max(ids) if ids else 0) + 1
        if to in ("next", "prev"):
            return ids[(i + (1 if to == "next" else -1)) % len(ids)] if ids else 1
        if to == -1:
            return ids[-1] if ids else 1
        return ids[to - 1] if to <= len(ids) else (max(ids) if ids else 0) + 1

    def workspace(self, to) -> None:
        dispatch(f'hl.dsp.focus({{ workspace = "{self.workspace_id(to)}" }})')

    def bring(self, w: dict) -> None:
        """A window from another workspace: bring it here."""
        cur = self._cur_ws()
        if cur and self.wsid(w) != str(cur):
            dispatch(f'hl.dsp.window.move({{ workspace = "{cur}", follow = false, window = "address:{w["address"]}" }})')
        dispatch(f"hl.dsp.focus({{ window = \"address:{w['address']}\" }})")

    def move_window(self, to) -> None:
        dispatch(f'hl.dsp.window.move({{ workspace = "{self.workspace_id(to)}" }})')

    # ── apps and sites ────────────────────────────────────────────────────
    def open_app(self, app_id: str, classes: list[str], new: bool = False) -> str:
        ws = self.app_windows(classes)
        cur = self.active()
        if ws and not new and not (cur and cur["address"] == ws[0]["address"] and len(ws) == 1):
            self.focus(ws[1] if cur and cur["address"] == ws[0]["address"] else ws[0])
            return "focus"
        launch(["gtk-launch", app_id])
        return "launch"

    def open_url(self, url: str) -> None:
        launch([*self.browser, url])

    def new_window(self, url: str = "") -> None:
        """One more browser window on the current workspace."""
        if self.browser[0].endswith("xdg-open"):
            app = default_browser()
            if not app:
                raise DeskError(tr("Не задан браузер по умолчанию", "No default browser configured"))
            launch(["gtk-launch", app, *([url] if url else [])])
        else:
            launch([*self.browser, "--new-window", *([url] if url else [])])

    def open_path(self, path: str) -> None:
        launch(["xdg-open", path])

    # ── a screenshot ────────────────────────────────────────────────────────
    def grab(self):
        """A full-size screenshot of the current monitor and the width of that monitor in logical pixels."""
        from PIL import Image
        mon = self.monitor()
        ok, why = self.visible()
        if not ok:
            raise DeskError(why)
        raw = subprocess.run(["/usr/bin/grim", "-t", "ppm", "-o", mon["name"], "-"], capture_output=True, timeout=1.5).stdout
        return Image.open(io.BytesIO(raw)), mon["width"] / mon["scale"]

    def shot(self, width: int = 1280, quality: int = 72) -> tuple[bytes, float]:
        """A JPEG of the current monitor and the factor “screenshot pixel → logical pixel”."""
        im, logical = self.grab()
        return jpeg(im, logical, width, quality)


def jpeg(im, logical: float, width: int = 1280, quality: int = 72) -> tuple[bytes, float]:
    from PIL import Image
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.BILINEAR, reducing_gap=1.5)
    out = io.BytesIO()
    im.convert("RGB").save(out, "JPEG", quality=quality)
    return out.getvalue(), logical / im.width


def wait_window(desk: Desk, classes: list[str], timeout: float = 6) -> dict | None:
    """Wait until the app's window appears and gets the focus."""
    cl = {c.lower() for c in classes}
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        w = desk.active()
        if w and ((w.get("class") or "").lower() in cl or (w.get("initialClass") or "").lower() in cl):
            return w
        time.sleep(0.03)
    return None
