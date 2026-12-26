"""The connection to the Quickshell pill: lines of JSON through a socket."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time

from .config import LANG, ROOT, RUN, tied


class Panel:
    def __init__(self, on_event):
        self.on_event = on_event
        self.path = os.path.join(RUN, "panel.sock")
        self.w: asyncio.StreamWriter | None = None
        self.state_now = {"t": "state", "shown": False, "phase": "idle", "mode": "", "line": ""}
        self.card_now = ""
        self.ask_now: dict = {"t": "ask"}
        self.proc: subprocess.Popen | None = None
        self.server = None
        self._level_at = self._card_at = 0.0
        self._card_later: asyncio.TimerHandle | None = None
        self.born = 0.0                           # when the pill was started
        self.falls: list[float] = []              # when it crashed
        self.screen = (0.0, 0.0, 1280.0)          # the top left corner and the width of the screen with the pill

    async def start(self) -> None:
        if os.path.exists(self.path):
            os.unlink(self.path)
        self.server = await asyncio.start_unix_server(self._client, self.path)
        if os.environ.get("VIBEDIVE_NO_PANEL"):
            return
        self._launch("w")

    def _launch(self, mode: str) -> None:
        self.born = time.monotonic()
        with open(os.path.join(RUN, "panel.log"), mode) as out:
            self.proc = subprocess.Popen(tied(["qs", "-p", f"{ROOT}/overlay", "--no-color"]), env={**os.environ, "VIBEDIVE_SOCK": self.path, "VIBEDIVE_LANG": LANG},
                                         stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)

    def fell(self) -> bool:
        """There is no pill: the program closed or never got in touch."""
        return self.proc is not None and (self.proc.poll() is not None or self.w is None and time.monotonic() - self.born > 10)

    def restart(self) -> bool:
        """Start it again: it will get the state when it connects. False: it crashes time after time, do not try any more."""
        now = time.monotonic()
        self.falls = [t for t in self.falls if now - t < 120] + [now]
        if len(self.falls) > 3:
            return False
        if self.proc.poll() is None:
            self.proc.kill()
        self._launch("a")
        return True

    async def _client(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        self.w = w
        for m in (self.state_now, {"t": "card", "text": self.card_now}, self.ask_now):
            self._send(m)
        try:
            while line := await r.readline():
                try:
                    self.on_event(json.loads(line))
                except json.JSONDecodeError:
                    continue
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        if self.w is w:
            self.w = None

    def _send(self, m: dict) -> None:
        if self.w and not self.w.is_closing():
            self.w.write((json.dumps(m, ensure_ascii=False) + "\n").encode())

    def state(self, **kw) -> None:
        if "line" in kw:
            kw.setdefault("dim", False)
            kw.setdefault("signal", "")
        self.state_now.update(kw)
        self._send({"t": "state", **kw})

    def hold(self, on: bool) -> None:
        """A conversation is going on: the screen must not go off because the mouse and the keyboard are not touched."""
        if on != self.state_now.get("hold"):
            self.state(hold=on)

    def draw(self, on: bool, bare: bool = False) -> None:
        """The drawing layer. bare: remove the toolbar for the time of the screenshot."""
        self.state(draw=on, bare=bare)

    def covers(self, x: float, y: float) -> bool:
        """Is the point under the pill or the card (with a margin)."""
        low = 490 if self.card_now or self.ask_now.get("question") else 76
        return self.state_now["shown"] and 32 <= y - self.screen[1] <= low and abs(x - self.screen[0] - self.screen[2] / 2) <= 300

    def through(self) -> None:
        """Let the mouse through the pill for 0.7 s."""
        self._send({"t": "through"})

    def level(self, v: float) -> None:
        now = time.monotonic()
        if now - self._level_at > 0.055:
            self._level_at = now
            self._send({"t": "level", "v": round(v, 2)})

    def card(self, text: str) -> None:
        """No more than ~12 times a second: the answer comes in small pieces."""
        self.card_now = text
        now = time.monotonic()
        if self._card_later:
            self._card_later.cancel()
            self._card_later = None
        if now - self._card_at > 0.08 or not text:
            self._card_at = now
            self._send({"t": "card", "text": text})
        else:
            self._card_later = asyncio.get_running_loop().call_later(0.08, lambda: self.card(self.card_now))

    def read(self, n: int) -> None:
        """How many characters of the card have been said: it scrolls along with them."""
        self._send({"t": "read", "n": n})

    def ask(self, question: str = "", detail: str = "", options: list[str] | None = None, hint: str = "") -> None:
        """hint: in place of “say yes or no”: the answer will be different and no buttons are needed."""
        self.ask_now = {"t": "ask", "question": question, "detail": detail, "options": options or [], "hint": hint}
        self._send(self.ask_now)

    def ring(self, x: float, y: float) -> None:
        self._send({"t": "ring", "x": round(x), "y": round(y)})

    def marks(self, items: list[dict]) -> None:
        self._send({"t": "marks", "items": items})

    def stop(self) -> None:
        if self.server:
            self.server.close()
        if self.w:
            self.w.close()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if os.path.exists(self.path):
            os.unlink(self.path)
