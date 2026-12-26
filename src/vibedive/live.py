"""Talking by voice to a Claude Code session that is open in a terminal.

The session stays in its window. The words are typed into its input line, and the focus, the clipboard and the person's draft are not touched.
The answer is taken from the conversation file that Claude Code keeps itself. The same session must not be started as a second process:
the conversation would split in two, and the window would not see what was said by voice.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time

from . import sessions
from .desk import DeskError, hj
from .dialog import Dialog
from .grammar import L, yesno
from .lang import norm, tr
from .sessions import Session

TICK = 0.15                                               # how often to look for something new, s
MINE = 300                                                # how many seconds to wait for the answer to our request, then the session works on its own
SETTLE = 1.2                                              # s: for the first 0.6 s after the input line becomes empty, Claude Code does not accept an answer to a question,
                                                          # and the digit would go to the buttons of the mods (effort-band would change the effort)
CHUNK = 8_000_000
MARKS = (b'"type":"assistant"', b'"promptSource"', b'"call-started"', b'"queue-operation"', b'"turn_duration"')
PERMIT = "permission prompt"


class Lost(RuntimeError):
    """The session did not hear. The text is for the user, it is said aloud."""


# ── which part of an answer is worth listening to ─────────────────────────────────────────────
def spoken(md: str) -> str:
    """An answer with markup → what can be listened to: without code, tables and addresses."""
    out = []
    for ln in re.sub(r"```.*?(?:```|$)", "\n", md, flags=re.S).splitlines():
        s = ln.strip()
        if s.startswith("|") or re.fullmatch(r"[-*_=\s]{3,}", s):
            continue
        s = re.sub(r"^(?:(?:#{1,6}|>+|[-*•]|\d+[.)])\s+)+(?:\[[ xх]\]\s*)?", "", s)
        s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"`([^`]*)`", r"\1", s)
        s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)
        s = re.sub(r"(?<![\w*])[*_]([^*_]+)[*_](?![\w*])", r"\1", s)
        s = re.sub(r"(?:~|\.{1,2})?(?:/[\w.\-]+)+/([\w.\-]+)", r"\1", s).strip()
        if s and s[-1] not in ".!?…:;,":
            s += "."
        out.append(s)
    return re.sub(r"\n{2,}", "\n", "\n".join(out)).strip()


def brief(text: str, limit: int) -> tuple[str, str]:
    """The beginning of an answer in whole sentences, and everything else."""
    if len(text) <= limit + 60:
        return text, ""
    n = 0
    for m in re.finditer(r"[^\n]+?(?:[.!?…:](?=\s|$)|(?=\n)|$)\s*", text):
        if n and m.end() > limit:
            break
        n = m.end()
    if n > limit * 2:                                     # one sentence half a page long
        n = text.rfind(" ", 0, limit)
    return text[:n].strip(), text[n:].strip()


# ── the conversation file ───────────────────────────────────────────────────────────
def events(raw: bytes) -> list[tuple]:
    """What is new: (“said”, text, is it the end of the answer), (“failed”, text), (“tool”, name, input, number), (“heard” | “queued”, words), (“taken”,), (“end”,)."""
    out: list[tuple] = []
    for ln in raw.splitlines():
        if not any(k in ln for k in MARKS):
            continue
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        kind, m = r.get("type"), r.get("message") or {}
        if r.get("isSidechain") or r.get("isMeta"):
            continue
        if kind == "assistant":
            last = m.get("stop_reason") not in (None, "tool_use")
            for b in m.get("content") or []:
                if b.get("type") == "text" and b["text"].strip():
                    out.append(("failed", b["text"]) if r.get("isApiErrorMessage") else ("said", b["text"], last))
                elif b.get("type") == "tool_use":
                    out.append(("tool", b.get("name", ""), b.get("input") or {}, b.get("id")))
        elif kind == "call-started":
            out.append(("tool", r.get("name", ""), r.get("input") or {}, r.get("toolUseId")))
        elif kind == "user" and r.get("promptSource"):
            c = m.get("content")
            out.append(("heard", c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if b.get("type") == "text")))
        elif kind == "queue-operation":
            out.append(("queued", str(r.get("content") or "")) if r.get("operation") == "enqueue" else ("taken",))
        elif kind == "system" and r.get("subtype") == "turn_duration":
            out.append(("end",))
    return out


class Tail:
    """The tail of the conversation from the minute we connected. Read in a separate thread."""

    def __init__(self, s: Session):
        self.s, self.id = s, s.id
        self.path, self.pos = "", 0
        self._find()

    def _find(self) -> None:
        """Do not retell the old: begin from the end of what is already written."""
        self.path = sessions.transcript(self.id)
        self.pos = os.path.getsize(self.path) if self.path else 0

    def read(self) -> tuple[dict | None, list[tuple]]:
        """The state of the session and the new records. None: the session is gone."""
        d = sessions.state(self.s.pid)
        if d is None:
            return None, []
        try:
            if d["sessionId"] != self.id:                 # another conversation was started or opened in the same window
                self.id = self.s.id = d["sessionId"]
                self._find()
            self.path = self.path or sessions.transcript(self.id)      # a new conversation gets its file with the first request
            if not self.path or os.path.getsize(self.path) <= self.pos:
                return d, []
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                raw = f.read(CHUNK)
        except OSError:
            return d, []
        end = raw.rfind(b"\n") + 1
        self.pos += end or (len(raw) if len(raw) == CHUNK else 0)      # a record longer than the part we read: skip it
        return d, events(raw[:end])


class Live:
    """From the outside it looks like Dialog: open, close, send, interrupt, busy, label. ui: the main module, h: running in the hands thread."""

    def __init__(self, ui, desk, h, read: int = 350):
        self.ui, self.desk, self.h, self.read = ui, desk, h, read
        self.s: Session | None = None
        self.client = None                                # not None: connected
        self.reader: asyncio.Task | None = None
        self.asking: asyncio.Task | None = None           # the session is waiting for an answer, and we are asking for it
        self.listening = False                            # our question was said aloud and is waiting for the person's words
        self.later = ""
        self.started: set[str] = set()                    # calls whose beginning has already been reported
        self.turn = False                                 # the session is answering now
        self.mine = 0.0                                   # when our request that has no answer yet was sent
        self.queued = False                               # it is waiting for the session to finish the previous one
        self.sent, self.got = "", asyncio.Event()
        self.t_sent = self.first_ms = self.quiet = 0.0
        self.spoke = False                                # “let me see” has already been said for this request
        self.last_text = self.rest = ""

    @property
    def busy(self) -> bool:
        return bool(self.mine) and time.monotonic() - self.mine < MINE

    @property
    def here(self) -> bool:
        return self.s is not None and sessions.state(self.s.pid) is not None

    @property
    def session(self) -> str:
        return self.s.id if self.s else ""

    @property
    def project(self) -> str:
        return self.s.project if self.s else ""

    @property
    def cwd(self) -> str:
        return self.project or (self.s.cwd if self.s else "")

    @property
    def label(self) -> str:
        return self.s.label if self.s else ""

    def _now(self) -> str:
        """The state at this very moment and not at the last look."""
        return (sessions.state(self.s.pid) or {}).get("status") or ""

    # ── connecting ──────────────────────────────────────────────────────────
    async def attach(self, s: Session) -> None:
        await self.close()
        self.s = s
        await self.open()

    async def open(self, *_, **__) -> None:
        if self.client:
            return
        await self._fresh()
        self.client, self.mine, self.queued, self.rest, self.quiet = self, 0.0, False, "", 0.0
        self.turn = self.s.status == "busy"
        self.reader = asyncio.create_task(self._follow(Tail(self.s)))
        if self.s.status == "waiting":
            self._ask()

    async def close(self) -> None:
        self.client, self.mine = None, 0.0
        for t in (self.reader, self.asking):
            if t and t is not asyncio.current_task():
                t.cancel()
        self.reader = self.asking = None

    async def _fresh(self) -> None:
        """Before pressing anything: is the session alive and which window is it in."""
        now = await asyncio.get_running_loop().run_in_executor(None, lambda: sessions.opened(hj("clients") or [], full=False))
        s = next((x for x in now if self.s and x.pid == self.s.pid), None)
        if s is None:
            raise Lost(tr("Эта сессия уже закрыта.", "This session is already closed."))
        if not s.window:
            raise Lost(tr("Сессия открыта, но её окна я не вижу. Покажи его на экране и повтори.", "The session is open, but I can’t see its window. Bring it up on the screen and try again."))
        self.s.window, self.s.status, self.s.waits = s.window, s.status, s.waits

    def seen(self) -> bool:
        """Can the window of the session be seen now: then there is no need to repeat the answer on the card."""
        return self.s.window["address"] in sessions.on_screen(hj("clients") or [], hj("monitors") or [])

    # ── the person's words ───────────────────────────────────────────────────────
    async def send(self, text: str) -> None:
        await self.open()
        text = " ".join(text.split())
        self.t_sent, self.first_ms, self.spoke = time.monotonic(), 0.0, False
        await self._fresh()
        if self.s.status == "waiting":
            await self._reply(text)
            return
        self.sent, self.queued, self.mine = norm(text), False, self.t_sent
        self.got.clear()
        try:
            await self._type(text)
        except DeskError as e:
            self.mine = 0.0
            raise Lost(tr("Не получилось", "That didn’t work") + f": {e}.") from e
        except BaseException:
            self.mine = 0.0
            raise

    async def _type(self, text: str) -> None:
        a, hands = self.s.window["address"], self.desk.hands
        await self.h(hands.tap_in, a, "s", "CTRL")        # hide the draft that was being typed: it comes back by itself after sending
        await asyncio.sleep(0.1)
        await self.h(hands.type_in, a, " " * (text[0] in "/!#?&") + text)      # the commands of Claude Code itself begin with these characters
        await asyncio.sleep(0.15)
        if self._now() == "waiting":                      # a question appeared at the last moment: Enter would have answered it
            raise Lost(tr("Клод как раз о чём-то спросил. Сначала ответь ему.", "Claude has just asked something. Answer that first."))
        for wait in (2.0, 2.5):
            await self.h(hands.tap_in, a, "Return")
            end = time.monotonic() + wait
            while time.monotonic() < end:
                if self.got.is_set() or self._now() == "waiting":      # the user's hook asks before sending: see _question
                    return
                await asyncio.sleep(0.05)
            if self._now() == "busy":                     # accepted, but not written down yet: there is no need for a second Enter
                return
        raise Lost(tr("Не вижу, чтобы сессия получила твои слова. Посмотри на её окно.", "I can’t see that the session got your words. Take a look at its window."))

    async def interrupt(self) -> None:
        self.mine, self.queued = 0.0, False
        await asyncio.sleep(0.2)                          # the person may have pressed Escape, and a second one in a row would open the list of past messages
        if self._now() in ("busy", "waiting"):
            await self.h(self.desk.hands.tap_in, self.s.window["address"], "Escape")

    async def set_model(self, name: str) -> None:
        raise Lost(tr("Модель этой сессии меняется в её окне.", "This session’s model is changed in its own window."))      # /model would change it for all new sessions too

    # ── what is going on in the session ──────────────────────────────────────────────
    async def _follow(self, tail: Tail) -> None:
        loop, s, was, lost = asyncio.get_running_loop(), self.s, self.s.status, 0
        while True:
            await asyncio.sleep(TICK)
            d, new = await loop.run_in_executor(None, tail.read)
            if d is None:                                 # once: we may have caught the file half-written
                lost += 1
                if lost > 10:
                    self.client = None
                    self.ui.live_gone()
                    return
                continue
            lost, now = 0, d.get("status") or ""
            s.status, s.waits, s.title = now, d.get("waitingFor") or "", sessions.title_of(d)
            for e in new:
                self._event(*e)
            if now == "waiting" and was != "waiting":
                self._ask()
            elif now != "waiting" and self.listening:     # answered from the keyboard
                self.ui.give_answer(None)
            if now == "busy" and was != "busy":
                self.turn = True
            t = time.monotonic()
            self.quiet = (self.quiet or t) if now == "idle" else 0.0
            if self.quiet and t - max(self.quiet, self.t_sent + 1.5) > 0.8 and (self.turn or self.mine and self.got.is_set()):
                self._end()                               # interrupted, or it was a command: there will be no record of the end of the answer
            was = now
            self.ui.tag()

    def _event(self, kind: str, *a) -> None:
        if kind in ("heard", "queued"):
            if self.sent and self.sent in norm(a[0]):
                self.queued = kind == "queued"
                self.got.set()
        elif kind == "taken":
            self.queued = False
        elif kind == "tool":
            if a[2] not in self.started:
                self.started.add(a[2])
                self._status(Dialog.describe(a[0], a[1]))
        elif kind == "said":
            self._said(*a)
        elif kind == "failed":
            self.ui.log(tr("ошибка Claude: ", "Claude error: ") + a[0][:300])
            self._speak(Dialog.trouble(a[0]))
        elif kind == "end" and not self.queued:
            self._end()

    def _said(self, md: str, last: bool) -> None:
        if self.mine and not self.first_ms:
            self.first_ms = (time.monotonic() - self.t_sent) * 1000
        self.last_text = text = spoken(md)
        if last:
            short, self.rest = brief(text, self.read)
            self._speak((short + (tr(" Остальное на экране.", " The rest is on the screen.") if self.rest else "")) if short else tr("Готово, ответ на экране.", "Done, the answer is on the screen."))
        elif self.mine and not self.spoke and len(text) <= 160 and time.monotonic() - self.t_sent < 20:
            self.spoke = True
            self._speak(text)
        elif text:
            self._status(text.replace("\n", " ")[:90])

    def _status(self, text: str) -> None:
        """What it is busy with. Only while it is doing our request: the rest can be seen in its window. And never over the person's words."""
        if self.busy and not self.ui.hears:
            self.ui.status(text)

    def _speak(self, text: str) -> None:
        if not self.ui.awake or self.ui.hushed:
            return
        if not self.seen():
            self.ui.card(text, new=True)
        self.ui.say_delta(text)
        self.ui.say_flush()

    def _end(self) -> None:
        took = time.monotonic() - self.t_sent if self.mine else 0.0
        self.turn, self.mine = False, 0.0
        self.started.clear()
        self.ui.claude_state(False, seconds=took)
        self.ui.go(self._reproject())

    async def _reproject(self) -> None:
        """At the beginning of a conversation it is not clear yet which project it is about."""
        s, sid = self.s, self.s.id
        got = await asyncio.get_running_loop().run_in_executor(None, sessions.by_id, sid)
        if got and got.project and s.id == sid:
            s.project = got.project
            self.ui.tag()

    # ── the questions of the session ───────────────────────────────────────────────────────
    def _ask(self) -> None:
        self.asking = self.ui.go(self._question())

    async def _hear(self, question: str, hint: str = "") -> str | None:
        self.listening = True
        self.ui.phase("idle", "")
        try:
            return await self.ui.ask(question, hint=hint)
        finally:
            self.listening = False

    async def _question(self) -> None:
        try:
            await self._ask_and_reply()
        except (Lost, DeskError) as e:
            self.mine = 0.0
            self.ui.say(str(e))

    def _held(self) -> bool:
        """The request is typed but not sent yet: the user's hook asks first (“effort high, send it like this?”)."""
        return bool(self.mine) and not self.got.is_set()

    async def _ask_and_reply(self) -> None:
        """The session is waiting. The question itself gets into the conversation file only together with the answer, so the person reads it in the window."""
        await asyncio.sleep(0.25)
        if self.s.status != "waiting" or not self.ui.awake or self.client is None:
            return
        permit = self.s.waits == PERMIT
        if not self.seen():                               # we do not pull the window forward: the person may have been typing in another one, and Enter would answer for them
            if yesno(await self._hear(tr("Клод просит разрешение. Показать?", "Claude is asking for permission. Show it?") if permit else tr("Клод задал вопрос. Показать?", "Claude has a question. Show it?")) or "") is not True:
                return
            await self.h(self.desk.focus, self.s.window)
        got = await (self._hear(tr("Клод просит разрешение, запрос на экране. Можно?", "Claude is asking for permission, the request is on the screen. Allow it?")) if permit else
                     self._hear(tr("Перед отправкой есть вопрос, он на экране. Отправить?", "There’s a question before sending, it’s on the screen. Send it?"),
                                hint=tr("Скажи «да», «нет» или номер", "Say “yes”, “no” or a number")) if self._held() else
                     self._hear(tr("Клод задал вопрос, он на экране.", "Claude has a question, it’s on the screen."), hint=tr("Назови номер или ответь словами", "Say a number or answer in your own words")))
        if got and self._now() == "waiting":              # has it been answered from the keyboard in the meantime
            await self._reply(got)

    async def _reply(self, said: str) -> None:
        a, w, yes, tap = self.s.window["address"], norm(said), yesno(said), self.desk.hands.tap_in
        n = L.picked(w)
        simple = self.s.waits == PERMIT or self._held()   # such a question is answered with “yes” or “no”
        self.t_sent, self.first_ms, self.spoke = time.monotonic(), 0.0, False
        if (1 <= n <= 9 and yes is not False) or (simple and yes):
            self.mine = self.t_sent
            await self.h(tap, a, "s", "CTRL")             # with a draft in the line, the digit would land in it
            await asyncio.sleep(SETTLE)
            if self._now() != "waiting":                  # it was answered from the keyboard in time: nobody needs the digit any more
                await self.h(tap, a, "s", "CTRL")
                return
            await self.h(tap, a, str(n or 1))
            await asyncio.sleep(0.9)
            await self.h(tap, a, "s", "CTRL")             # bring the draft back
            if self._now() == "waiting" and self.client:  # there were several questions
                self._ask()
            return
        await self.h(tap, a, "Escape")                    # an answer in the person's own words: close the question, send the words as a message
        if L.NEVER.fullmatch(w) or simple and yes is False:
            self.mine = 0.0
            if not self.turn:
                self._end()
            return
        for _ in range(40):
            await asyncio.sleep(0.05)
            if self._now() != "waiting":
                await self.send(said)
                return
        raise Lost(tr("Вопрос в окне не закрывается. Ответь на него с клавиатуры.", "The question in the window won’t close. Answer it from the keyboard."))
