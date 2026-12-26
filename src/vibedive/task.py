"""A task on the screen: a phrase → a screenshot and the elements → the lines of the pilot → actions, until “done”."""

from __future__ import annotations

import asyncio
import io
import re
import time
from dataclasses import dataclass, field

from . import safety
from .act import BROWSERS, Actor, Done
from .grammar import Cmd
from .lang import RU, tr
from .names import first_hit
from .pilot import Pilot, parse_line

LOOKS_MAX = 14
# what cannot be judged from the list of buttons: a screenshot is needed
VISUAL = re.compile(tr(
    r"экран|вид(?:ишь|но)|картин|фото|график|цвет|красн|син|зелен|желт|изображ|видео|рисун|как[оа][ейя] (?:тут|здесь)|внешн|справа|слева|сверху|снизу|первы|втор|треть|последн|прочита|написано",
    r"screen|\bsee\b|\blooks?\b|picture|image|photo|chart|graph|colou?r|\bred\b|\bblue\b|green|yellow|video|drawing|\bdraw|\bleft\b|\bright\b|\btop\b|bottom|first|second|third|\blast\b|\bread\b|written|\bsays?\b|what(?: i|')s (?:this|that|here)"))
DECLINED = tr("Не стал: ты отказался", "Not done: you said no")


@dataclass
class Outcome:
    ok: bool = True
    handoff: str = ""            # a job for Claude Code
    note: str = ""
    said: str = ""
    steps: list[str] = field(default_factory=list)
    first_ms: float = 0          # from the beginning of the task to the first action
    looks: int = 0
    replay: list[str] | None = field(default_factory=list)      # the same steps without numbers and coordinates; None: they cannot be repeated without the model
    where: str = ""              # the app where it began


def by_name(label: str, btn: str = "left") -> str | None:
    """A click recorded by the label of the button."""
    name = " ".join(label.split())
    q = tr("«»", "“”")
    return f"{'click' if btn == 'left' else btn} {q[0]}{name}{q[1]}" if 1 < len(name) <= 60 and not set(name) & set(q + "{}") else None


class Task:
    """ui: status(text), say(text), confirm(question) → bool, ask(question) → str | None, perform(phrase) → Done"""

    def __init__(self, actor: Actor, pilot: Pilot, ui, image: str = "auto", gate: asyncio.Event | None = None, sketch=None):
        self.a, self.p, self.ui, self.image, self.gate = actor, pilot, ui, image, gate
        self.sketch = sketch         # what the person circled (sketch.py)
        self.acted_at = 0.0
        self.out = Outcome()
        self.els = []
        self.scale = 1.0
        self.win: dict | None = None
        self.approved = False
        self.asked = ""
        self.look = False
        self.typed = ""
        self.t0 = 0.0
        self.acted = False
        self.unclear = 0
        self.stale = False           # after our actions the list of elements may be out of date
        self.hint = ""               # what to tell the model together with the new screenshot

    async def context(self, head: str, force_image: bool = False) -> tuple[str, bytes | None]:
        a = self.a
        (self.win, self.els), wins = await asyncio.gather(a.fresh(0.5), a.h(a.desk.windows))
        first = self.sketch is not None and not self.shown
        want = self.image == "always" or force_image or (self.image == "auto" and (len(self.els) < 6 or self._visual(head)))
        shot = None
        if first:
            shot, self.scale, self.shown = self.sketch.jpeg, self.sketch.scale, True
        elif want:
            shot, self.scale = await a.h(a.desk.shot)
        w, self.stale = self.win, False
        def named(x: dict, limit: int) -> str:
            return x["class"] + tr(f" «{x['title'][:limit]}»", f" “{x['title'][:limit]}”")
        rows = [head, *([self.sketch.for_pilot(self.els)] if first else []), tr("Окно: ", "Window: ") + (named(w, 90) if w else tr("нет активного окна", "there is no active window"))]
        rest = [named(x, 40) for x in wins if not w or x["address"] != w["address"]][:8]
        if rest:
            rows.append(tr("Другие окна: ", "Other windows: ") + "; ".join(rest))
        rows.append(tr("Элементы окна", "Window elements") + f":\n{a.ax.describe(self.els)}" if self.els else
                    tr("Элементы: программа их не отдаёт, работай по снимку", "Elements: the app does not provide them, work from the screenshot"))
        rows.append(tr("Снимок приложен, 1280 в ширину.", "The screenshot is attached, 1280 wide.") if shot else
                    tr("Снимок не приложен: если списка мало, напиши look.", "No screenshot is attached: if the list is not enough, write look."))
        return "\n".join(rows), shot

    @staticmethod
    def _visual(text: str) -> bool:
        return bool(VISUAL.search(text.lower().replace("ё", "е")))

    async def run(self, phrase: str, before: str = "") -> Outcome:
        self.t0 = time.monotonic()
        self.a.desk.hands.placed = None
        self.out.where = await self.a.app()
        head = (before + "\n" + tr(f"Фраза: «{phrase}»", f"Phrase: “{phrase}”")).strip()
        force = False
        while True:
            text, shot = await self.context(head, force)
            self.look, self.asked, self.approved = False, "", False
            r = await self.p.turn(text, shot, self._line, lambda name: self.ui.status(tr("Ищу в интернете…", "Searching the web…")) if self.gate is None or self.gate.is_set() else None)
            if r.error:
                self.out.ok, self.out.note = False, r.error
                break
            if self.asked:
                answer = await self.ui.ask(self.asked, ahead=True)
                if answer is None:
                    break
                head, force = tr(f"Ответ пользователя: «{answer}»", f"The user answered: “{answer}”"), False
                continue
            if not self.look:
                break
            self.out.looks += 1
            self._keep("look")
            if self.out.looks > LOOKS_MAX:
                self.out.ok, self.out.note = False, tr("Слишком много шагов, остановился", "Too many steps, I stopped")
                break
            await self.settle()
            head, force = (self.hint + " " + tr("Новый вид после твоих действий. Продолжай задачу или done.", "This is the new view after your actions. Continue the task or write done.")).strip(), True
            self.hint = ""
        return self.out

    async def settle(self, longest: float = 2.5) -> None:
        """Wait until the screen stops changing (a page has loaded, a menu has opened)."""
        from PIL import Image, ImageChops
        end, last, calm = time.monotonic() + longest, None, 0
        await asyncio.sleep(0.18)
        while time.monotonic() < end:
            raw, _ = await self.a.h(self.a.desk.shot, 320, 40)
            im = Image.open(io.BytesIO(raw)).convert("L")
            if last is not None:
                h = ImageChops.difference(im, last).histogram()
                calm = calm + 1 if sum(h[24:]) < im.width * im.height * 0.004 else 0
                if calm >= 1:
                    return
            last = im
            await asyncio.sleep(0.09)

    # ── the lines of the pilot ────────────────────────────────────────────────────────
    async def script(self, commands: str) -> str:
        """Commands from Claude (the desk tool): carry them out in a row and report briefly."""
        self.out, self.look, self.hint = Outcome(), False, ""
        self.a.desk.hands.placed = None
        n = 0
        for line in commands.splitlines():
            if not line.strip():
                continue
            if parse_line(line.strip()) is None:
                return tr(f"Выполнено строк: {n}. Непонятная строка: {line[:80]}", f"Lines done: {n}. Cannot make out the line: {line[:80]}")
            if not await self._line(line.strip()):
                why = self.out.note or self.hint or (tr("экран изменился, посмотри на него снова", "the screen has changed, look at it again") if self.look else tr("остановлено", "stopped"))
                return tr(f"Выполнено строк: {n}. Остановлено на «{line[:80]}»: {why}", f"Lines done: {n}. Stopped at “{line[:80]}”: {why}")
            n += 1
        await self.settle(1.2)
        return tr(f"Выполнено строк: {n}. Проверь результат через look, если он важен.", f"Lines done: {n}. Check the result with look if it matters.")

    def _keep(self, step: str | None) -> None:
        """Record a step so that it can be repeated without the model; None: it cannot be repeated."""
        self.out.replay = None if step is None or self.out.replay is None else [*self.out.replay, step]

    async def replay(self, line: str) -> Done:
        """A step of a learned command. A click waits until the right button appears on the screen."""
        if parse_line(line)["op"] == "look":
            await self.settle()
            return Done()
        end = time.monotonic() + 4
        while True:
            self.win, self.els = await self.a.fresh(0.1)
            self.out, self.look, self.stale = Outcome(), False, False
            if await self._line(line):
                return Done()
            if not self.look or time.monotonic() > end:
                return Done(False, note=self.out.note or tr("Не нашла на экране нужное", "I couldn’t find it on the screen"), lost=self.look)
            await asyncio.sleep(0.25)

    async def _line(self, line: str) -> bool:
        if self.gate is not None:
            await self.gate.wait()                               # the phrase may still go on
        d = parse_line(line)
        if d is None:
            self.unclear += 1
            return self.unclear < 4
        op = d["op"]
        a, hands = self.a, self.a.desk.hands
        if op == "done":
            return True
        if op == "say":
            self._keep(None)                                     # the answer depends on what is on the screen
            self.out.said = (self.out.said + " " + d["text"]).strip()
            self.ui.say(d["text"])
            return True
        if op == "ask":
            self.asked = d["text"]
            self._keep(None)
            return False
        if op == "claude":
            self.out.handoff = d["text"]
            return False
        if op == "look":
            self.look = True
            return False
        if op == "confirm":
            if not await self.ui.confirm(safety.question("", "", d["text"])):
                self.out.note = DECLINED
                return False
            self.approved = True
            self._keep(line)
            return True
        ok, why = await a.h(a.desk.visible)
        if not ok:
            self.out.ok, self.out.note = False, tr("Остановился", "Stopped") + f": {why}"
            return False
        if op != "wait" and await a.h(hands.taken_over):
            self.out.ok, self.out.note = False, tr("Мышь у тебя, остановился", "You took the mouse, so I stopped")
            return False
        if not self.acted:
            self.acted, self.acted_at = True, time.monotonic()
            self.out.first_ms = (self.acted_at - self.t0) * 1000
        self.out.steps.append(line[:80])
        if not await getattr(self, "_" + op)(d):
            return False
        self.stale = self.stale or op not in ("wait", "type")
        if op != "wait":                                         # the pilot's pauses are guesses: when repeating, we wait for the screen itself
            self._keep(self._again(line, d))
        return True

    def _again(self, line: str, d: dict) -> str | None:
        """A click is remembered by its label: numbers and points will be different next time."""
        if d["op"] == "do":
            return d["text"]
        if d["op"] == "drag" or d["op"] == "type" and "\n" in d["text"]:
            return None
        if d["op"] in ("type", "open") and not RU:               # without quotes it would be an ordinary phrase (learn.STRICT)
            return f"{d['op']} “{d['text']}”"
        return line if d["op"] != "click" else by_name(self.pressed, d["btn"])

    shown = False                                                # the model has already seen the screenshot with the marks
    pressed = ""                                                 # the label of the element that was clicked last

    async def _allowed(self, question: str) -> bool:
        """Dangerous things only after a “yes”: ahead of time (the line confirm) or now. An empty question means there is nothing to ask about."""
        if not question:
            return True
        if self.approved:
            self.approved = False
            return True
        if await self.ui.confirm(question):
            return True
        self.out.note = DECLINED
        return False

    async def _risky(self, *labels: str) -> bool:
        """There may be two labels: what the model called the button and what it is really called."""
        label = next((x for x in labels if safety.risk_of(x)), "")
        return await self._allowed(safety.question(safety.risk_of(label), label) if label else "")

    async def _seen(self) -> list:
        """The elements of the window now. The numbers in self.els stay the same: the model names them by its own list."""
        return (await self.a.fresh(0.0))[1] if self.stale else self.els

    async def _under(self, x: float, y: float):
        """The element under the point: the smallest of those that cover it."""
        got = [e for e in await self._seen() if e.name and abs(e.x - x) <= e.w / 2 and abs(e.y - y) <= e.h / 2]
        return min(got, key=lambda e: e.w * e.h, default=None)

    async def _click(self, d: dict) -> bool:
        e = None
        if "n" in d:
            if not 1 <= d["n"] <= len(self.els):
                self.look = True
                return False
            e = self.els[d["n"] - 1]
            if not await self.a.ax.alive(e, self.win):          # the page has changed in the meantime
                self.look = True
                return False
        elif "x" not in d:
            e, _ = await self.a.locate(d["label"])
            if e is None:
                self.look = True
                return False
        x, y = (e.x, e.y) if e else (d["x"] * self.scale, d["y"] * self.scale)
        label, self.pressed = (e.name, e.name) if e else (d["label"], "")
        real = "" if e else getattr(await self._under(x, y), "name", "")
        if not label and not real:                              # nobody knows what is there, so nobody can warn about the danger
            self.look, self.hint = True, tr("Нажатие по точке без подписи не выполнено: пиши click X Y и точный текст кнопки или что это за место.",
                                            "The click at a point without a label was not made: write click X Y and the exact text of the button or what is there.")
            return False
        if not await self._risky(label, real):
            return False
        label = label or real
        self.ui.status(tr(f"Нажимаю «{label[:40]}»", f"Clicking “{label[:40]}”") if label else tr("Нажимаю", "Clicking"))
        await self.a._tap(x, y, d["btn"])
        self.field = label if e is None or e.field else ""
        self.typed = ""
        await asyncio.sleep(0.03)
        return True

    field = ""

    async def _type(self, d: dict) -> bool:
        f = next((e for e in self.els if e.focused and e.role == 40), None)
        if f or re.search(r"парол|password|passcode|passphrase|пин-?код|\bpin\b|cvv|cvc", self.field.lower()):
            self.ui.say(tr("Пароль введи, пожалуйста, сам.", "Please type the password yourself."))
            self.out.note = tr("Поле пароля", "Password field")
            return False
        app = self._app()
        if "\n" in d["text"] and safety.is_terminal(app):       # in a terminal, a new line is already Enter
            if not await self._allowed(safety.enter_risk(app, "", self.typed + d["text"], True) + "?"):
                return False
        if not self.field and not self.typed:
            await self.a.ensure_field()
        self.ui.status(tr("Печатаю", "Typing") + f": {d['text'][:40]}")
        await self.a.h(self.a.desk.hands.type, d["text"])
        self.typed += d["text"]
        return True

    def _app(self) -> str:
        return self.win["class"].lower() if self.win else ""

    async def _press_risk(self, keys: list[str], enter: bool, term: bool) -> str:
        """What to ask before these keys; empty: it is safe."""
        wipe = "shift" in keys and "Delete" in keys
        if not (enter or wipe or keys == ["space"]):
            return ""
        els = [] if self.field or term else await self._seen()
        at = next((e for e in els if e.focused), None)
        inside = bool(self.field or at and at.field)
        if wipe:                                                # in text this is “cut”, but among files it means deleting past the trash
            return "" if inside or term else tr("Удалить навсегда, без корзины?", "Delete it for good, without the trash?")
        if at and not at.field and (kind := safety.risk_of(at.name)):
            return safety.question(kind, at.name)               # the focus is on a button: Enter and space will press it
        if not enter:
            return ""
        blind = not inside and not (at and at.name) and (not els or bool(safety.CHATS.search(f"{self._app()} {self.win['title'] if self.win else ''}")))
        q = safety.enter_risk(self._app(), self.field or (at.name if at and at.field else ""), self.typed, term, blind)
        return q + "?" if q else ""

    async def _press(self, d: dict) -> bool:
        keys, term = d["keys"], safety.is_terminal(self._app())
        enter = "Return" in keys or term and "ctrl" in keys and keys[-1] in ("j", "m")      # in a terminal this is the same as Enter
        if not await self._allowed(await self._press_risk(keys, enter, term)):
            return False
        if enter:
            self.approved, self.typed = False, ""
        elif keys[-1] == "Tab":
            self.field = ""
        elif keys in (["ctrl", "l"], ["ctrl", "f"], ["ctrl", "k"]) and not term:
            self.field = "поиск"                                # the cursor has moved to the address bar or the search field
        self.ui.status(tr("Нажимаю ", "Pressing ") + "+".join(d["keys"]).replace("Return", "Enter"))
        await self.a.h(self.a.desk.hands.key, d["keys"])
        return True

    async def _scroll(self, d: dict) -> bool:
        self.ui.status(tr("Листаю", "Scrolling"))
        await self.a.do_scroll({k: v for k, v in d.items() if k != "op"})
        self.a.desk.hands.placed = None if self.a.desk.hands.placed is None else await self.a.h(self.a.desk.hands.cursor)
        return True

    async def _drag(self, d: dict) -> bool:
        self.ui.status(tr("Перетаскиваю", "Dragging"))
        hands, (x1, y1, x2, y2) = self.a.desk.hands, [v * self.scale for v in d["p"]]
        await self.a.h(hands.move, x1, y1)
        await self.a.h(hands.button, "left", True)
        try:
            for i in range(1, 13):
                await self.a.h(hands.move, x1 + (x2 - x1) * i / 12, y1 + (y2 - y1) * i / 12)
                await asyncio.sleep(0.012)
        finally:
            await self.a.h(hands.button, "left", False)
        return True

    async def _do(self, d: dict) -> bool:
        r = await self.ui.perform(d["text"])
        self.a.desk.hands.placed = None
        if not r.ok and not r.lost:
            self.out.note = r.note
        self.look = r.lost
        return r.ok

    async def _wait(self, d: dict) -> bool:
        await asyncio.sleep(d["ms"] / 1000)
        return True

    async def _open(self, d: dict) -> bool:
        t, s = self.a.names.find(d["text"])
        if not t or s < 0.7:
            self.look = True
            self.ui.status(tr(f"Не нашёл программу «{d['text'][:30]}»", f"I can’t find an app called “{d['text'][:30]}”"))
            return False
        self.ui.status(tr("Открываю ", "Opening ") + t.title)
        await self.a.run(Cmd("open", {"kind": t.kind, "id": t.id, "title": t.title}))
        self.a.desk.hands.placed = None
        return True

    async def _site(self, d: dict) -> bool:
        self.ui.status(tr("Открываю сайт ", "Opening the site ") + d["text"][:40])
        await self.a._url(first_hit(d["text"]))
        self.a.desk.hands.placed = None
        return True

    async def _url(self, d: dict) -> bool:
        u = d["text"].split()[0]
        if not re.match(r"https?://", u):
            if re.match(r"\w+:", u) and not re.match(r"[\w.-]+:\d+", u):
                return False                                    # we do not open file:, javascript: and the like
            u = "https://" + u
        self.ui.status(tr("Открываю ", "Opening ") + re.sub(r"https?://(www\.)?", "", u)[:40])
        await self.a._url(u)
        self.a.desk.hands.placed = None
        return True


__all__ = ["BROWSERS", "Outcome", "Task"]
