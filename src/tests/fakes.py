"""A fake screen, voice, models and terminals: the whole path of a phrase is tested in seconds, without sound and windows."""
import asyncio
import functools
import logging
import os
import sys
import time
import types

from PIL import Image

sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
from fake_claude import Desk  # noqa: E402

from vibedive import daemon, sessions, sketch  # noqa: E402
from vibedive import live as live_  # noqa: E402
from vibedive.act import Actor, Done  # noqa: E402
from vibedive.ax import El  # noqa: E402
from vibedive.grammar import Grammar  # noqa: E402
from vibedive.lang import tr  # noqa: E402
from vibedive.learn import Diary, Learned, Story  # noqa: E402
from vibedive.names import Names  # noqa: E402
from vibedive.task import Outcome, Task  # noqa: E402
from vibedive.teach import Teacher  # noqa: E402


def desktop_names(extra=None):
    """Parse real desktop entries without reading the runner's app directories."""
    from pathlib import Path
    from unittest.mock import patch
    files = sorted(str(p) for p in Path(__file__).with_name("apps").glob("*.desktop"))
    with patch("vibedive.names.glob.glob", return_value=files):
        return Names(extra, browser="firefox")


NAMES = desktop_names()
WRITE = El(14, 43, tr("Написать", "Compose"), 50, 50, 80, 30)


class Any_:
    """Accepts any calls and records them."""

    def __init__(self, log=None, **kw):
        self.log = [] if log is None else log
        self.__dict__.update(kw)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **kw: self.log.append((name, *a))


class Hands(Any_):
    placed, esc_at = None, 0.0
    def taken_over(self): return False
    def cursor(self): return 0, 0


class Desk_(Any_):
    def visible(self): return True, ""
    def active(self): return self.win
    def windows(self): return [self.win]


class Ax_:
    async def elements(self, w, *a): return self.els
    async def alive(self, e, w): return True
    def describe(self, els): return ""

    async def find(self, label, w, els):
        e = next((x for x in els if x.name == label), None)
        return e, 1.0 if e else 0.0


class Actor_(Actor):
    """Does not touch windows: records what was asked for."""

    async def run(self, c):
        if c.op == "click" and not (await self.locate(c.a["label"]))[0]:
            return Done(False, note=tr("Не вижу такой кнопки", "I can’t see such a button"))
        self.ran.append(c.say)
        return self.bad.get(c.op) or Done()


class Dialog_:
    def __init__(self, cwd):
        self.cwd, self.sent, self.busy, self.client, self.later, self.session, self.last_text, self.first_ms, self.t_sent = cwd, [], False, None, "", "", "", 1, 0
        self.project, self.label, self.intro = "", "", ""
    async def open(self, cwd="", resume=""): self.client, self.cwd, self.session = self, cwd or self.cwd, resume
    def rules(self): return tr("правила", "rules")
    async def close(self): self.client = None
    async def send(self, text): self.sent.append(text)
    async def interrupt(self): self.busy = False


class Lines(logging.Handler):
    """The log of the assistant while it is busy with one phrase."""

    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, r): self.lines.append(r.getMessage())


class Fake(daemon.Daemon):
    def __init__(self, tmp_path):
        super().__init__()
        self.loop, self.awake, self.free, self.hex = asyncio.get_running_loop(), True, True, None
        self.names, self.learned = NAMES, Learned(str(tmp_path / "skills"))
        self.grammar = Grammar(NAMES, self.learned)
        self.diary, self.teacher = Diary(str(tmp_path / "diary.jsonl")), Teacher(self)
        self.panel = Any_(ask=self._asked, state_now={})
        self.voice = Any_(speaking=False, pending=0, recent=[], last_answer="", enabled=True, stop=lambda: False, heard_self=lambda *a: False)
        self.hands = Hands()
        self.desk = Desk_(self.hands.log, hands=self.hands, win={"class": "brave-origin", "address": "0x1", "title": tr("Почта", "Mail")})
        self.actor = Actor_(self.desk, Ax_(), NAMES)
        self.actor.ran, self.actor.bad, self.actor.ax.els, self.actor.confirm = [], {}, [WRITE], self.confirm
        self.pilot, self.mic, self.ears = types.SimpleNamespace(proc=None), Any_(), Any_(u=None)
        self.decider = types.SimpleNamespace(on=True, ask=self._fast)
        self.dialog = self.talk = Dialog_(str(tmp_path))
        self.evo, self.common = Dialog_(str(tmp_path / "skills")), str(tmp_path)
        self.live = daemon.Live(self, self.desk, self.actor.h)
        self.answers, self.asked, self.options, self.verdicts, self.plans, self.tasks, self.mine = [], [], [], [], [], [], []

    async def _fast(self, text, labels=None, mine=()):
        self.mine = mine
        return self.verdicts.pop(0)

    def _asked(self, question="", detail="", options=None, hint=""):
        if question:
            self.asked.append(question)
            self.options = options or []
            self.loop.call_soon(self.give_answer, self.answers.pop(0) if self.answers else None)

    async def idle(self, seconds): return True

    async def hear(self, text, *answers):
        """Say a phrase and wait until everything is over. answers: what to reply to the questions."""
        self.answers, self.asked, self.actor.ran, self.speech_end = list(answers), [], [], time.monotonic()
        self.voice.log.clear()
        self.hands.log.clear()
        log, lines = logging.getLogger("vibedive"), Lines()
        level = log.level
        log.addHandler(lines)
        log.setLevel(logging.DEBUG)
        try:
            self.phrase(text)
            for _ in range(3000):
                await asyncio.sleep(0.002)
                if not self.job and not self.queue and not self.bg:
                    break
            else:
                raise AssertionError(tr("не закончилось за 6 секунд", "did not finish in 6 seconds"))
        finally:
            log.removeHandler(lines)
            log.setLevel(level)
        self.look(lines.lines)
        assert not self.answers, tr("спросила меньше, чем ожидалось", "asked less than expected")

    def look(self, lines):
        """Everything the person saw and heard and what was written to the log."""
        assert not [x for x in lines if tr("ошибка в задаче", "error in a task") in x]
        return [*lines, *map(str, self.panel.log), *map(str, self.voice.log), *self.asked, *self.options, *self.actor.ran, self.last.note if self.diary.items else ""]

    @property
    def said(self): return [x[1] for x in self.voice.log if x[0] == "say"]

    @property
    def last(self): return self.diary.items[-1]


def live(fn):
    def test(tmp_path, monkeypatch):
        monkeypatch.setenv("VIBEDIVE_CONFIG", str(tmp_path / "config.toml"))

        async def main():
            d = Fake(tmp_path)

            class Task_(Task):
                async def run(self, phrase, before=""):
                    d.tasks.append((phrase, before))
                    return d.plans.pop(0)
            monkeypatch.setattr(daemon, "Task", Task_)
            await fn(d)
        asyncio.run(main())
    test.__name__, test.__doc__ = fn.__name__, fn.__doc__
    return test


def utterance(**kw):
    return types.SimpleNamespace(**{"t0": time.monotonic(), "done": [], "prev": [], "settled": True, "need_ms": 0, "over": False, **kw})


# ── drawing and listening ─────────────────────────────────────────────────────
RED = {"type": "pen", "color": "red", "box": [10, 30, 90, 70], "to": [12, 32]}
BLUE = {"type": "arrow", "color": "blue", "box": [100, 100, 300, 200], "to": [300, 200]}


def shots():
    return Image.new("RGB", (1920, 1080), "white"), 1280.0


def drawing(fn):
    """Fake screenshots and a fake pilot: d.seen is what it was told and shown."""
    def test(tmp_path, monkeypatch):
        monkeypatch.setenv("VIBEDIVE_CONFIG", str(tmp_path / "config.toml"))
        monkeypatch.setattr(sketch, "SENT", str(tmp_path / "sent"))

        async def main():
            d = Fake(tmp_path)
            d.desk.grab, d.desk.shot, d.seen = shots, lambda *a: (b"", 1.0), []

            async def run(task, phrase, before=""):
                d.seen.append((phrase, task.sketch, await task.context(tr(f"Фраза: «{phrase}»", f"Phrase: “{phrase}”"))))
                return Outcome(steps=["click 1"])
            monkeypatch.setattr(Task, "run", run)
            await fn(d, monkeypatch)
        asyncio.run(main())
    test.__name__, test.__doc__ = fn.__name__, fn.__doc__
    return test


def draw(d, *marks, stroke=False):
    d.draw(True)
    d._panel_event({"t": "drawn", "marks": list(marks), "stroke": stroke})


def say(d, *texts, done=()):
    """Phrases the way hearing gives them: live text, a pause, the end."""
    for t in texts:
        u = types.SimpleNamespace(t0=0.0, last_voice=time.monotonic(), settled=True, need_ms=0, text=t)
        d.on_start(u)
        d.on_partial(u, t)
        assert d.on_settled(u, t) > 0
        u.done = list(done) or u.done
        d.on_final(u, t)


def end(d):
    """The second press; hearing reports that there is no new phrase."""
    d.ears.release = lambda: d.on_final(None, "")
    d.stt_ready.set()
    d.command("listen")


async def finish(d):
    for _ in range(2000):
        await asyncio.sleep(0.002)
        if not d.job and not d.queue and d.gathered is None and all(t.get_coro().__name__ == "_last_word" for t in d.bg):
            return


# ── terminals with Claude Code ────────────────────────────────────────────────
DEV = f"{sessions.ROOT}/dev"
OLD = "00000001-1111-4111-8111-111111111111"


def claude_desk(tmp_path, monkeypatch):
    monkeypatch.setattr(live_, "TICK", 0.01)
    monkeypatch.setattr(daemon, "OPENING", 0.5)
    s = Desk(tmp_path, monkeypatch)
    s.launched, s.trusted = [], True

    def launch(argv):
        """kitty --directory folder claude [--resume number]"""
        s.launched.append(argv[2:3] + argv[4:])
        if s.trusted:
            t = s.open("", argv[2], focus=0)
            if "--resume" in argv:
                t.publish(id=argv[-1])
    monkeypatch.setattr(daemon, "launch", launch)
    return s


def terminals(fn):
    """An assistant with fake terminals on its screen."""
    def test(tmp_path, monkeypatch, screen):
        async def body(d):
            d.hands.type_in, d.hands.tap_in, d.desk.focus = screen.type_in, screen.tap_in, screen.focus
            d.panel.state = lambda **kw: d.panel.state_now.update(kw)
            await fn(d, screen)
            await d.live.close()
        live(functools.wraps(fn)(body))(tmp_path, monkeypatch)
    test.__name__, test.__doc__ = fn.__name__, fn.__doc__
    return test


def tag(d): return d.panel.state_now.get("mode")


# ── lessons by voice ──────────────────────────────────────────────────────────
def called(G, text):
    """Which learned command will work and with which words."""
    p = G.parse(text)
    c = p.cmds[0] if p.cmds else None
    return (c.a["name"], c.a["slots"], c.a["exact"]) if c and c.op == "skill" and not p.rest else None


class Pupil:
    """An assistant without sound and a screen: carries out only what parsing understands and gives prepared answers."""

    def __init__(self, L, G, tmp_path):
        self.learned, self.grammar = L, G
        self.diary = Diary(str(tmp_path / "diary.jsonl"))
        self.cfg = {"learn": {"habits": True}}
        self.teacher = Teacher(self)
        self.answers, self.log_, self.ran = [], [], []

    def told(self, how, *did, **kw): pass
    def log(self, t): pass
    def veil(self, text): return text
    def phase(self, *a, **kw): pass
    def say(self, t, card=""): self.log_.append(t)
    async def inside(self, coro): return await coro
    async def idle(self, s): return True

    async def work(self, text):
        self.ran.append(text)
        return Done(self.grammar.understands(text))

    async def confirm(self, q, detail="", **kw):
        self.log_.append(q)
        return self.answers.pop(0)
    ask = confirm

    def hear(self, text, how="пилот", **kw):
        """A phrase said earlier."""
        e = Story(text, how, **kw)
        self.diary.add(e)
        return e

    def teach(self, text, *answers):
        self.answers, self.log_, self.ran = list(answers), [], []
        c, = self.grammar.parse(text).cmds
        assert c.op == "learn", c
        r = asyncio.run(self.teacher.lesson(c.a))
        assert not self.answers, tr("спросила меньше, чем ожидалось", "asked less than expected")
        return r
