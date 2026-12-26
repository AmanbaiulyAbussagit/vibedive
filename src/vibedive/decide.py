"""A quick decision on a free-form phrase through the free gemini-decision-2 (~0.25 s).

What is sent is the text of the phrase and the short names of the buttons in the active window (“Compose”, “Settings”).
Screenshots, window titles, tabs, links, emails and messages are not sent.
Without a key or the network the assistant keeps working, such phrases simply go straight to Claude.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass

from .ax import CLICKABLE, El
from .lang import pack, tr

URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
_words = pack("decide")
LOCAL, QUESTIONS, PICK, NONE = _words.LOCAL, _words.QUESTIONS, _words.PICK, _words.NONE
CONTROLS = {7, 8, 11, 35, 43, 44, 45, 62, 79, 129, 130}          # buttons, checkboxes, menu items, fields
PERSONAL = re.compile(r"@|\d{4,}|\+\d|https?:|аккаунт|account", re.I)


def pick_labels(els: list[El], mode: str, browser: bool) -> dict[str, str]:
    """What to show the quick model. buttons: only the short names of buttons, all: links and lists as well, off: nothing."""
    out, seen = {}, set()
    if mode not in ("buttons", "all"):
        return out
    for e in els:
        nm = e.name[:60]
        if not nm or nm.lower() in seen or e.role not in (CLICKABLE if mode == "all" else CONTROLS) or e.role == 40:
            continue
        if mode == "buttons" and (len(nm) > 36 or len(nm.split()) > 5 or PERSONAL.search(nm) or browser and not e.web):
            continue
        seen.add(nm.lower())
        out[f"e{e.n}"] = nm
        if len(out) >= 90:
            break
    return out


@dataclass
class Verdict:
    act: str = ""
    conf: float = 0.0
    whole: float = 0.5
    pick: int = 0            # the number of the button that is enough for the whole request (0: there is none)
    pick_conf: float = 0.0
    ms: int = 0
    error: str = ""
    phrase: str = ""         # a command that parsing will understand: built-in or learned

    @property
    def button(self) -> int:
        """The number of the button if it can be clicked with confidence. “Throw away the draft” sounds like a scrap of a conversation, but there is only one button for it."""
        if self.act == "noise":
            return self.pick if self.conf < 0.6 and self.pick_conf >= 0.97 else 0
        return self.pick if self.pick_conf >= 0.9 and self.act not in ("question", "project") and not self.act.startswith("my") else 0


def load_key(files: list[str]) -> str:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    for f in files:
        try:
            for line in open(os.path.expanduser(f)):
                if line.startswith("GEMINI_API_KEY="):
                    k = line.split("=", 1)[1].strip().strip("\"'")
                    if k:
                        return k
        except OSError:
            continue
    return ""


class Decider:
    def __init__(self, key: str):
        self.key = key
        self.http = None
        self.off_until = 0.0

    @property
    def on(self) -> bool:
        return bool(self.key) and time.monotonic() >= self.off_until

    async def warm(self) -> None:
        """Open the connection ahead of time, so that the first phrase does not wait for the handshake."""
        if not self.key:
            return
        import httpx
        if self.http is None:
            self.http = httpx.AsyncClient(http2=True, timeout=httpx.Timeout(2.5, connect=3), headers={"x-goog-api-key": self.key})
        try:
            await self.http.get(URL.rsplit("/", 1)[0] + "/models?pageSize=1")
        except httpx.HTTPError:
            pass

    async def ask(self, text: str, labels: dict[str, str] | None = None, mine: list[tuple[str, str]] = ()) -> Verdict:
        """labels: the buttons on the screen, mine: the learned commands: (phrase, what it does)."""
        if not self.on:
            return Verdict(error=tr("выключено", "off"))
        if self.http is None:
            await self.warm()
        t = time.monotonic()
        qs, own = QUESTIONS, {f"my{i}": m for i, m in enumerate(mine)}
        if own:
            act = QUESTIONS["act"]
            qs = {**QUESTIONS, "act": {**act, "criteria": {**{k: f"«{say}»: {about}" for k, (say, about) in own.items()}, **act["criteria"]}}}
        if labels:
            qs = {**qs, "pick": {"type": "choice", "instructions": PICK, "criteria": {**{k: f"«{v}»" for k, v in labels.items()}, "none": NONE}}}
        try:
            r = await asyncio.wait_for(self.http.post(URL, json={"model": "gemini-decision-2", "input": tr("Фраза", "Phrase") + f": «{text[:400]}»", "questions": qs}), 1.6)
        except Exception as e:
            return Verdict(error=type(e).__name__, ms=int((time.monotonic() - t) * 1000))
        ms = int((time.monotonic() - t) * 1000)
        if r.status_code != 200:
            if r.status_code in (400, 401, 403, 404, 429):
                self.off_until = time.monotonic() + (60 if r.status_code == 429 else 600)
            return Verdict(error=f"HTTP {r.status_code}", ms=ms)
        a = r.json().get("answers", {})
        p = a.get("pick", {})
        n = int(p["choice"][1:]) if re.fullmatch(r"e\d+", p.get("choice") or "") and p["choice"] in (labels or {}) else 0
        act = a.get("act", {}).get("choice", "")
        return Verdict(act, a.get("act", {}).get("confidence", 0.0), a.get("whole", {}).get("noul", 0.5),
                       n, p.get("confidence", 0.0) if n else 0.0, ms, phrase=(LOCAL.get(act) or own.get(act) or ("",))[0])

    async def close(self) -> None:
        if self.http:
            await self.http.aclose()
