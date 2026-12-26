"""Findings of the audit of 2026-12-23: the watchdog, a crashed pill, dangerous actions, the limit, the log, timers, long speech."""
import asyncio
import logging
import os
import stat
import sys
import time
import types

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fakes import NAMES, Fake, live  # noqa: E402

from vibedive import daemon, panel, pilot  # noqa: E402
from vibedive.act import Actor  # noqa: E402
from vibedive.ax import El  # noqa: E402
from vibedive.decide import Verdict  # noqa: E402
from vibedive.ears import MS, Ears, Utterance  # noqa: E402
from vibedive.grammar import Grammar  # noqa: E402
from vibedive.ru import fix_numbers  # noqa: E402
from vibedive.task import Outcome, Task  # noqa: E402

FOCUSED, EDIT = 1 << 12, 1 << 7
WIPE = El(1, 43, "Удалить навсегда", 100, 100, 80, 30)


def el(role, name, state=0):
    return El(1, role, name, 100, 100, 80, 30, state)


# ── dangerous actions ────────────────────────────────────────────────────────
class Screen:
    """A screen for Task: remembers what was pressed and what was asked."""

    def __init__(self, cls, els, title="", agree=False):
        self.did, self.asked, self.agree = [], [], agree
        me = self

        class Hands:
            placed = None
            def taken_over(self): return False
            def cursor(self): return 0, 0
            def type(self, t): me.did.append(t)
            def key(self, k, n=1): me.did.append("+".join(k))
        self.desk = types.SimpleNamespace(hands=Hands(), visible=lambda: (True, ""))
        self.ax, self.win, self.els = self, {"class": cls, "title": title, "address": "1"}, els
        self.task = Task(self, None, self)
        self.task.win, self.task.els = self.win, els

    async def alive(self, e, w): return True
    async def h(self, fn, *a): return fn(*a)
    async def fresh(self, age): return self.win, self.els
    async def ensure_field(self): pass
    async def _tap(self, x, y, b="left"): self.did.append("клик")
    def status(self, t): pass
    def say(self, t): pass

    async def confirm(self, q, *a, **kw):
        self.asked.append(q)
        return self.agree

    def run(self, *lines):
        async def go():
            for ln in lines:
                if not await self.task._line(ln):
                    return False
            return True
        return asyncio.run(go())


@pytest.mark.parametrize("cls,els,lines", [
    ("files", [WIPE], ["click 1"]),
    ("files", [WIPE], ["click 100 100"]),
    ("files", [WIPE], ["click 100 100 красная кнопка"]),
    ("files", [el(43, "Удалить навсегда", FOCUSED)], ["press enter"]),
    ("files", [el(43, "Удалить навсегда", FOCUSED)], ["press space"]),
    ("files", [], ["press shift+delete"]),
    ("kitty", [], ["type rm -rf x", "press enter"]),
    ("kitty", [], ["type rm -rf x\\n"]),
    ("kitty", [], ["type rm -rf x", "press ctrl+j"]),
    ("kitty", [], ["press up", "press enter"]),
    ("com.mitchellh.ghostty", [], ["type rm -rf x", "press enter"]),
    ("org.telegram.desktop", [el(79, "Сообщение", FOCUSED | EDIT)], ["type привет", "press enter"]),
    ("org.telegram.desktop", [], ["type привет", "press enter"]),
    ("org.telegram.desktop", [el(43, "Меню")], ["type привет", "press enter"]),
])
def test_dangerous_needs_yes(cls, els, lines):
    s = Screen(cls, els)
    assert not s.run(*lines) and len(s.asked) == 1 and len(s.did) == len(lines) - 1, (s.asked, s.did)
    s = Screen(cls, els, agree=True)
    assert s.run(*lines) and len(s.asked) == 1 and len(s.did) == len(lines)
    s = Screen(cls, els)                                    # the model asked in advance: do not ask a second time
    s.agree = True
    assert s.run("confirm Сделать это", *lines) and s.asked == ["Сделать это?"]


@pytest.mark.parametrize("cls,els,lines", [
    ("brave-origin", [el(79, "Поиск", FOCUSED | EDIT)], ["type котики", "press enter"]),
    ("brave-origin", [], ["press ctrl+l", "type example.com", "press enter"]),
    ("brave-origin", [], ["click 300 300 поле поиска", "type котики", "press enter"]),
    ("brave-origin", [el(79, "Имя", FOCUSED | EDIT)], ["type Дима", "press space", "press shift+delete"]),
    ("org.gnome.calculator", [el(43, "Равно")], ["type 2+2", "press enter"]),
    ("photocraft", [], ["click 500 300 холст", "press delete", "press ctrl+s"]),
    ("files", [el(43, "Открыть", FOCUSED)], ["press enter"]),
])
def test_ordinary_is_not_interrupted(cls, els, lines):
    s = Screen(cls, els)
    assert s.run(*lines) and not s.asked and len(s.did) == len(lines)


def test_nameless_point_is_explained():
    s = Screen("photocraft", [])
    assert not s.run("click 500 300") and s.task.look and "подписи" in s.task.hint and not s.did


def test_list_is_reread_after_actions():
    s = Screen("files", [])
    assert s.run("click 500 300 меню")
    s.els = [WIPE]                                          # a menu opened, and there is another button under the point now
    assert not s.run("click 100 100 пункт") and "Удалить навсегда" in s.asked[0]


# ── the watchdog and the pill ────────────────────────────────────────────────
def fast(monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(daemon.asyncio, "sleep", lambda s: real(0.001 if s == 1.5 else s))


@pytest.mark.parametrize("silent,locked,sleeps", [(1, True, True), (2, False, False), (99, False, True)])
def test_watch_survives_silence(tmp_path, monkeypatch, silent, locked, sleeps):
    """Hyprland did not answer: the watchdog is alive, falls asleep on a locked screen, and after a long silence falls asleep by itself."""
    monkeypatch.setenv("VIBEDIVE_CONFIG", str(tmp_path / "c.toml"))
    fast(monkeypatch)

    async def main():
        d, n = Fake(tmp_path), [0]

        def visible():
            n[0] += 1
            if n[0] <= silent:
                raise TimeoutError("timed out")
            return not locked, "экран заблокирован" if locked else ""
        d.desk.visible, d.mic = visible, None
        t = asyncio.create_task(d._watch())
        for _ in range(100):
            await asyncio.wait([t], timeout=0.005)
            if n[0] > 6 or not d.awake:
                break
        assert not t.done() and d.awake is not sleeps
        t.cancel()
    asyncio.run(main())


@live
async def test_watch_survives_any_error(d):
    w = types.SimpleNamespace(slept=0.0, warmed=0.0, worked=0.0, seen=True, misses=0, failed=False)
    d.panel.fell, d.panel.restart, sent = lambda: True, lambda: False, []
    real, daemon.subprocess.Popen = daemon.subprocess.Popen, lambda a, **kw: sent.append(a)
    d.mic = None
    try:
        await d._look_round(w)
        await d._look_round(w)
    finally:
        daemon.subprocess.Popen = real
    assert not d.awake and len(sent) == 1 and "Микрофон выключен" in sent[0][-1]


def test_panel_comes_back(monkeypatch):
    started = []

    class Proc:
        code = None
        def poll(self): return self.code
        def kill(self): self.code = -9

    def popen(*a, **kw):
        started.append(Proc())
        return started[-1]
    monkeypatch.setattr(panel.subprocess, "Popen", popen)
    monkeypatch.setattr(panel, "RUN", "/tmp")
    monkeypatch.setattr(panel, "open", lambda *a: __import__("io").StringIO(), raising=False)
    p = panel.Panel(None)
    assert not p.fell()                                     # the pill is turned off by the test settings
    p._launch("w")
    assert not p.fell()
    p.born -= 11
    assert p.fell()                                         # started but never got in touch
    for _ in range(3):
        started[-1].code = 1
        assert p.fell() and p.restart() and not p.fell()
    started[-1].code = 1
    assert not p.restart()


# ── the subscription limit ───────────────────────────────────────────────────
def test_limit_is_said_plainly(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBEDIVE_CONFIG", str(tmp_path / "c.toml"))

    async def main():
        d, p, notes = Fake(tmp_path), pilot.Pilot(), []

        async def start():
            raise RuntimeError("You've hit your 5-hour limit · resets 1:10am")

        async def context(self, *a):
            return "x", None
        p._start, d.pilot, d.verdicts = start, p, [Verdict("screen", .9, .9)]
        monkeypatch.setattr(Task, "context", context)
        monkeypatch.setattr(d, "note", lambda t, s="": notes.append(t))
        await d.hear("Создай новый проект в редакторе")
        assert d.said == [pilot.LIMIT] and not notes and not d.last.ok
    asyncio.run(main())


def test_failed_start_leaves_no_process(monkeypatch):
    async def main():
        p = pilot.Pilot(claude="sh")
        made = []
        real = asyncio.create_subprocess_exec

        async def spawn(*a, **kw):
            made.append(await real("sh", "-c", """echo '{"type":"result","is_error":true,"result":"limit"}'; exec sleep 30""", **kw))
            return made[0]
        monkeypatch.setattr(pilot.asyncio, "create_subprocess_exec", spawn)
        with pytest.raises(RuntimeError):
            await p._spawn()
        assert await asyncio.wait_for(made[0].wait(), 2) != 0
    asyncio.run(main())


# ── the log ──────────────────────────────────────────────────────────────────
@live
async def test_private_log_has_no_words(d):
    d.cfg["log_phrases"] = False
    got, h = [], logging.Handler()
    h.emit = lambda r: got.append(r.getMessage())
    daemon.log.addHandler(h)
    was = daemon.log.level
    daemon.log.setLevel(logging.DEBUG)
    try:
        d.verdicts, d.plans = [Verdict("screen", .9, .9)], [Outcome(steps=["type тайна"], note="тайна")]
        await d.hear("Разберись с моей анкетой про тайну")
        assert not d.plans
        await d.hear("Найди тайну в гугле")
        await d.hear("Когда я скажу тайна раз, открой ютуб", "да")
        d.command("text тайна")
        d.note("тайна")
        d.on_settled(types.SimpleNamespace(over=True, t0=0), "стоп")
    finally:
        daemon.log.removeHandler(h)
        daemon.log.setLevel(was)
    assert got and not [x for x in got if "тайн" in x.lower() or x.endswith("слову: стоп")], got


def test_log_stays_private_after_rotation(tmp_path):
    h = daemon.PrivateLog(str(tmp_path / "x.log"), maxBytes=2000, backupCount=1, encoding="utf-8")
    for _ in range(60):
        h.emit(logging.LogRecord("x", 20, "", 0, "слово " * 20, (), None))
    h.close()
    assert sorted(os.listdir(tmp_path)) == ["x.log", "x.log.1"]
    assert all(stat.S_IMODE(os.stat(tmp_path / f).st_mode) == 0o600 for f in os.listdir(tmp_path))


# ── new commands ─────────────────────────────────────────────────────────────
G = Grammar(NAMES)


@pytest.mark.parametrize("said,op,a", [
    ("Стол д2", "ws", {"do": "n", "n": 2}), ("Сто д2.", "ws", {"do": "n", "n": 2}), ("Сто два", "ws", {"do": "n", "n": 2}),
    ("Отмени таймер", "timer", {"do": "cancel", "all": False}), ("Удали все напоминания", "timer", {"do": "cancel", "all": True}),
    ("Сколько осталось до таймера", "timer", {"do": "left"}), ("Сколько ещё времени на таймере", "timer", {"do": "left"}),
    ("Перенеси окно на второй стол", "win", {"do": "move", "to": 2}),
])
def test_new_phrases(said, op, a):
    p = G.parse(fix_numbers(said))
    assert [(c.op, c.a) for c in p.cmds] == [(op, a)] and not p.rest


@pytest.mark.parametrize("said,to", [("Перенеси терминал на этот стол", "here"), ("Перенеси окно терминал сюда", "here"), ("Перемести терминал на третий стол", 3), ("Перенеси терминал на новый стол", "new")])
def test_move_named_window(said, to):
    c = G.parse(said).cmds[0]
    assert (c.op, c.a["to"], c.a["id"]) == ("win", to, "kitty")


@pytest.mark.parametrize("said", ["Отправь отчёт на этот стол", "Перенеси файл в этот стол", "Модель т3", "Сто двадцать"])
def test_not_a_move(said):
    assert not any(c.op in ("win", "ws") for c in G.parse(fix_numbers(said)).cmds)


def test_long_talk_is_parsed_fast():
    w = "когда я скажу рабочий режим то открой телеграм и ютуб и сделай громкость сорок и перенеси окно ".split() * 10
    t = time.perf_counter()
    G.parse(" ".join(w))
    assert time.perf_counter() - t < 1.5
    c = G.parse("Когда я скажу рабочий режим, открой телеграм и ютуб и сделай громкость сорок").cmds[0]
    assert c.op == "learn" and c.a["say"] == "рабочий режим"


def test_timers():
    async def main():
        rang = []
        a = Actor(types.SimpleNamespace(), None, NAMES, on_timer=rang.append)

        async def h(*x): pass
        a.h = h
        assert "нет" in (await a.do_timer({"do": "cancel"})).say
        await a.do_timer({"s": 300, "text": ""})
        assert (await a.do_timer({"do": "left"})).say in ("5 минут", "4 минуты 59 секунд")
        await a.do_timer({"s": 3600, "text": "позвонить маме"})
        assert (await a.do_timer({"do": "left"})).say.count(": ") == 2
        assert (await a.do_timer({"do": "cancel"})).say == "Отменено: напоминание «позвонить маме»"
        assert (await a.do_timer({"do": "cancel", "all": True})).say == "Отменено: таймер на 5 минут" and not a.timers
        a._clock = lambda now=[0.0]: now.__setitem__(0, now[0] + 100) or now[0]      # the laptop was asleep: the clock jumped ahead
        await a.do_timer({"s": 60, "text": "чай"})
        await asyncio.sleep(0.05)
        assert rang == ["чай"]
    asyncio.run(main())


# ── long speech ──────────────────────────────────────────────────────────────
def test_long_speech_is_read_in_parts():
    u = Utterance(1, 0.0, [np.zeros(512, np.float32)] * 250, text="Я хочу новый проект.", text_len=250, pause=20, clean=True)
    u.freeze()
    assert u.cut == 248 and u.whole("для расходов.") == "Я хочу новый проект для расходов." and u.whole("Он простой.") == "Я хочу новый проект. Он простой."
    assert u.whole("") == "Я хочу новый проект."
    word = Utterance(3, 0.0, [], text="Я хочу новый про", text_len=250, pause=5, clean=True)
    word.freeze()
    assert not word.cut                                     # silence inside a word is not a pause
    u.text, u.text_len = u.whole("для расходов."), 300
    u.freeze()
    assert u.cut == 248                                     # the new piece is still short
    short = Utterance(2, 0.0, [np.zeros(512, np.float32)] * 60, text="Открой ютуб", text_len=60, pause=20, clean=True)
    short.freeze()
    assert not short.cut and short.whole("Открой ютуб и почту") == "Открой ютуб и почту"


@pytest.mark.parametrize("slow", [0.002, 0.05])             # 0.05: it finishes reading while the human is already speaking on
def test_each_decode_is_short(slow):
    sizes = []

    def stt(pcm):
        sizes.append(len(pcm) * MS // 512)
        time.sleep(slow)
        return "слово"

    class Cb:
        final = ""
        def __getattr__(self, n): return lambda *a: None
        def on_settled(self, u, t): return 700
        def on_final(self, u, t): self.final = t

    async def main():
        cb = Cb()
        e, at = Ears(stt, cb), 1000.0
        for part in range(8):                               # eight times 4 s of speech with a pause of a third of a second
            for i in range(135 if part < 7 else 170):
                loud = i < 125
                at += MS / 1000
                e.feed(np.full(512, 0.1 if loud else 0.001, np.float32), loud, 0.1 if loud else 0.001, at)
                await asyncio.sleep(0.0005 if loud else 0.004)
        assert cb.final and cb.final.split().count("слово") >= 3 and max(sizes) < 14000, (cb.final, max(sizes))
    asyncio.run(main())
