"""Buttons, links and fields of a window through the accessibility service (AT-SPI), without a neural network.

Works for GTK, Qt and Brave with the flag --force-renderer-accessibility=basic. Coordinates
are converted to logical screen pixels using the size of the Hyprland window.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass

from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus

from .desk import hj
from .lang import label_score, norm, pack, tr

A = "org.a11y.atspi."
PROPS = "org.freedesktop.DBus.Properties"
_words = pack("labels")
CLICKABLE = [7, 8, 11, 26, 33, 35, 37, 40, 43, 44, 45, 51, 52, 61, 62, 79, 88, 91, 129, 130]
MORE = [27, 29, 32, 56, 73, 83, 90, 116]           # the fallback: any text with a label
S_ACTIVE, S_EDITABLE, S_ENABLED, S_FOCUSED, S_SHOWING, S_VISIBLE = 1, 7, 8, 12, 25, 30
FIELDS = {40, 52, 61, 79}
PREFER = {43: 0.03, 88: 0.02, 62: 0.03, 129: 0.03, 35: 0.02, 37: 0.01}

@dataclass
class El:
    n: int
    role: int
    name: str
    x: float            # the centre, logical screen pixels
    y: float
    w: float
    h: float
    state: int = 0
    ref: tuple[str, str] = ("", "")
    web: bool = False   # on a page, not in the browser itself

    @property
    def kind(self) -> str:
        return _words.ROLE.get(self.role, tr("элемент", "element"))

    @property
    def focused(self) -> bool:
        return bool(self.state >> S_FOCUSED & 1)

    @property
    def field(self) -> bool:
        return self.role in FIELDS and (self.role != 61 or bool(self.state >> S_EDITABLE & 1))


def _bits(ids: list[int], n: int) -> list[int]:
    a = [0] * n
    for i in ids:
        a[i // 32] |= 1 << (i % 32)
    return [x - (1 << 32) if x >= 1 << 31 else x for x in a]


class Ax:
    def __init__(self):
        self.bus: MessageBus | None = None
        self.apps: dict[int, list[tuple[str, str]]] = {}
        self._apps_at = 0.0
        self.was_enabled: bool | None = None
        self.last: list[El] = []

    # ── connection ────────────────────────────────────────────────────────────────
    async def connect(self) -> bool:
        if self.bus and self.bus.connected:
            return True
        try:
            s = await MessageBus(bus_type=BusType.SESSION).connect()
            addr = (await self._raw(s, "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress"))[0]
            on = (await self._raw(s, "org.a11y.Bus", "/org/a11y/bus", PROPS, "Get", "ss", ["org.a11y.Status", "IsEnabled"]))[0].value
            if self.was_enabled is None:
                self.was_enabled = on
            if not on:       # apps started after this will begin to expose their elements
                await self._raw(s, "org.a11y.Bus", "/org/a11y/bus", PROPS, "Set", "ssv", ["org.a11y.Status", "IsEnabled", Variant("b", True)])
            s.disconnect()
            self.bus = await MessageBus(bus_address=addr).connect()
            return True
        except Exception:
            self.bus = None
            return False

    @staticmethod
    async def _raw(bus, dest, path, iface, member, sig="", body=(), timeout=1.5):
        r = await asyncio.wait_for(bus.call(Message(destination=dest, path=path, interface=iface, member=member, signature=sig, body=list(body))), timeout)
        if r is None or r.message_type == MessageType.ERROR:
            raise RuntimeError(r.error_name if r else tr("нет ответа", "no answer"))
        return r.body

    def _c(self, ref, iface, member, sig="", *body, timeout=1.5):
        return self._raw(self.bus, ref[0], ref[1], iface, member, sig, body, timeout)

    async def _find_apps(self) -> None:
        root = ("org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root")
        kids = (await self._c(root, A + "Accessible", "GetChildren"))[0]
        pids = await asyncio.gather(*[self._raw(self.bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                                "GetConnectionUnixProcessID", "s", [d]) for d, _ in kids], return_exceptions=True)
        self.apps = {}
        for ref, p in zip(kids, pids):
            if not isinstance(p, BaseException):
                self.apps.setdefault(p[0], []).append(tuple(ref))
        self._apps_at = time.monotonic()

    async def _frame(self, win: dict):
        """A Hyprland window → the root element of that window in the accessibility tree."""
        pid = win.get("pid")
        if pid not in self.apps or time.monotonic() - self._apps_at > 20:
            await self._find_apps()
        best = None
        for app in self.apps.get(pid, []):
            for ref in (await self._c(app, A + "Accessible", "GetChildren"))[0]:
                if ref[1].endswith("/null"):
                    continue
                name, ext = await asyncio.gather(self._name(ref), self._c(ref, A + "Component", "GetExtents", "u", 1), return_exceptions=True)
                if isinstance(ext, BaseException) or ext[0][2] <= 0:
                    continue
                score = (name == win.get("title")) * 2 + (not isinstance(name, BaseException) and bool(name) and name in win.get("title", ""))
                if best is None or score > best[0]:
                    best = (score, ref, ext[0])
        return (best[1], best[2]) if best else None

    async def _name(self, ref) -> str:
        return (await self._c(ref, PROPS, "Get", "ss", A + "Accessible", "Name"))[0].value

    # ── elements ─────────────────────────────────────────────────────────────
    async def elements(self, win: dict | None, roles: list[int] | None = None, limit: int = 260, timeout: float = 0.9) -> list[El]:
        """Visible elements of the window from top to bottom. Empty if the app does not expose them."""
        if not win or not await self.connect():
            return []
        try:
            return await asyncio.wait_for(self._elements(win, roles or CLICKABLE, limit), timeout)
        except Exception:
            self._apps_at = 0
            return []

    async def _elements(self, win, roles, limit) -> list[El]:
        fr = await self._frame(win)
        if not fr:
            return []
        frame, (fx, fy, fw, fh) = fr
        (wx, wy), (ww, wh) = win["at"], win["size"]
        refs, docs = await asyncio.gather(self._matches(frame, roles), self._docs(frame))
        # Brave: its own interface is in window points, the contents of pages in physical screen pixels
        web: set = set()
        k_web = 1.0
        if docs:
            scale = next((m["scale"] for m in hj("monitors") or [] if m.get("id") == win.get("monitor")), 1.0)
            inside, exts = await asyncio.gather(asyncio.gather(*[self._matches(d, roles) for d in docs]),
                                                asyncio.gather(*[self._c(d, A + "Component", "GetExtents", "u", 1) for d in docs]))
            web = {tuple(r) for rs in inside for r in rs}
            dw = max(e[0][2] for e in exts)
            k_ui = ww / fw if fw else 1.0
            k_web = 1 / scale if dw / scale <= ww * 1.03 else k_ui
        if len(refs) > limit * 3:
            refs = refs[: limit * 3]
        jobs = []
        for r in refs:
            jobs += [self._c(r, A + "Component", "GetExtents", "u", 1), self._name(r), self._c(r, A + "Accessible", "GetRole"),
                     self._c(r, A + "Accessible", "GetState")]
        got = await asyncio.gather(*jobs, return_exceptions=True)
        k_ui = ww / fw if fw and abs((fw / fh) / (ww / wh) - 1) < 0.06 else 1.0
        out, seen = [], set()
        for i, r in enumerate(refs):
            ext, name, role, st = got[4 * i: 4 * i + 4]
            if any(isinstance(z, BaseException) for z in (ext, name, role)):
                continue
            x, y, w, h = ext[0]
            k = k_web if tuple(r) in web else k_ui
            x, y, w, h = (x - fx) * k, (y - fy) * k, w * k, h * k
            cx, cy = x + w / 2, y + h / 2
            if w < 3 or h < 3 or not (0 <= cx <= ww and 0 <= cy <= wh):
                # a wide element that is partly off the edge can still be clicked
                l, t, rr, b = max(x, 0), max(y, 0), min(x + w, ww), min(y + h, wh)
                if w < 3 or h < 3 or rr - l < 8 or b - t < 8:
                    continue
                cx, cy = (l + rr) / 2, (t + b) / 2
            state = (st[0][0] | st[0][1] << 32) if not isinstance(st, BaseException) else 0
            name = re.sub(r"\s+", " ", name or "").strip()
            key = (role[0], name, round(cx), round(cy))
            if key in seen or (not name and role[0] not in FIELDS | {43, 62}):
                continue
            seen.add(key)
            out.append(El(0, role[0], name, wx + cx, wy + cy, w, h, state, tuple(r), tuple(r) in web))
        out.sort(key=lambda e: (round(e.y / 12), e.x))
        out = out[:limit]
        for i, e in enumerate(out, 1):
            e.n = i
        self.last = out
        return out

    async def _docs(self, frame) -> list:
        """Visible web pages inside a window (only for apps based on Chromium)."""
        try:
            rule = [_bits([S_SHOWING], 2), 1, {}, 1, _bits([95], 5), 2, [], 1, False]
            return (await self._c(frame, A + "Collection", "GetMatches", "(aiia{ss}iaiiasib)uib", rule, 1, 0, True))[0]
        except (RuntimeError, asyncio.TimeoutError):
            return []

    async def _matches(self, frame, roles) -> list:
        """Visible elements of the kinds we need. Brave searches by itself, other apps (GTK4, Qt) are walked branch by branch."""
        try:
            rule = [_bits([S_SHOWING], 2), 1, {}, 1, _bits(roles, 5), 2, [], 1, False]
            return (await self._c(frame, A + "Collection", "GetMatches", "(aiia{ss}iaiiasib)uib", rule, 1, 0, True))[0]
        except (RuntimeError, asyncio.TimeoutError):
            pass
        want = set(roles)
        out, level, seen = [], [frame], 0
        while level and seen < 1500:
            seen += len(level)
            kids = await asyncio.gather(*[self._c(r, A + "Accessible", "GetChildren") for r in level], return_exceptions=True)
            nxt = [tuple(k) for ks in kids if not isinstance(ks, BaseException) for k in ks[0] if not k[1].endswith("/null")][:600]
            meta = await asyncio.gather(*[self._c(r, A + "Accessible", m) for r in nxt for m in ("GetRole", "GetState")], return_exceptions=True)
            level = []
            for i, r in enumerate(nxt):
                role, st = meta[2 * i], meta[2 * i + 1]
                if isinstance(role, BaseException) or isinstance(st, BaseException) or not st[0][0] >> S_SHOWING & 1:
                    continue
                level.append(r)
                if role[0] in want:
                    out.append(r)
        return out

    async def find(self, label: str, win: dict | None, cached: list[El] | None = None) -> tuple[El | None, float]:
        """The element with the spoken name: buttons and links first, then any visible text."""
        said = [label, *next((v.split("|") for k, v in _words.OTHER.items() if re.fullmatch(k, norm(label))), [])]
        short = re.sub(_words.OF, "", norm(label))
        if short != norm(label) and len(short) > 2:
            said.append(short)
        for roles in (CLICKABLE, MORE):
            els = cached if cached and roles is CLICKABLE else await self.elements(win, roles)
            best = sorted(((max(label_score(q, e.name) for q in said) + PREFER.get(e.role, 0), -e.y, e) for e in els if e.name), key=lambda t: t[:2], reverse=True)
            if best and best[0][0] >= 0.72:
                top = best[0]
                if top[0] < 0.95 and any(b[2].name != top[2].name and top[0] - b[0] < 0.02 for b in best[1:4]):
                    return None, top[0]                          # several different ones fit: let the model decide
                return top[2], min(top[0], 1.0)
            if not els and roles is CLICKABLE:
                return None, 0.0
        return None, 0.0

    async def alive(self, e: El, win: dict) -> bool:
        """Is the element still in the same place?"""
        try:
            name = await self._name(e.ref)
            st = await self._c(e.ref, A + "Accessible", "GetState")
            return re.sub(r"\s+", " ", name or "").strip() == e.name and bool(st[0][0] >> S_SHOWING & 1)
        except Exception:
            return False

    async def focus(self, e: El) -> bool:
        """Put the cursor in a field without touching the mouse."""
        try:
            return bool((await self._c(e.ref, A + "Component", "GrabFocus"))[0])
        except Exception:
            return False

    def describe(self, els: list[El], limit: int = 120) -> str:
        """The list for the model: “12 button “Send” 640,320”."""
        rows = []
        for e in els[:limit]:
            nm = "" if e.role == 40 or not e.name else tr(f" «{e.name[:70]}»", f" “{e.name[:70]}”")
            rows.append(f"{e.n} {e.kind}{nm}{tr(' [курсор здесь]', ' [cursor is here]') if e.focused and e.field else ''}")
        return "\n".join(rows)

    async def restore(self) -> None:
        if self.was_enabled is False and os.environ.get("VIBEDIVE_AX_RESTORE"):
            try:
                s = await MessageBus(bus_type=BusType.SESSION).connect()
                await self._raw(s, "org.a11y.Bus", "/org/a11y/bus", PROPS, "Set", "ssv", ["org.a11y.Status", "IsEnabled", Variant("b", False)])
                s.disconnect()
            except Exception:
                pass
        if self.bus:
            self.bus.disconnect()
            self.bus = None


__all__ = ["Ax", "CLICKABLE", "El", "FIELDS", "MORE"]
