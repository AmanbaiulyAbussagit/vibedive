"""The whole assistant: listens, understands, acts, answers.

How decisions are made (from quick to clever):
1. parsing commands: 1–2 ms, no network; the safe parts of a phrase are carried out while the person is still talking;
2. gemini-decision-2: free-form phrases and “was that meant for me at all?” (only the text of the phrase is sent);
3. the pilot: a Claude session that sees the screen; it starts thinking without waiting for step 2;
4. “Claude”: a conversation with full Claude Code for bigger jobs.
Learned commands (learn.py, teach.py) are parsed at the first step, like the built-in ones.
"""

from __future__ import annotations

import asyncio
import contextvars
import ctypes
import json
import logging
import logging.handlers
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import types

from . import level, sessions
from .act import BROWSERS, Actor, Done
from .ax import Ax
from .config import ROOT, RUN, STATE, load
from .decide import Decider, load_key, pick_labels
from .desk import Desk, hj, hypr, launch, lua
from .dialog import Dialog
from .ears import Ears, Mic, Stt
from .grammar import STARTS, Cmd, Grammar, after_stop, choice, hanging, is_stop, play_query, yesno
from .lang import norm, pack, tokens, tr
from .learn import STOPPED, Diary, Learned, Story
from .live import Live, Lost, brief
from .names import Names
from .panel import Panel
from .pilot import FAULTS, STRIP_ENV, Pilot, keep_key
from .sketch import Sketch
from .task import Task, by_name
from .teach import HERE, Teacher
from .voice import Voice

log = logging.getLogger("vibedive")
T = pack("talk")
QUICK = {"vol", "media", "bright"}                       # can be done without disturbing the current task
DESK = QUICK | {"open", "win", "window", "ws", "tab", "scroll"}      # unmistakable commands to the desktop: in a conversation with Claude they go past it
STORY: contextvars.ContextVar[Story | None] = contextvars.ContextVar("story", default=None)      # the phrase that is being carried out now
DEPTH = contextvars.ContextVar("depth", default=0)       # above zero: this is a step inside a learned command or a lesson
HEARD: contextvars.ContextVar[list | None] = contextvars.ContextVar("heard", default=None)       # Claude is trying a phrase: the answer goes here, not aloud
OPENING = 15.0                                           # how long to wait for Claude Code to start in a new window, s
BUSY = tr("Клод ещё занят прошлой просьбой. Подожди ответа или скажи «стоп».", "Claude is still busy with the last request. Wait for the answer or say “stop”.")
TAKEN = tr("Клод занят другой просьбой", "Claude is busy with another request")
STOPPED_NOW = tr("Остановлено", "Stopped")
FRAME = 0.05                                               # enough for the pill to redraw and for Hyprland to show it
WAIT_MARK = 8.0                                            # how long to wait for a mark when the person speaks first and draws afterwards
GATHER_LIMIT = 600                                         # “listen without acting”: after how many seconds of silence to go to sleep after all
# Keys that work while the assistant is awake, when tapped on their own: 105 is right Ctrl, 108 is right Alt.
# A bind on such a key would also fire after Ctrl+C and stay silent while Alt+Space is held, so we listen to events; ms is the time of the press.
KEYS = {105: "mark", 108: "listen"}
KEYS_OFF = "if vibediveKeys then vibediveKeys:remove(); vibediveKeys = nil end"
KEYS_ON = KEYS_OFF + """; local key, at; local run = { RUN }; vibediveKeys = hl.on("input.keyboard.key", function(code, ms, down)
if run[code] and down == 1 then key, at = code, ms elseif code == key and ms - at < 400 then key = nil; hl.exec_cmd(run[code]) else key = nil end end)""".replace("\n", " ")


def bare_call(text: str) -> str:
    """“Claude, take a look” → “take a look”."""
    return T.NAME.sub("", text) or text


class Daemon:
    def __init__(self):
        self.cfg = load()
        self.loop: asyncio.AbstractEventLoop = None
        self.awake = False
        self.claude_mode = False
        self.free = False                 # hands are free: listening without holding the key
        self.pressed_at = 0.0
        self.turn = 0                     # grows with every press of the key
        self.woke_by_press = False
        self.ears: Ears | None = None
        self.mic: Mic | None = None
        self.mic_q: asyncio.Queue = asyncio.Queue()
        self.job: asyncio.Task | None = None
        self.job_text = ""
        self.job_acted = False
        self.queue: list[str] = []
        self.answer: asyncio.Future | None = None        # waiting for the answer to a question
        self.asked_at = 0.0
        self.answered: tuple[float, bool | None] = (0.0, None)      # when the last answer was given and what it was
        self.early: list[asyncio.Task] = []              # what was started while the person was still talking
        self.hushed = False                              # interrupted: do not say the rest of this answer
        self.through_at = 0.0                            # when we last clicked through the pill
        self.fillers = list(T.FILLERS)
        self.opening: asyncio.Task | None = None         # connecting to Claude Code
        self.spec: dict | None = None                    # the pilot's head start on a phrase that is not finished yet
        self.hex = shutil.which("hex")                   # dictation: while it is recording, the assistant does not listen
        self.oom: str | None = None                      # the place in the queue to be closed when memory runs out, as it was at the start
        self.spared = True
        self.last_used = self.used_before = time.monotonic()      # when the assistant was last spoken to
        self.last_cmd: Cmd | None = None
        self.last_final = (0.0, "")
        self.story: Story | None = None                  # the phrase we are carrying out or carried out last
        self.prev: Story | None = None                   # and the one before it
        self.again = False                               # start again after quitting
        self.bad_file = ""                               # an error in the file of learned commands that has already been reported
        self.level_at = 0.0                              # do not touch the microphone level before this moment
        self.let_go = 0.0                                # when the key was released, if speech recognition had not loaded yet
        self.early_mic = self._early_mic()
        self.speech_end = 0.0
        self.esc_at = 0.0
        self.drawing = False                             # drawing is on: the person is circling places on the screen
        self.drawn: list[dict] = []                      # marks that nothing has been said about yet
        self.stroke = False                              # the line is still being drawn
        self.sketch: Sketch | None = None                # marks of the phrase we are carrying out
        self.gathered: list[str] | None = None           # “listen without acting”: what has been said so far; None: the mode is off
        self.gathered_done: list = []                    # which part of it was done on the fly before the mode was turned on
        self.closing = False                             # the mode is being turned off: hear out the last word
        self.quit = asyncio.Event()
        self.clear_line: asyncio.TimerHandle | None = None
        self.bg: set[asyncio.Task] = set()
        self.echo = None
        self.stt_ready = asyncio.Event()
        self.card_text = ""
        self.card_read = 0                               # how much of the card has been read aloud

    @staticmethod
    def _early_mic():
        """bin/vibedive began recording before us, the sound comes through stdin. Take it, so that child programs do not get it."""
        if not os.environ.pop("VIBEDIVE_EARLY", ""):
            return None
        f, null = os.fdopen(os.dup(0), "rb", 0), os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.close(null)
        try:
            with open(os.path.join(RUN, "mic")) as p:
                return f, int(p.read())
        except (OSError, ValueError):
            return None

    # ── start ───────────────────────────────────────────────────────────────
    def go(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self.bg.add(t)
        t.add_done_callback(self._bg_done)
        return t

    def _bg_done(self, t: asyncio.Task) -> None:
        self.bg.discard(t)
        if not t.cancelled() and t.exception():
            log.error(tr("ошибка в фоне", "background error"), exc_info=t.exception())

    async def main(self, first: str) -> None:
        self.loop = asyncio.get_running_loop()
        self.t0 = time.monotonic() - (time.clock_gettime(time.CLOCK_BOOTTIME) - _born())
        os.makedirs(RUN, mode=0o700, exist_ok=True)
        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            self.loop.add_signal_handler(s, self._terminated)
        self._control()
        self._spare(False)
        t0 = time.monotonic()
        self.panel = Panel(self._panel_event)
        await self.panel.start()
        self.names = Names(self.cfg["names"], self.cfg["browser"])
        self.learned = Learned(self.cfg["skills"])
        self.grammar = Grammar(self.names, self.learned)
        self._reread()
        self.diary = Diary(os.path.join(STATE, tr("diary.jsonl", "diary-en.jsonl")), self.cfg["log_phrases"])
        self.teacher = Teacher(self)
        self.desk = Desk([os.path.expanduser(self.cfg["browser"])] if self.cfg["browser"] else None)
        self.desk.hands.uncover = self._uncover
        self.ax = Ax()
        self.actor = Actor(self.desk, self.ax, self.names, on_click=self.panel.ring, on_timer=self._timer_rang)
        self.actor.confirm = self.confirm
        v = self.cfg["voice"]
        self.voice = Voice(self.cfg["speaker_cmd"] or ["pw-play", "--raw", "--rate", "{rate}", "--channels", "1", "--format", "s16", "--latency", "30ms", "-"],
                           v["name"], v["speed"], v["enabled"], on_state=lambda s: self.loop.call_soon_threadsafe(self._voice_state, s),
                           on_piece=lambda t: self.loop.call_soon_threadsafe(self._voice_piece, t))
        p = self.cfg["pilot"]
        self.pilot = Pilot(p["model"], p["effort"], web=p["web"], extra=self.learned.for_pilot)
        self.decider = Decider(load_key(self.cfg["gemini"]["keys"]) if self.cfg["gemini"]["enabled"] else "")
        c = self.cfg["claude"]
        about = {"model": c["model"], "mode": c["mode"], "effort": c["effort"], "gender": "женском" if v["name"] in ("", "irina") else "мужском"}
        self.dialog = self.talk = Dialog(self, self, **about)
        if c["folder"]:
            self.talk.cwd = os.path.expanduser(c["folder"])
        self.common = self.talk.cwd                        # where Claude works until a project is chosen
        self.evo = Dialog(self, self, **about, extra=self.teacher.task(), more=self.teacher.tools, dirs=[os.path.dirname(self.learned.dir)])      # evolution mode
        self.evo.cwd = self.learned.dir
        self.live = Live(self, self.desk, self.actor.h, c["read"])      # a session that is open in a terminal
        self.go(self._load_ears(t0))
        self.go(self._warm())
        self.go(self._watch())
        self.command(first)
        await self.quit.wait()
        for t in (await asyncio.wait([asyncio.create_task(self.shutdown())], timeout=8))[0]:      # a stuck closing does not hold up the exit
            t.result()

    async def _load_ears(self, t0: float) -> None:
        stt = await self.loop.run_in_executor(None, Stt, self.cfg["listen"]["threads"])
        ctypes.CDLL("libc.so.6").malloc_trim(0)            # about 90 MB is freed after the model is read
        self.ears = Ears(stt, self)
        if self.pressed_at or self.let_go:                 # the key was held while everything was loading, or has already been released
            self.ears.hold()
            if self.let_go:
                self.ears.release(self.let_go)
        self.stt_ready.set()
        log.info(tr("слух готов через %.1f с", "hearing is ready after %.1f s"), time.monotonic() - t0)
        while True:                                        # everything said during loading is already in the queue
            it = await self.mic_q.get()
            if it is None:
                if self.awake and self.mic and self.mic.error:
                    self.note(tr("Микрофон недоступен", "The microphone isn’t available") + f": {self.mic.error[:80]}", "error")
                continue
            self.ears.feed(*it, more=not self.mic_q.empty())

    async def _warm(self) -> None:
        """The heavy things come after hearing, one by one, so as not to slow down the first command."""
        await self.stt_ready.wait()
        await asyncio.gather(self.ax.connect(), self.decider.warm())
        await self.loop.run_in_executor(None, self.voice.load)
        try:
            await self.pilot.start()
            log.info(tr("пилот готов", "pilot is ready"))
        except Exception as e:
            log.warning(tr("пилот не запустился: %r", "pilot did not start: %r"), e)

    async def _watch(self) -> None:
        """Sleep after silence, unloading from memory, a locked screen."""
        w = types.SimpleNamespace(slept=0.0, warmed=time.monotonic(), worked=time.monotonic(), seen=True, misses=0, failed=False)
        while True:
            await asyncio.sleep(1.5)
            try:
                await self._look_round(w)
                w.failed = False
            except Exception:                                  # the watchdog must not die: without it the microphone would never turn off
                if not w.failed:
                    log.exception(tr("сторож споткнулся", "the watchdog stumbled"))
                w.failed = True

    async def _visible(self, w) -> tuple[bool, str]:
        """Can the screen be seen. Hyprland sometimes does not answer in time: once is fine, but if it goes on, it is better to go to sleep than to listen blindly."""
        try:
            got = await self.actor.h(self.desk.visible)
        except (OSError, RuntimeError) as e:
            w.misses += 1
            if w.misses == 1:
                log.warning(tr("Hyprland не ответил: %r", "Hyprland did not answer: %r"), e)
            return (w.seen, "") if w.misses < 4 else (False, tr("Hyprland не отвечает", "Hyprland isn’t responding"))
        w.misses = 0
        return got

    async def _look_round(self, w) -> None:
        now = time.monotonic()
        busy = bool(self.job) or self.voice.speaking or self.dialog.busy or self.answer is not None
        if busy:
            w.worked = now
        self._spare(self.dialog.busy)
        was, (w.seen, why) = w.seen, await self._visible(w)
        if not w.seen:                                       # the person has left: do not listen, do not talk, do not touch the screen
            if was or self.awake:
                log.info(tr("засыпаю: %s", "going to sleep: %s"), why)
                self.hushed = True
                self.voice.stop()
                self._cancel_job()
                self.sleep()
            elif not busy and not self.actor.timers:       # Claude, if busy, will finish; then the laptop will be able to sleep
                log.info(tr("выгружаюсь: %s", "closing: %s"), why)
                self.quit.set()
            return
        if self.awake and self.panel.fell():
            self._raise_panel()
        if self.awake:
            w.slept = 0.0
            limit = self.cfg["listen"]["sleep_after_claude" if self.claude_mode else "sleep_after"] if self.gathered is None else GATHER_LIMIT
            self.panel.hold(now - self.last_used < limit or self.voice.speaking)
            over = now - max(self.last_used, w.worked - 5) - limit      # we do not fall asleep in the middle of a phrase, but we do not listen to the TV until morning either
            if (self.free or self.drawing or self.gathered is not None) and over > (20 if self.ears and self.ears.u else 0):
                self.sleep()
            if now - w.warmed > 45 and self.decider.on:    # keep the connection to Gemini warm
                w.warmed = now
                self.go(self.decider.warm())
        elif not busy and not self.actor.timers:
            w.slept = w.slept or now
            if now - w.slept > self.cfg["listen"]["exit_after"]:
                log.info(tr("долго без дела — выгружаюсь", "idle for a long time — closing"))
                self.quit.set()

    def _raise_panel(self) -> None:
        """The pill has crashed. We must not listen without it: the person cannot see that the microphone is on."""
        if self.panel.restart():
            log.warning(tr("плашка упала, запускаю снова", "the pill crashed, starting it again"))
            return
        log.error(tr("плашка не держится, засыпаю", "the pill keeps crashing, going to sleep"))
        subprocess.Popen(["notify-send", "-a", "VibeDive", tr("Плашка VibeDive не запускается", "The VibeDive pill won’t start"), tr("Микрофон выключен. Подробности: vibedive log", "The microphone is off. Details: vibedive log")])
        self._cancel_job()
        self.sleep()

    def _uncover(self, x: float, y: float) -> bool:
        """From the hands thread: the point is under the pill, so let the mouse through it for a moment. True: it had to be moved out of the way."""
        if not self.panel.covers(x, y):
            return False
        first = time.monotonic() - self.through_at > 0.45
        self.through_at = time.monotonic()
        self.loop.call_soon_threadsafe(self.panel.through)
        if first:
            time.sleep(0.05)                               # the pill redraws in one or two frames
        return first

    def _terminated(self) -> None:
        """We are asked to close. If that is because memory is running out (earlyoom), say so: otherwise the pill would just vanish."""
        try:
            with open("/proc/meminfo") as f:
                mem = {k: int(v.split()[0]) for k, v in (ln.split(":", 1) for ln in f)}
            if mem["MemAvailable"] < mem["MemTotal"] * 0.15:
                subprocess.Popen(["notify-send", "-a", "VibeDive", tr("VibeDive закрылся: мало памяти", "VibeDive closed: low on memory"), tr("Alt+Пробел запустит его снова", "Alt+Space starts it again")])
        except (OSError, KeyError, ValueError):
            pass
        self.quit.set()

    def _spare(self, on: bool) -> None:
        """If memory runs out, let the assistant be closed rather than the browser. While Claude is working it is the other way round."""
        path = "/proc/self/oom_score_adj"
        try:
            if self.oom is None:
                with open(path) as f:
                    self.oom = f.read().strip()
                self.spared = True
            if on != self.spared:
                with open(path, "w") as f:
                    f.write(self.oom if on else "800")
                self.spared = on
        except OSError:
            pass

    async def shutdown(self) -> None:
        self.give_answer(None)                             # an open question must not hold up the exit
        self._mic_off()
        self._esc_bind(False)
        self.voice.stop()
        self.desk.hands.release_all()
        for t in [*self.bg, *self.actor.timers, *([self.job] if self.job else [])]:
            t.cancel()
        await asyncio.wait([asyncio.create_task(c) for c in (self.talk.close(), self.evo.close(), self.live.close(), self.pilot.stop(), self.decider.close())], timeout=4)
        await self.ax.restore()
        if self.echo:
            self.echo.stop()
        self.panel.stop()

    # ── control: the key, the terminal, the pill ────────────────────────────────
    def _control(self) -> None:
        path = os.path.join(RUN, "ctl")
        if not os.path.exists(path):                       # usually bin/vibedive has already created the channel
            os.mkfifo(path, 0o600)
        self.ctl_fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        open(os.path.join(RUN, "ready"), "w").close()
        buf = b""

        def ready():
            nonlocal buf
            try:
                buf += os.read(self.ctl_fd, 65536)
            except BlockingIOError:
                return
            *lines, buf = buf.split(b"\n")
            for ln in lines:
                self.command(ln.decode(errors="replace").strip())
        self.loop.add_reader(self.ctl_fd, ready)

    def command(self, line: str) -> None:
        cmd, _, arg = line.partition(" ")
        if cmd != "esc":
            log.debug(tr("управление: %s", "control: %s"), f"text {self.veil(arg)}" if cmd == "text" else line)
        if self.quit.is_set() and cmd in ("press", "start", "toggle", "claude"):      # called while closing: it will start again
            self.again = True
        elif cmd == "press":
            self.pressed_at, self.let_go = time.monotonic(), 0.0
            self.woke_by_press = not self.awake
            self.wake(free=self.free)
            if self.voice.stop():
                self.phase("hear")
            self.go(self._hold())
        elif cmd == "release":
            self._release()
        elif cmd == "toggle":
            self.sleep() if self.awake else self.wake(free=True)
        elif cmd == "start":
            self.wake(free=True)
        elif cmd == "claude":
            self.wake(free=True)
            self.claude_on()
        elif cmd == "esc":
            now = time.monotonic()
            if now - self.desk.hands.esc_at < 0.2:         # this is the assistant's own Escape
                return
            if self.drawing:
                self.draw(False)
                return
            if now - self.esc_at < 0.5:
                self.esc_at = 0.0
                if not self.stop_all():
                    self.sleep()
            else:
                self.esc_at = now
        elif cmd == "mark":
            if self.awake:                                 # when the assistant is asleep, right Ctrl is an ordinary key
                self.draw(not self.drawing)
        elif cmd == "listen":
            if self.awake:
                self.gather()
        elif cmd == "stop":
            self.stop_all()
        elif cmd == "sleep":
            self.sleep()
        elif cmd in ("quit", "restart"):
            self.again = cmd == "restart" and self.awake      # if it was asleep, it must not turn the microphone on after a restart
            self.quit.set()
        elif cmd == "text" and arg:                        # a phrase as text, as if it had been said
            self.wake(free=self.free)
            self.speech_end = time.monotonic()
            if self.answer is not None and not self._lesson_instead(arg):
                self.give_answer(arg)
            else:
                self.phrase(arg)

    async def _hold(self) -> None:
        await self.stt_ready.wait()
        if self.pressed_at and not self.ears.held:
            self.ears.hold()

    def _release(self) -> None:
        held, self.pressed_at = time.monotonic() - self.pressed_at if self.pressed_at else 0, 0.0
        log.info(tr("клавиша: %s", "key: %s"), tr(f"держали {held:.1f} с", f"held for {held:.1f} s") if held >= 0.3 else tr("коротко", "tapped"))
        if held < 0.3:                                     # a short press: turn on or off
            if self.ears:
                self.ears.held = False
                self.ears.release_at = 0.0
            if self.woke_by_press or not self.free:
                self.free = True
                self.phase("idle", "")
            else:
                self.sleep()
        elif self.ears:
            self.ears.release()
        elif not self.free:
            self.let_go = time.monotonic()                 # speech recognition is still loading: it will read the rest when ready

    def _panel_event(self, m: dict) -> None:
        if m.get("t") == "pill":
            if not self.stop_all():
                self.sleep()
        elif m.get("t") == "answer":
            self.give_answer(m.get("text", ""))
        elif m.get("t") == "drawn" and self.drawing:
            self.drawn, self.stroke, self.last_used = m["marks"], m["stroke"], time.monotonic()

    # ── listen without acting ─────────────────────────────────────────────────
    def gather(self) -> None:
        """Right Alt: gather what is said, however many pauses there are. A second press carries everything out as one request.
        The assistant's voice is not cut off: the mode is also there to collect your thoughts while it finishes talking."""
        if self.gathered is None:
            log.info(tr("слушаю, не выполняя", "listening without acting"))
            self.wake(free=self.free)                      # after a phrase with the key held, the microphone is already off
            self._drop_spec()
            self.gathered, self.gathered_done, self.closing = [], [], False
            self.tag()
            self._show_gathered()
        elif not self.closing:
            self.closing = True
            self.go(self._last_word())

    async def _last_word(self) -> None:
        await self.stt_ready.wait()
        if self.mic is None:                               # there is nothing to listen with
            self._gathered_all()
        elif not self.pressed_at:
            self.ears.release()                            # will finish the phrase or report that there is none: on_final
            was = self.gathered
            await asyncio.sleep(5)
            if self.closing and self.gathered is was:      # the microphone has gone silent and the phrase will never end
                self._gathered_all()

    def _show_gathered(self, more: str = "") -> None:
        text = " ".join([*self.gathered, more]).strip()
        self.phase("hear", text or tr("Говори, закончишь — правый Alt", "Speak, press right Alt when you’re done"), dim=not text)

    def _gathered_all(self) -> None:
        """The mode has been turned off: now carry it out."""
        text, done = " ".join(self.gathered), self.gathered_done
        self._forget_gathered()
        if not text:
            self.phase("idle", "")
        elif self.answer is not None:
            self.give_answer(text)
        else:
            self.phrase(text, done)
        self._after_ptt()

    def _forget_gathered(self) -> None:
        self.gathered, self.gathered_done, self.closing = None, [], False
        self.tag()

    # ── drawing ─────────────────────────────────────────────────────────────
    def draw(self, on: bool) -> None:
        if on == self.drawing:
            return
        log.info(tr("разметка: %s", "drawing: %s"), tr("включена", "on") if on else tr("выключена", "off"))
        self.drawing, self.drawn, self.stroke = on, [], False
        self.last_used = time.monotonic()
        self.turn += 1                                     # the pill does not go out after the last phrase while the person is drawing
        if on:
            self._drop_spec()
        self.panel.draw(on)
        if not on:
            self._after_ptt()

    def _points(self, p) -> bool:
        """Is the phrase about the marks? Sound and brightness never are, and commands to the desktop (“workspace two”) only while nothing is circled."""
        if not self.drawing or p.closed and p.cmds and all(c.op in QUICK for c in p.cmds):
            return False
        if len(p.cmds) == 1 and p.cmds[0].op in ("claude", "evo", "session") and not p.cmds[0].a["text"]:
            return False                                   # Claude or a session was called, and the request is still to come
        return bool(self.drawn) or self.stroke or not self._for_desk(p)

    async def _take_sketch(self) -> Sketch | None:
        """Take the screen with the marks and remove them. If the person spoke before drawing, wait for the line."""
        end = time.monotonic() + WAIT_MARK
        if not self.drawn:
            self.phase("idle", tr("Обведи место", "Circle the place"), dim=True)
        while self.drawing and (self.stroke or not self.drawn) and (self.stroke or time.monotonic() < end):
            await asyncio.sleep(0.03)
        marks = self.drawn
        if not self.drawing or not marks:
            self.draw(False)
            return None
        try:
            self.panel.draw(True, bare=True)
            await asyncio.sleep(FRAME)
            marked, logical = await self.actor.h(self.desk.grab)
            self.draw(False)
            await asyncio.sleep(FRAME)
            clean, _ = await self.actor.h(self.desk.grab)
        except BaseException:                              # the same thought is being continued, or the screenshot failed: the marks are still needed
            if self.drawing:
                self.panel.draw(True)
            raise
        return await self.loop.run_in_executor(None, Sketch, marks, marked, clean, logical)

    async def _pointed(self, text: str, sketch: Sketch | None = None) -> Done:
        """A phrase about what is circled. Parsing and the quick model cannot understand it: only Claude sees the marks."""
        sketch = self.sketch = sketch or await self._take_sketch()
        if sketch is None:                                 # nothing was circled after all
            return await self._work(text, [], None)
        log.info(tr("пометок: %d", "marks: %d"), len(sketch.marks))
        c = next(iter(self.grammar.parse(text).cmds), None)
        if self.claude_mode or c and c.op in ("claude", "evo", "session"):
            self.told("Клод")
            if not self.claude_mode or c and c.op in ("evo", "session"):
                if c.op == "session":
                    r = await self.join({**c.a, "text": ""})
                    if r.lost or not self.claude_mode:
                        return r
                elif not self.claude_on(quiet=True, evo=c.op == "evo"):
                    return Done(False, note=TAKEN)
                text = c.a["text"] or text
            await self.to_claude(bare_call(text), sketch)
            return Done()
        self.phase("think", text, dim=True)
        task = Task(self.actor, self.pilot, self, self.cfg["pilot"]["image"], sketch=sketch)
        return await self._piloted(task, self.go(self._quiet(task.run(text))), False, self.speech_end)

    # ── asleep and awake ──────────────────────────────────────────────────
    def wake(self, free: bool) -> None:
        self.free = self.free or free
        self.last_used = time.monotonic()
        self.turn += 1
        if self.mic is None:                               # after a phrase with the key held, the microphone is already off
            self._mic_on()
        if self.awake:
            return
        self.awake = True
        mon = min(hj("monitors") or [{"x": 0, "y": 0, "width": 1280, "scale": 1}], key=lambda m: m.get("id", 0))
        self.panel.screen = (mon["x"], mon["y"], mon["width"] / mon["scale"])
        self.panel.state(shown=True, phase="idle", mode=self._mode(), line="")
        self._esc_bind(True)

    def sleep(self) -> None:
        if not self.awake:
            return
        log.info(tr("сплю", "asleep"))
        if self.gathered:                                  # what was said must not be lost, but it must not be carried out without asking either
            subprocess.Popen(["notify-send", "-a", "VibeDive", tr("Не выполнено: помощник выключился", "Not done: the assistant turned off"), " ".join(self.gathered)])
        self.gathered, self.closing = None, False
        self.awake = self.free = False
        self._drop_spec()
        self.give_answer(None)
        self.draw(False)
        self._mic_off()
        self._esc_bind(False)
        self.actor.numbered = []
        self.panel.marks([])
        self.card("")
        self.panel.ask()
        self.panel.state(shown=False, line="")
        if self.dialog.client and (self.dialog is self.live or not self.dialog.busy):
            self.dialog.later = self.dialog.session        # the session is saved and will continue on return
            self.go(self.dialog.close())
        self.claude_mode = False
        self._leave_evo()

    def _mic_on(self) -> None:
        cmd = self.cfg["mic_cmd"]
        if cmd is None:
            src = []
            if self.cfg["listen"]["echo_cancel"]:
                from .echo import Echo
                if self.echo is None or not self.echo.alive:
                    self.echo = Echo()
                    self.go(self._echo_start())
                else:
                    src = ["--target", self.echo.name]
            cmd = ["pw-record", *src, "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--latency", "20ms",
                   "-P", '{ node.name = "vibedive" }', "-"]
        self._mic_start(cmd)

    def _mic_start(self, cmd: list[str]) -> None:
        self._mic_off()
        self.mic, self.early_mic = Mic(cmd, self.loop, self.mic_q, early=self.early_mic), None
        self.mic.start()
        log.debug(tr("микрофон включён через %.2f с после старта", "microphone on %.2f s after the start"), time.monotonic() - self.t0)

    async def _echo_start(self) -> None:
        """First we listen to the ordinary microphone, and once echo cancellation is up, we switch to it."""
        ok = await self.loop.run_in_executor(None, self.echo.start)
        log.info(tr("подавление эха: %s", "echo cancellation: %s"), tr("работает", "on") if ok else tr("нет", "off"))
        if ok and self.awake:
            for _ in range(100):                           # not in the middle of a phrase
                if self.ears and self.ears.u is None and not self.pressed_at:
                    break
                await asyncio.sleep(0.1)
            if self.awake:
                self._mic_on()

    def _mic_off(self) -> None:
        m, self.mic = self.mic, None
        if m:
            m.stop()
        if self.ears:
            if m and (heard := self.ears.report()):
                log.info(tr("микрофон: %s", "microphone: %s"), heard)
            self.ears.drop()
            self.ears.held = False

    def _esc_bind(self, on: bool) -> None:
        if not hasattr(self, "desk"):
            return
        cmd = f"VIBEDIVE_NAME={os.path.basename(RUN)} {shlex.quote(ROOT + '/bin/vibedive')} esc"
        try:                                               # remove it first: an old bind may have been left after a crash
            hypr('eval hl.unbind("ESCAPE")')
            if on:
                hypr('eval hl.bind("ESCAPE", hl.dsp.exec_cmd(' + lua(cmd) + "), { non_consuming = true })")
            hypr("eval " + (KEYS_ON.replace("RUN", ", ".join(f"[{k}] = {lua(cmd.removesuffix('esc') + v)}" for k, v in KEYS.items())) if on else KEYS_OFF))
        except OSError:
            pass

    # ── the pill ───────────────────────────────────────────────────────────────
    def phase(self, phase: str, line: str | None = None, dim: bool = False, sig: str = "", hold: float = 0) -> None:
        if self.clear_line:
            self.clear_line.cancel()
            self.clear_line = None
        self.panel.state(phase=phase, **({"line": line, "dim": dim, "signal": sig} if line is not None else {}))
        if hold:
            self.clear_line = self.loop.call_later(hold, lambda: self.phase("idle", ""))

    def veil(self, text: str) -> str:
        """The person's words for the log: with log_phrases = false, only their length."""
        return text if self.cfg["log_phrases"] else f"({len(text)} {tr('зн.', 'chars')})"

    def note(self, text: str, sig: str = "warn") -> None:
        log.info(tr("заметка: %s", "note: %s"), self.veil(text))
        self.phase("idle", text, sig=sig, hold=4.0)

    def _voice_state(self, speaking: bool) -> None:
        log.debug(tr("голос: %s", "voice: %s"), tr(f"начал через {self.voice.first_ms:.0f} мс", f"started after {self.voice.first_ms:.0f} ms") if speaking else tr("замолчал", "went quiet"))
        if speaking:
            self.panel.state(phase="speak")
        elif self.gathered is not None:
            self._show_gathered()
        elif self.job is None and not self.dialog.busy and (not self.ears or self.ears.u is None):
            self.phase("idle", "" if self.answer is None else None)
        if not speaking and self.card_text and self.answer is None:
            self.loop.call_later(7.0, self._fade_card, self.card_text)

    def _voice_piece(self, piece: str) -> None:
        """The card scrolls along with the voice instead of running ahead to the end of the answer."""
        at = self.card_text.find(piece.strip(), max(0, self.card_read - 5))
        if at >= 0:
            self.card_read = at + len(piece.strip())
            self.panel.read(self.card_read)

    def _fade_card(self, was: str) -> None:
        if self.card_text == was and not self.voice.speaking and not self.dialog.busy and self.answer is None:
            self.card("")

    def _reread(self) -> None:
        """The file of commands may have been edited by hand."""
        self.learned.refresh()
        if (bad := self.learned.error) != self.bad_file:
            self.bad_file = bad
            if bad:
                log.error(tr("файл команд: %s", "commands file: %s"), bad)
                subprocess.Popen(["notify-send", "-a", "VibeDive", tr("Ошибка в файле команд", "Error in the commands file"), f"{self.learned.path}\n{bad}"])

    # ── hearing: calls from Ears ─────────────────────────────────────────────────
    def on_start(self, u) -> None:
        u.done, u.prev, u.over = [], [], self._active()    # over: the phrase began while the assistant was talking or working
        self._reread()
        if not self.voice.speaking:
            self.phase("hear", "" if self.answer is None else None)
        if self.hex and not self.pressed_at and not self.ears.held:
            self.go(self._dictating(u))
        self.go(self.actor.prefetch())

    async def _dictating(self, u) -> None:
        """The person is dictating through Hex (Ctrl+Space): these words are not for the assistant."""
        try:
            p = await asyncio.create_subprocess_exec(self.hex, "status", "--json", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(p.communicate(), 1)
            busy = json.loads(out)["capture"]["recording"]
        except (OSError, ValueError, KeyError, TypeError, asyncio.TimeoutError):
            return
        if busy and self.ears.u is u:
            log.debug(tr("пропускаю: идёт диктовка в Hex", "skipping: dictation in Hex is on"))
            self._drop_spec()
            self.ears.drop()
            self.ears.dead_until = time.monotonic() + 0.8      # ask again later
            self.phase("idle", "")

    def _active(self) -> bool:
        return bool(self.job) or self.dialog.busy or self.voice.speaking or self.voice.pending

    def on_level(self, v: float) -> None:
        self.panel.level(v)

    def on_loud(self, floor: float) -> None:
        """The background is roaring: at 100% the microphone is overloaded, and speech cannot be told from noise. Turn it down while the person is talking."""
        if self.cfg["mic_cmd"] and "VIBEDIVE_LEVEL" not in os.environ or self.voice.speaking or time.monotonic() < self.level_at:
            return
        self.level_at = time.monotonic() + 1.0
        self.go(self._lower_mic(floor))

    async def _lower_mic(self, floor: float) -> None:
        was, new = await self.loop.run_in_executor(None, level.lower, floor)
        if new >= was:                                     # nowhere to turn it down: it is simply noisy around
            self.level_at = time.monotonic() + 30
            return
        self.ears.rescale((new / was) ** 3)
        log.info(tr("микрофон перегружен, фон %.3f: уровень %.0f%% → %.0f%%", "microphone overloaded, noise %.3f: level %.0f%% → %.0f%%"), floor, was * 100, new * 100)
        subprocess.Popen(["notify-send", "-a", "VibeDive", tr("Микрофон убавлен", "Microphone turned down") + f": {was:.0%} → {new:.0%}", tr("Он был перегружен, и речь терялась в шуме", "It was overloaded, and speech was lost in the noise")])

    def on_error(self, e: str) -> None:
        log.error(e)
        self.note(e, "error")

    def on_resume(self, u) -> None:
        self._drop_spec()
        self.phase("hear")

    def _echo_of_self(self, u, text: str) -> bool:
        return self.voice.heard_self(text, u.t0)

    def on_partial(self, u, text: str) -> None:
        if not text or self._echo_of_self(u, text):
            return
        if self.gathered is not None:
            self.last_used = time.monotonic()
            self._show_gathered(text)
            return
        w = norm(text)
        u.over = u.over or self._active()                  # remember this before the interrupted voice goes silent
        if not self._barge(w):
            return
        if self.opening is None and self.dialog.client is None and (self.claude_mode or self.dialog is self.talk and T.CALLED.match(w)):
            self.opening = self.go(self._claude_open())      # Claude was called: connect while the person is finishing the phrase
        self.phase("hear", text)
        if is_stop(text) and not w.startswith(T.CANCEL) and u.over:      # a clear “stop”: do not wait for the pause
            log.info(tr("остановка по слову: %s", "stopped by word: %s"), self.veil(text))
            self.ears.drop()
            self.stop_all()
            return
        if self.answer is not None or self.claude_mode or self.drawing:
            return
        p = self.grammar.parse(text)
        for i in range(len(u.done), p.followed):           # finished parts are done at once, without waiting for the end of the phrase
            c = p.cmds[i]
            if not c.early or c.soft or c.risk or i >= len(u.prev) or u.prev[i].key != c.key:
                break
            u.done.append(c.key)
            log.info(tr("на лету: %s (%s)", "on the fly: %s (%s)"), self.veil(c.say), self.veil(c.text))
            self.early.append(self.go(self._one(c, quiet=True, after=[*self.early])))
        u.prev = p.cmds

    def _barge(self, w: str) -> bool:
        """The person started talking over the assistant's voice. False: that was only an “uh-huh”, keep talking."""
        if T.NODS.fullmatch(w) and self.answer is None and not self.card_text.rstrip().endswith("?") and (self.voice.speaking or self.dialog.busy or self.job):
            return False
        if not self.voice.speaking or len(w) < 3:
            return True
        self.voice.stop()                                  # interrupted: go silent at once
        self.hushed = True
        return True

    def on_settled(self, u, text: str) -> int:
        """The person has gone silent. How much longer to wait for them to go on, ms."""
        L = self.cfg["listen"]
        if not text:
            return 300
        if self._echo_of_self(u, text):
            return 150
        if self.gathered is not None:
            self._show_gathered(text)
            return L["pause_phrase"]
        if self.answer is not None and self._tail_of_answer(u, text):
            return 150
        # what sounds like “stop” is a stop too, unless it is a command (“down”) or an answer to Claude's question (“tea”)
        if self.answer is None and (u.over or self._active()) and (is_stop(text) or not self.card_text.rstrip().endswith("?")
                                                       and is_stop(text, True) and not self.grammar.parse(text).cmds):
            log.info(tr("остановка по слову: %s", "stopped by word: %s"), self.veil(text))
            self.ears.drop()
            self.stop_all()
            return 0
        u.nod = not self._barge(norm(text))
        if u.nod:
            return 100
        self.phase("hear", text)
        if self.answer is not None:
            return 150 if yesno(text) is not None else 700
        p = self.grammar.parse(text)
        if self._points(p) and not self.claude_mode:
            return 1300 if hanging(text) else L["pause_phrase"]
        if self.claude_mode:
            if self._for_desk(p) or p.closed and p.cmds[0].op == "ctl":
                return L["pause_command"] if p.closed else L["pause_phrase"]
            if self.decider.on and not hanging(text):
                self.go(self._whole(u, text))
            return int(L["pause_claude"] * (1.9 if hanging(text) else 1.0))
        if p.closed and p.cmds[0].op == "learn":           # “not that” ends like a broken-off phrase, but that is all of it
            return L["pause_phrase"]
        if hanging(text) or self.grammar.unfinished(text):
            return 1300
        if p.closed:
            return L["pause_command"]
        if p.cmds and not p.rest:
            last = p.cmds[-1]
            if last.op in ("claude", "evo", "learn", "session"):
                return L["pause_phrase" if last.op == "session" and last.a["do"] != "named" and not last.a["text"] else "pause_claude"]
            if last.soft:                                  # the label can be seen on the screen → nothing to wait for
                self.go(self._hurry_if_visible(u, last, text, p.cmds))
            return L["pause_phrase"] - 100
        self._speculate(u, p.rest or text, self._said(p.cmds))
        return L["pause_phrase"] + 100

    async def _whole(self, u, text: str) -> None:
        """In a conversation: is the thought finished, so answer sooner or give time to think."""
        v = await self.decider.ask(text)
        if v.error or not u.settled:
            return
        if v.whole >= 0.6:
            u.need_ms = min(u.need_ms, 450)
        elif v.whole < 0.25:
            u.need_ms = max(u.need_ms, 1800)

    @staticmethod
    def _for_desk(p) -> bool:
        """We can do it ourselves without distracting Claude: commands to the desktop and learned ones said word for word."""
        return bool(p.cmds) and not p.rest and all(c.op in DESK and c.closed and not c.soft and not c.risk or c.op == "skill" and c.a["exact"] for c in p.cmds)

    async def _hurry_if_visible(self, u, c: Cmd, text: str, cmds: list[Cmd]) -> None:
        e, s = await self.actor.locate(c.a["label"]) if c.a.get("label") else (None, 0)
        if not u.settled or self.ears.u is not u:
            return
        if e and s >= 0.86:
            u.need_ms = min(u.need_ms, 260)
        elif e is None and c.a.get("label"):               # there is no such label, so it is a request for the model
            self._speculate(u, text[text.find(c.text):] if c.text in text else text, self._said(cmds[:-1]))

    def on_final(self, u, text: str) -> None:
        if self.gathered is not None:
            if u is not None and text and not is_stop(text) and not self._echo_of_self(u, text):      # a separate “stop” would later cut off the whole request
                log.info(tr("запомнила: %s", "noted: %s"), self.veil(text))
                self.gathered_done = self.gathered_done if self.gathered else u.done
                self.gathered.append(text)
                self.speech_end = self.last_used = u.last_voice
            if self.closing:
                self._gathered_all()
            else:
                self._show_gathered()
            return
        if u is None or not text:
            if self.job is None and not self.voice.speaking and not self.dialog.busy and self.answer is None:
                if self.free or self.pressed_at:
                    self.phase("idle", "")
                else:
                    log.info(tr("не расслышала", "did not catch it"))
                    self.phase("idle", tr("Не расслышала", "Didn’t catch that"), dim=True, hold=1.8)
            self._after_ptt()
            return
        if getattr(u, "nod", False) or self._echo_of_self(u, text) or self._tail_of_answer(u, text):
            log.debug(tr("пропускаю: %s", "skipping: %s"), self.veil(text))
            self._drop_spec()
            return
        self.speech_end = u.last_voice
        if self.answer is not None and not self._lesson_instead(text):
            self.give_answer(text)
        else:
            self.phrase(text, u.done)
        self._after_ptt()

    def _lesson_instead(self, text: str) -> bool:
        """Instead of an answer to the question: “I meant open YouTube”, “when I say…” or “quick mode”: the question is dropped, this is a new phrase."""
        c = (self.grammar.parse(text).cmds or [None])[0]
        if c is not None and c.op == "ctl" and c.a["do"] in ("fast", "leave"):
            self.give_answer(None)
            return True
        if self.claude_mode or c is None or c.op != "learn" or c.a["do"] not in ("fix", "teach"):
            return False
        self._cancel_job()
        self.give_answer(None)
        return True

    def _after_ptt(self) -> None:
        """The person talked while holding the key: the microphone is turned off after the phrase, the pill stays until the job is done."""
        if self.free or self.pressed_at or not self.awake or self.gathered is not None:
            return
        self._mic_off()
        turn = self.turn

        async def later():
            await asyncio.sleep(0.3)
            while self.job or self.drawing or self.voice.speaking or self.voice.pending or self.dialog.busy or self.answer is not None:
                await asyncio.sleep(0.2)
            await asyncio.sleep(2.2)
            if self.turn == turn and not self.free and not self.pressed_at and not self.job and self.gathered is None:      # the key has not been pressed since
                keep = self.claude_mode, self.dialog
                self.sleep()
                self.claude_mode, self.dialog = keep
        self.go(later())

    # ── the pilot thinks ahead ─────────────────────────────────────────────────
    def _speculate(self, u, text: str, before: str) -> None:
        self._drop_spec()
        past = self._past(text, self.story)
        before = before or past
        s = self.spec = {"text": text, "verdict": None, "task": None, "gate": asyncio.Event(), "run": None, "els": [], "win": None}

        def think():
            if s["run"] is None and self.cfg["pilot"]["speculate"] and self.job is None and self.pilot.proc and len(text.split()) >= 2:
                s["task"] = Task(self.actor, self.pilot, self, self.cfg["pilot"]["image"], s["gate"])
                s["run"] = self.go(self._quiet(s["task"].run(text, before)))
        if self.decider.on and not past:
            s["verdict"] = self.go(self._ask_fast(s, text))

            def came(t):
                if t.cancelled() or t.exception() or self.spec is not s or not u.settled:
                    return
                v = t.result()
                if v.error:
                    return
                if v.act in ("screen", "question") and v.conf >= 0.45 and not v.pick:
                    think()
                if v.whole >= 0.6 or (v.phrase and v.conf >= 0.7) or v.pick_conf >= 0.95 and v.whole >= 0.35:
                    u.need_ms = min(u.need_ms, 300)        # the thought is finished: do not delay
                elif v.whole < 0.25 and v.pick_conf < 0.9:
                    u.need_ms = max(u.need_ms, 1500)
            s["verdict"].add_done_callback(came)
        # an open microphone also hears other people's conversations: call Claude at once only if this sounds like a request
        if not self.free or not self.decider.on or past or any(t.norm in STARTS for t in tokens(text)[:3]):
            think()

    async def _ask_fast(self, s: dict, text: str):
        """Ask the quick model about everything at once: what kind of request it is and whether one button would do."""
        mode = self.cfg["gemini"].get("screen")
        if mode not in ("buttons", "all"):
            # No app data or learned commands in phrase-only mode, including on typos.
            return await self.decider.ask(text)
        s["win"], s["els"] = await self.actor.fresh(2.5)
        browser = bool(s["win"]) and s["win"]["class"].lower() in BROWSERS
        mine = [] if DEPTH.get() else self.learned.for_model()      # a step of a learned command must not call the same command again
        return await self.decider.ask(text, pick_labels(s["els"], mode, browser), mine)

    @staticmethod
    async def _quiet(coro):
        try:
            return await coro
        except asyncio.CancelledError:
            return None

    def _drop_spec(self) -> None:
        s, self.spec = self.spec, None
        if s:
            for t in (s["verdict"], s["run"]):
                if t and not t.done():
                    t.cancel()

    # ── a phrase ────────────────────────────────────────────────────────────────
    def phrase(self, text: str, done: list | None = None) -> None:
        log.info(tr("фраза: %s", "phrase: %s"), self.veil(text))
        self.used_before, self.last_used = self.last_used, time.monotonic()
        self._reread()
        p = self.grammar.parse(text)
        one = p.cmds[0] if len(p.cmds) == 1 and not p.rest else None
        if one and one.op == "ctl":
            self._drop_spec()
            self.control(one.a["do"])
            return
        if one is None and (new := after_stop(text)):      # “stop, open the mail”: stop the old, do the new
            self.stop_all()
            self.go(self._then(new))
            return
        if self.job and p.closed and all(c.op in QUICK for c in p.cmds):
            for c in p.cmds:
                self.go(self._one(c))
            return
        if self.claude_mode and self._points(p):
            if self.job:
                self.queue.append(text)
            else:
                self._start_job(text, [])
            return
        if self.claude_mode:
            own = one is not None and self.dialog is not self.evo and (one.op == "evo" and one.a["sure"] or one.op == "learn" and one.a["do"] in ("teach", "list"))
            if one is not None and one.op == "session" and one.a["do"] == "new":      # “Claude Dev” is the whole name, not a call
                self.go(self.to_claude(text))
                return
            if own or self._for_desk(p):                       # Claude is not distracted: a command to the desktop, a learned command or a lesson
                if self.job:
                    self.queue.append(text)
                else:
                    self._start_job(text, [])
                return
            self.go(self.to_claude(bare_call(text)))
            return
        if not self.job and not p.cmds and len(text.split()) <= 2 and yesno(text) is not None and not self.voice.last_answer.endswith("?"):
            self.phase("idle", "")                         # “yes” or “no” although nothing was asked
            return
        sketch = None
        at, before = self.last_final
        self.last_final = (time.monotonic(), text)
        if self.job:
            if T.INSTEAD.match(norm(text)) or one and one.op == "learn" and one.a["do"] == "fix":      # “I meant …”: it was understood wrongly
                self._cancel_job()
            elif not self.job_acted and time.monotonic() - at < 2.5:
                self._cancel_job()                         # the same thought was continued: join the parts
                text, sketch = f"{before} {text}", self.sketch      # and about the same marks
            else:
                self.queue.append(text)
                return
        self._start_job(text, done or [], sketch=sketch)

    async def _then(self, text: str) -> None:
        """A new request right after “stop”: let Claude go silent, so that the end of the interrupted answer is not taken for the end of the new one."""
        for _ in range(60):
            if not self.dialog.busy:
                break
            await asyncio.sleep(0.05)
        self.phrase(text)

    def _start_job(self, text: str, done: list, heard: list | None = None, sketch: Sketch | None = None) -> Story:
        """heard: collect the answers here instead of saying them. sketch: the marks, if they have already been taken."""
        self.job_text, self.job_acted, self.sketch = text, False, None
        spec, self.spec = self.spec, None
        e, now = Story(text), time.monotonic()
        self.prev, self.story = self.story, e
        t0 = self.speech_end if 0 <= now - self.speech_end < 3 else now

        async def work() -> Done:
            STORY.set(e)
            DEPTH.set(0)
            HEARD.set(heard)
            if sketch or self._points(self.grammar.parse(text)):
                return await self._pointed(text, sketch)
            return await self._work(text, done, spec)
        self.job = asyncio.create_task(work())

        def finished(t: asyncio.Task):
            if self.job is t:
                self.job = None
            if t.cancelled():
                e.ok, e.note = False, STOPPED
            elif t.exception():
                e.ok, e.note = False, tr("внутренняя ошибка", "internal error")
                log.error(tr("ошибка в задаче", "error in a task"), exc_info=t.exception())
                self.note(tr("Внутренняя ошибка, подробности в журнале", "Internal error, the details are in the log"), "error")
            else:
                e.ok, e.note = t.result().ok, e.note or t.result().note
            e.s = round(time.monotonic() - t0, 2)
            self.diary.add(e)
            if self.queue and self.job is None:
                self._start_job(self.queue.pop(0), [])
            elif e.how == "пилот":
                self.go(self.teacher.offer(e))
        self.job.add_done_callback(finished)
        return e

    @staticmethod
    def told(how: str, *did: str, **more) -> None:
        """For the diary: who carried out the phrase and how. Steps inside a learned command do not count."""
        if (e := STORY.get()) and not DEPTH.get():
            e.how = how
            e.did += did
            for k, v in more.items():
                setattr(e, k, v)

    @staticmethod
    async def inside(coro):
        """A step of a bigger job."""
        t = DEPTH.set(DEPTH.get() + 1)
        try:
            return await coro
        finally:
            DEPTH.reset(t)

    def _cancel_job(self) -> bool:
        j, self.job = self.job, None
        self.queue.clear()
        if j and not j.done():
            j.cancel()
            return True
        return False

    @staticmethod
    def _said(done: list[Cmd] | list[str]) -> str:
        """For the model: what has already been done for this request."""
        return tr("Только что сделано без тебя: ", "Just done without you: ") + ", ".join(getattr(c, "say", c).lower() for c in done) if done else ""

    @staticmethod
    def _past(text: str, was: Story | None) -> str:
        """For the model: “no, the other site” corrects the previous request. was is that request."""
        if was is None or not T.AMENDS.match(norm(text)) or time.time() - was.at > 40 or was.how in ("шум", "Клод", "урок"):
            return ""
        did = ", ".join(was.did) or tr("ничего", "nothing")
        return tr(f"Прошлая фраза: «{was.said}», сделано: {did}. Новой фразой пользователь её поправляет.", f"The previous phrase: “{was.said}”, done: {did}. With the new phrase the user corrects it.")

    async def work(self, text: str) -> Done:
        """Carry out a whole phrase, as if it had been said."""
        return await self._work(text, [], None)

    async def _parse(self, text: str):
        """Parsing with an eye on the screen: what was learned for one app does not work in another."""
        p = self.grammar.parse(text)
        where = [s.where.lower() for c in p.cmds if c.op == "skill" and (s := self.learned.get(c.a["name"])) and s.where]
        if where:
            app = await self.actor.app()
            if any(w not in app for w in where):
                return self.grammar.parse(text, learned=False)
        return p

    async def _work(self, text: str, done: list, spec: dict | None) -> Done:
        p = await self._parse(text)
        rest, ran = p.rest, []
        early, self.early = self.early, []
        try:
            for i, c in enumerate(p.cmds):
                if i < len(done) and done[i] == c.key:     # already done on the fly
                    ran.append(c)
                    continue
                if early:
                    await asyncio.wait(early)
                    early = []
                if c.op == "open" and i + 1 < len(p.cmds) and p.cmds[i + 1].a.pop("here", False):
                    continue                               # the search on this site will open right away
                if c.op in ("claude", "evo"):
                    self.told("Клод")
                    if not self.claude_on(quiet=True, evo=c.op == "evo"):
                        return Done(False, note=TAKEN)
                    await self.to_claude(c.a["text"])
                    return Done()
                if c.op == "session":
                    self.told("Клод")
                    r = await self.join(c.a)
                    if r.lost:                             # “open a session in the tracker”: this is not about Claude
                        rest = text
                        break
                    return r
                if c.op == "learn":
                    return await self.teacher.lesson(c.a)
                if c.op == "ctl":
                    self.control(c.a["do"])
                    continue
                r = await self._one(c, more=c.op == "pick" and any(x.op == "pick" for x in p.cmds[i + 1:]))
                self.job_acted = self.job_acted or r.ok
                if not r.ok and c.op == "click" and c.a["btn"] == "open" and i == 0 and (s := await self._titled(re.sub(r"^\S+\s+", "", text))):
                    self.told("Клод")
                    return await self.join(s)
                if not r.ok and c.soft:                    # there is no such label on the screen: let the model look
                    rest = text[text.find(c.text):] if c.text in text else text
                    break
                if not r.ok:
                    return r
                ran.append(c)
            if rest:
                if early:
                    await asyncio.wait(early)
                if spec and norm(spec["text"]) != norm(rest):
                    self._cancel_spec(spec)
                    spec = None
                run, spec = spec, None
                return await self._brain(rest, self._said(ran), run)
            return Done()
        finally:
            if spec:
                self._cancel_spec(spec)

    @staticmethod
    def _cancel_spec(s: dict) -> None:
        for t in (s["verdict"], s["run"]):
            if t and not t.done():
                t.cancel()

    async def _one(self, c: Cmd, quiet: bool = False, after: list | None = None, more: bool = False):
        """One command: confirmation, action, a line in the pill, timing. more: another number follows in the same phrase."""
        if after:
            await asyncio.wait(after)
        if c.risk and not await self.confirm(c.risk):
            self.phase("idle", tr("Отменено", "Cancelled"), dim=True, hold=1.5)
            return Done(False, note=tr("ты отказался", "you said no"))
        if c.op not in QUICK and not quiet:
            self.phase("act", c.say)
        if c.op == "skill":
            self.told("выучено")
        r = await (self._skill(c) if c.op == "skill" else self.actor.run(c))
        if r.ok and c.op not in QUICK and not more:
            self._unnumber()
        if r.ok:
            self.told("выучено" if c.op == "skill" else "сразу", c.a["name"] if c.op == "skill" else c.say + (f" ({r.note})" if r.note else ""))
        if quiet:
            self.last_cmd = c
            return r
        if self.speech_end:
            log.info(tr("⏱ %.0f мс от конца речи: %s%s", "⏱ %.0f ms from the end of speech: %s%s"), (time.monotonic() - self.speech_end) * 1000, self.veil(c.say), "" if r.ok else tr(" — нет", " — no"))
        if r.ok:
            self.last_cmd = c
            self.phase("idle", r.note or c.say, dim=True, hold=2.0 if r.note else 1.2)
            if r.say:                                      # otherwise Claude’s previous words would stay on the card during a conversation
                self.say(r.say, r.say if self.claude_mode else "")
        elif not c.soft:
            self.note(r.note)
        return r

    async def _skill(self, c: Cmd) -> Done:
        """A learned command: its steps in order. If something is not found on the screen, the model finishes the job."""
        s = self.learned.get(c.a["name"])
        if s is None or DEPTH.get() > 3:
            return Done(False, note=tr(f"Команда «{c.a['name']}» ", f"The command “{c.a['name']}” ") + (tr("забыта", "has been forgotten") if s is None else tr("вызывает сама себя", "calls itself")))
        hand, ran, said = Task(self.actor, self.pilot, self, self.cfg["pilot"]["image"]), [], ""
        for what, line, args in s.steps(c.a["slots"]):
            if said:                                       # the answer of the previous step, more is still to come
                self.say(said)
            if what == "run":
                r = await self.actor.script(line, args, self.learned.dir)
            elif what == "act":
                r = await self.inside(hand.replay(line))
            else:
                r = await self.inside(self.work(line))
            if r.lost:
                log.info(tr("«%s» не нашла на экране: %s", "“%s” did not find on the screen: %s"), self.veil(s.name), self.veil(line))
                about = f" ({s.about})" if s.about else ""
                return await self.inside(self._brain(c.text + about, self._said(ran), None))
            if not r.ok:
                return r
            ran.append(line)
            said = r.say
        return Done(say=said)

    async def perform(self, text: str) -> Done:
        """A ready command from the pilot's line “do …”: only what parsing understands by itself."""
        p = self.grammar.parse(text)
        if not p.cmds or p.rest or any(c.op in ("ctl", "claude", "evo", "learn", "session") for c in p.cmds):
            return Done(False, lost=True)
        for c in p.cmds:
            r = await self.inside(self._one(c, quiet=True))
            if not r.ok:
                return Done(False, note=r.note, lost=c.soft)
            if r.say:
                self.say(r.say)
        return Done()

    async def rehearse(self, text: str) -> str:
        """Claude is trying a phrase: everything is for real, only the answer is returned to Claude instead of being said."""
        if self.job:
            return tr("Сейчас выполняется другая просьба, попробуй чуть позже.", "Another request is running right now, try again a little later.")
        if any(c.op in ("ctl", "claude", "evo", "learn", "session") for c in self.grammar.parse(text).cmds):
            return tr("Эта фраза управляет самим помощником, пробовать её нельзя.", "This phrase controls the assistant itself, so it can’t be tried.")
        heard: list[str] = []
        self.speech_end = time.monotonic()
        e = self._start_job(text, [], heard)
        job = self.job
        if not (await asyncio.wait([job], timeout=50))[0]:
            return tr("Прошло 50 секунд, фраза всё ещё выполняется.", "50 seconds have passed and the phrase is still running.")
        await asyncio.sleep(0)                             # finished() will write the result
        return e.line() + "\n" + (tr("Вслух прозвучало бы: ", "It would have said aloud: ") + " ".join(heard) if heard else tr("Вслух ничего не прозвучало бы.", "It would not have said anything aloud."))

    async def idle(self, seconds: float) -> bool:
        """Wait and make sure that the person is silent and is not asking for anything."""
        await asyncio.sleep(seconds)
        return self.awake and not (self.job or self.queue or self.claude_mode or self.answer is not None or self.ears.u)

    def restart_later(self) -> None:
        async def later():
            while self.dialog.busy or self.job or self.voice.speaking or self.voice.pending:
                await asyncio.sleep(0.2)
            log.info(tr("перезапускаюсь", "restarting"))
            self.again = True
            self.quit.set()
        self.go(later())

    async def _hand_over(self, text: str, sketch: Sketch | None = None) -> None:
        """A job for Claude although it was not called: say that Claude is the one talking from now on."""
        self.told("Клод")
        if (c := self.grammar.about_session(text)) and not (await self.join(c.a)).lost:
            return
        if self.claude_on(quiet=True):
            self.voice.say(tr("Передаю Клоду.", "I’ll pass this to Claude."))
            await self.to_claude(text, sketch)

    async def _brain(self, text: str, before: str, spec: dict | None) -> Done:
        """A phrase that parsing did not understand: first the quick model, then Claude with the screen."""
        self.phase("think", text, dim=True)
        t_say = self.speech_end
        e = STORY.get()
        past = "" if DEPTH.get() else self._past(text, self.prev)
        before = before or past
        whole = e is not None and not DEPTH.get() and not before and norm(text) == norm(e.said)      # only a whole phrase can be learned
        verdict, seen = None, spec or {}
        if spec and spec["verdict"]:
            verdict = await self._quiet(spec["verdict"])
        elif self.decider.on and not past:                 # without the previous phrase, a correction looks like a fragment
            verdict = await self._ask_fast(seen, text)
        if verdict and not verdict.error:
            log.info(tr("решение: %s %.2f, цельная %.2f, кнопка %d %.2f, %d мс", "decision: %s %.2f, whole %.2f, button %d %.2f, %d ms"), verdict.act, verdict.conf, verdict.whole, verdict.pick, verdict.pick_conf, verdict.ms)
            r = await self._decided(verdict, text, seen, spec, whole, t_say)
            if r:
                return r
        run = spec["run"] if spec else None
        if run and not run.done() or run and run.result() is not None:
            task = spec["task"]
            spec["gate"].set()
        else:
            task = Task(self.actor, self.pilot, self, self.cfg["pilot"]["image"])
            run = self.go(self._quiet(task.run(text, before)))
        return await self._piloted(task, run, whole, t_say)

    async def _piloted(self, task: Task, run: asyncio.Task, whole: bool, t_say: float) -> Done:
        """Wait for the pilot and tell how it ended."""
        try:
            out = await asyncio.shield(run)
        except asyncio.CancelledError:
            run.cancel()
            raise
        if out is None:
            return Done(False)
        if task.acted_at and t_say:
            log.info(tr("⏱ %.0f мс от конца речи до первого действия пилота; всего %.1f с, снимков %d", "⏱ %.0f ms from the end of speech to the pilot’s first action; %.1f s in total, screenshots: %d"), (task.acted_at - t_say) * 1000, time.monotonic() - t_say, out.looks)
        log.info(tr("пилот: %s%s", "pilot: %s%s"), self.veil(" | ".join(out.steps)) if out.steps else "—", f"; {self.veil(out.note)}" if out.note else "")
        steps = out.replay or []
        while steps and steps[-1] == "look":
            steps.pop()
        self.told("пилот", *out.steps, steps=steps if whole else [], where=out.where if steps and steps[0].split()[0] in HERE else "")
        if out.handoff:
            await self._hand_over(out.handoff, task.sketch)
        elif out.note in FAULTS:                           # the subscription limit or signing in: say it aloud, there is no time to read it in the pill
            self.say(out.note)
        elif out.note:
            self.note(out.note, "warn" if out.ok else "error")
        elif not self.voice.speaking:
            self.phase("idle", tr("Готово", "Done") if out.steps else "", dim=True, hold=1.2)
        return Done(out.ok, note=out.note)

    async def _decided(self, v, text: str, seen: dict, spec: dict | None, whole: bool, t_say: float) -> Done | None:
        """The decision of the quick model. None: let Claude look."""
        how = "быстрая модель"

        def settled() -> None:
            if spec:
                self._cancel_spec(spec)
            self.job_acted = True

        def learnt(steps: list[str], target: str = "", where: str = "") -> str:
            """The same thing for the second time: remember it. Returns a note for the pill."""
            self.told(how, steps=steps if whole else [], where=where)
            return tr(" · запомнила", " · remembered") if whole and self.teacher.habit(STORY.get(), target) else ""
        if v.button and (el := next((x for x in seen["els"] if x.n == v.button), None)):
            self.phase("act", tr(f"Нажимаю «{el.name[:40]}»", f"Clicking “{el.name[:40]}”"))
            r = await self.actor.tap_el(el, seen["win"])
            if r.ok:
                settled()
                log.info(tr("⏱ %.0f мс от конца речи: быстрая модель, «%s» — %s", "⏱ %.0f ms from the end of speech: quick model, “%s” — %s"), (time.monotonic() - t_say) * 1000, self.veil(el.name[:40]), r.note or tr("нажала", "clicked"))
                self.told(how, tr(f"нажала «{el.name[:40]}»", f"clicked “{el.name[:40]}”"))
                step = by_name(el.name)
                more = learnt([step], where=seen["win"]["class"].lower()) if step and not r.note else ""
                self.phase("idle", (r.note or tr(f"Нажала «{el.name[:40]}»", f"Clicked “{el.name[:40]}”")) + more, dim=True, hold=2.0 if more else 1.2)
                return Done(note=r.note)
        if v.act == "play" and v.conf >= 0.6:
            q = play_query(text)
            if (await self._one(Cmd("play", {"q": q}, tr("Включаю", "Playing") + f": {q}", closed=False, early=False, soft=True))).ok:
                settled()
                self.told(how)
                return Done()
        if v.act == "site" and v.conf >= 0.6 and not T.INSIDE.search(norm(text)) and len(p := self.grammar.parse(text, learned=False).cmds) == 1 and p[0].a.get("btn") == "open":
            settled()
            self.told(how)
            return await self._one(self.grammar.site(p[0].a["label"]))
        if v.act == "noise" and v.conf >= 0.7 and self.free and not DEPTH.get():
            if spec:
                self._cancel_spec(spec)
            self.told("шум")
            self.last_used = self.used_before              # someone else's conversation does not keep the microphone on
            self.phase("idle", "")
            return Done()
        if v.act == "session" and v.conf >= 0.6:
            settled()
            self.told("Клод")
            return await self.join({"do": "screen", "name": "", "side": "", "text": ""})
        if v.act == "project" and v.conf >= 0.6:
            settled()
            await self._hand_over(text)
            return Done()
        if v.phrase and v.conf >= 0.6:
            settled()
            c = self.grammar.parse(v.phrase).cmds[0]
            if c.op == "ctl":
                self.told(how, c.say)
                self.control(c.a["do"])
                return Done()
            r = await self._one(c)
            if r.ok and (more := learnt([v.phrase], v.phrase)):
                self.phase("speak" if self.voice.speaking else "idle", c.say + more, dim=True, hold=2.0)
            return r
        return None

    # ── control words ────────────────────────────────────────────────────
    def control(self, do: str) -> None:
        if do == "stop":
            if not self.stop_all() and self.claude_mode and self.dialog is self.live and self.live.turn:      # it is busy with its own work, but “stop” was said to the assistant
                self.go(self.live.interrupt())
                self.phase("idle", STOPPED_NOW, dim=True, hold=1.4)
        elif do == "hush":
            self.voice.stop()
            self.phase("idle", "")
        elif do == "sleep":
            self.sleep()
        elif do == "quit":
            self.quit.set()
        elif do == "claude":
            self.claude_on()
        elif do == "evo":
            self.claude_on(evo=True)
        elif do in ("fast", "leave"):
            self.claude_off()
            if do == "leave":                              # left the session: the next “Claude” starts from a clean slate
                self.go(self._leave())
        elif do == "resay":
            self.say(self.voice.last_answer or tr("Я пока ничего не говорила", "I haven’t said anything yet"))
        elif do == "again":
            if self.last_cmd:
                self.go(self._one(self.last_cmd))
        elif do == "help":
            self.say(T.HELP)
        elif do == "numbers":
            self.go(self._numbers())
        elif do == "unnumbers":
            self._unnumber()
            self.phase("idle", "")

    def _unnumber(self) -> None:
        """Something was clicked or opened: the screen is different and the old numbers would point to the wrong places."""
        if self.actor.numbered:
            self.actor.numbered = []
            self.panel.marks([])

    async def _numbers(self) -> None:
        els = await self.actor.numbers()
        if not els:
            self.note(tr("Эта программа не отдаёт свои кнопки. Скажи словами, что нажать", "This app doesn’t show me its buttons. Say in words what to click"))
            return
        log.debug(tr("номеров на экране: %d", "numbers on the screen: %d"), len(els))
        self.panel.marks([{"n": e.n, "x": round(e.x - e.w / 2), "y": round(e.y - e.h / 2)} for e in els])
        self.phase("idle", tr("Скажи: нажми номер…", "Say: click number…"), dim=True, hold=4)

    def stop_all(self) -> bool:
        """Stop everything. True: there was something to stop."""
        spoke = self.voice.stop()
        job = self._cancel_job()
        self._drop_spec()
        asked = self.answer is not None
        self.give_answer(None)
        busy = self.dialog.busy
        if busy:
            self.go(self.dialog.interrupt())
        self.desk.hands.release_all()
        self.actor.numbered = []
        self.panel.marks([])
        self.draw(False)
        gathered = self.gathered is not None
        if gathered:                                       # “stop” forgets what was said as well
            self._forget_gathered()
            if self.ears:
                self.ears.drop()
            self._after_ptt()
        if spoke or job or asked or busy or gathered:
            log.info(tr("стоп", "stop"))
            self.phase("idle", STOPPED_NOW, dim=True, hold=1.4)
            return True
        self.phase("idle", "")
        return False

    # ── questions ──────────────────────────────────────────────────────────────
    def say(self, text: str, card: str = "") -> None:
        """card: what to show on the screen when it is better to say less aloud."""
        if (heard := HEARD.get()) is not None:
            heard.append(text)
            return
        if card or len(text) > 58:                         # will not fit in the pill
            self.card(card or text, new=True)
            self.phase("speak" if self.voice.enabled else "idle", "")
            if not self.voice.enabled:
                self.loop.call_later(4 + len(card or text) / 14, self._fade_card, card or text)
        elif not self.claude_mode:
            self.phase("speak" if self.voice.enabled else "idle", text, hold=0 if self.voice.enabled else 5)
        self.voice.say(text)

    def _timer_rang(self, text: str) -> None:
        log.info(tr("таймер вышел", "the timer is up"))
        HEARD.set(None)                                    # a timer that was set as a trial rings for real
        self.say(text)

    @property
    def hears(self) -> bool:
        """The person is talking right now."""
        return self.ears is not None and self.ears.u is not None

    def status(self, text: str) -> None:
        self._unnumber()
        self.job_acted = True
        self.phase("act", text)

    def give_answer(self, text: str | None) -> None:
        f, self.answer = self.answer, None
        if f and not f.done():
            self.answered = (time.monotonic(), yesno(text) if text else None)
            f.set_result(text)

    def _tail_of_answer(self, u, text: str) -> bool:
        """“Yes… go ahead”: the answer was accepted at the first word, the rest belongs to it and not to the next question."""
        at, was = self.answered
        now = yesno(text) if len(text.split()) <= 3 else None
        if now is None:
            return False
        if self.answer is not None:                        # nobody answers a new question in a third of a second
            return u.t0 < self.asked_at + 0.3
        if was is None or u.t0 - at > 1.5:
            return False
        if was and not now:                                # “yes… no, don't”
            self.stop_all()
        return True

    async def _wait_answer(self, question: str, detail: str = "", options: list[str] | None = None, timeout: float = 60, hint: str = "") -> str | None:
        """hint: a hint on the card instead of “yes” and “no”."""
        self.give_answer(None)
        f = self.answer = self.loop.create_future()
        self.asked_at = time.monotonic()
        log.info(tr("вопрос: %s", "question: %s"), self.veil(question))
        self.phase("idle", "")
        self.panel.ask(question, detail, options, hint)
        spoken = question + (" " + ", ".join(f"{i}: {o}" for i, o in enumerate(options, 1)) + "." if options else "")
        self.voice.say(spoken)
        woke = self.mic is None
        if woke:                                           # the question was asked while the microphone was off
            self.wake(free=self.free)
        try:
            return await asyncio.wait_for(f, timeout)
        except asyncio.TimeoutError:
            return None
        finally:
            if self.answer is f:
                self.answer = None
            self.panel.ask()
            if woke:                                       # it was turned on only for the answer
                self._after_ptt()

    async def confirm(self, question: str, detail: str = "", words: bool = False, timeout: float = 60) -> bool | str:
        """Only a clear “yes” is consent. words: return what was said instead of yes or no as it is (for Claude's permissions)."""
        for _ in range(2):
            got = await self._wait_answer(question, detail, timeout=timeout)
            if got is None:
                return False
            yes = yesno(got)
            if yes is not None:
                self.voice.stop()
                return yes
            if words:
                return got
            if len(got.split()) > 3:                       # a correction instead of an answer: a refusal and a new task
                if self.claude_mode:
                    self.go(self.to_claude(got))
                else:
                    self.queue.append(got)
                return False
            again = tr("Не поняла. ", "I didn’t get that. ")
            question = question if question.startswith(again) else again + question
        return False

    async def ask(self, question: str, options: list[str] | None = None, hint: str = "", ahead: bool = False) -> str | None:
        """ahead — the answer may have been said before the question."""
        said = await self._said_ahead() if ahead else None
        if not options and T.WHICH.search(question):       # “which one?”: the “yes” and “no” buttons would only confuse
            hint = hint or tr("Ответь словами", "Answer in your own words")
        return said or await self._wait_answer(question, "", options, 120, hint)

    async def _said_ahead(self) -> str | None:
        """The person watches the assistant search and says it themselves: “that one, the first”. That is the answer, so there is nothing to ask."""
        end = time.monotonic() + 8
        while self.hears and time.monotonic() < end:       # speaking right now: hear them out instead of interrupting with a question
            await asyncio.sleep(0.03)
        text = self.queue[0] if self.queue else ""
        if not text or yesno(text) is not None or self.grammar.parse(text).cmds:      # “open the mail” is a separate request, it can wait
            return None
        log.info(tr("ответ сказан до вопроса: %s", "answered before the question: %s"), self.veil(text))
        return self.queue.pop(0)

    # ── talking to Claude ────────────────────────────────────────────────────
    def log(self, text: str) -> None:
        log.info(text)

    def _mode(self) -> str:
        """The label on the pill: who the conversation is with."""
        who = "" if not self.claude_mode else tr("Эволюция", "Evolution") if self.dialog is self.evo else self.dialog.label or tr("Клод", "Claude")
        return who if self.gathered is None else tr("Записываю", "Taking notes") + (f" · {who}" if who else "")

    def tag(self) -> None:
        """The name of the session may have appeared or changed."""
        if self.awake and self.panel.state_now.get("mode") != self._mode():
            log.debug(tr("подпись: %s", "label: %s"), self.veil(self._mode()))
            self.panel.state(mode=self._mode())

    def claude_on(self, quiet: bool = False, evo: bool = False, to=None, start: bool = True) -> bool:
        """An ordinary conversation, evolution mode (evo) or the one given (to). start=False: the caller will connect.
        False: Claude is still busy in another conversation, and its work must not be abandoned."""
        was = self.dialog
        to = to or (self.evo if evo else self.live if was is self.live and self.live.here else self.talk)
        if was is not to and was is not self.live and was.busy:      # a session from a terminal will finish without us
            self.say(BUSY)
            return False
        if not self.claude_mode or was is not to:
            if was is not to and was.client:               # two sessions at once would take another 150 MB
                was.later = was.session
                self.go(was.close())
            if evo:
                os.makedirs(to.cwd, mode=0o700, exist_ok=True)
            self.dialog, self.claude_mode = to, True
            self.panel.state(mode=self._mode())
            log.info(tr("режим: %s", "mode: %s"), tr("Эволюция", "Evolution") if evo else tr("сессия из терминала", "session from a terminal") if to is self.live else tr("Клод", "Claude"))
            if start:
                self.opening = self.go(self._claude_open())
        if not quiet:
            self.say(self.teacher.greeting() if evo else tr("Клод слушает.", "Claude is listening."))
            self.phase("idle", "")
        return True

    def _leave_evo(self) -> None:
        """Evolution mode is over: close its session when it finishes what it has started."""
        d = self.evo
        if self.dialog is not d or self.claude_mode or d.busy:
            return
        self.dialog = self.talk
        if d.client:
            d.later = d.session
            self.go(d.close())
        if os.path.isdir(self.learned.dir):
            self.loop.run_in_executor(None, self.learned.commit, tr("правки в режиме эволюции", "changes in evolution mode"))

    async def _claude_open(self) -> None:
        d = self.dialog
        try:
            resume, d.later = d.later, ""
            await d.open(resume=resume) if resume and not d.client else await d.open()
        except Lost as e:
            self.live_gone(str(e))
        except Exception as e:
            log.error(tr("Claude Code не запустился: %r", "Claude Code did not start: %r"), e)
            self.note(tr("Claude Code не запустился", "Claude Code didn’t start"), "error")

    def claude_off(self) -> None:
        self.claude_mode = False
        log.info(tr("быстрый режим", "quick mode"))
        self.voice.stop()
        self.card("")
        self._leave_evo()
        if self.dialog is self.live:
            self.dialog = self.talk
            self.go(self.live.close())
        self.panel.state(mode=self._mode())
        self.phase("idle", tr("Быстрый режим", "Quick mode"), dim=True, hold=1.4)

    def live_gone(self, why: str = tr("Сессия закрыта", "The session is closed")) -> None:
        """The terminal was closed, or its window cannot be seen any more."""
        if self.dialog is self.live:
            on = self.claude_mode
            self.claude_off()
            if on:
                self.note(why)

    async def _opened(self) -> None:
        """Wait for the connection that has been started."""
        if self.opening:
            await asyncio.wait([self.opening])
            self.opening = None

    async def _begin(self, cwd: str, project: bool, words: str) -> None:
        """A new conversation in this folder. project: this is a project and not the common folder."""
        d = self.talk
        await self._opened()
        if d.busy:
            self.say(BUSY)
        elif self.claude_on(quiet=True, to=d, start=False):
            d.project = cwd if project else ""
            d.label = sessions.label(d.project, "")
            self.tag()
            self.card("")
            await d.open(cwd)
            self.say(words)

    async def _leave(self) -> None:
        d = self.talk
        if d.label and not d.busy:
            await d.close()
            d.cwd, d.project, d.label, d.later = self.common, "", "", ""

    async def _retitle(self) -> None:
        """Claude Code makes up the name of a conversation by itself once it has understood what it is about."""
        d = self.talk
        if d.label and d.session:
            s = await self.loop.run_in_executor(None, sessions.by_id, d.session)
            if s and s.title:
                d.label = sessions.label(d.project, s.title)
                self.tag()

    # ── continue a Claude Code session ────────────────────────────────────────
    async def join(self, a: dict) -> Done:
        """The one on the screen, the named one or the last one. If it is open in a terminal, right there; if saved, with our own connection.
        lost: there is no such session, and something else may have been meant."""
        def look():
            clients, mons = hj("clients") or [], hj("monitors") or []
            return sessions.opened(clients), sessions.on_screen(clients, mons)

        async def old(limit: int = 60) -> list[sessions.Session]:
            """Closed ones. An open one must not get here: it cannot be started a second time."""
            got = await self.loop.run_in_executor(None, sessions.saved, limit, (self.evo.cwd, *(s.id for s in now)))
            return [s for s in got if s.id != current]
        now, seen = await self.loop.run_in_executor(None, look)
        current = self.dialog.session if self.claude_mode else ""
        there = [s for s in now if s.window]               # the others cannot be talked to: their window cannot be found
        near = sorted((s for s in there if s.window["address"] in seen), key=lambda s: seen.index(s.window["address"]))
        do, pick, pool, question = a["do"], None, [], tr("Какую продолжить?", "Which one shall I continue?")
        if do == "screen":
            if near:
                side = {"left": (0, 1), "right": (0, -1), "top": (1, 1), "bottom": (1, -1)}.get(a["side"])
                pick = min(near, key=lambda s: s.window["at"][side[0]] * side[1]) if side else near[0]
            elif len(there) == 1:                          # only one is open, even if on another workspace: that is the one
                pick = there[0]
            else:
                pool, question = there or await old(), tr("На экране нет сессии Клода. Какую продолжить?", "There’s no Claude session on the screen. Which one shall I continue?")
        elif do == "last":
            past = await old()
            pick = next((s for s in past if a["any"] or s.voice), None) or next(iter(past), None)
        elif do == "new":
            path = a["path"]
            if not path:
                pool = list(dict.fromkeys(s.project for s in now + await old() if s.project))[:4]      # projects worked on recently
                got = await self.ask(tr("Не расслышала название проекта. Какой открыть?", "I didn’t catch the project’s name. Which one shall I open?"), [sessions.plain_name(x) for x in pool])
                if not got or yesno(got) is False:
                    return Done()
                i = choice(got, [sessions.plain_name(x) for x in pool])
                p = await self.loop.run_in_executor(None, sessions.find_project, got) if i is None else None
                path = pool[i] if i is not None else p.path if p else ""
            if not path:
                self.say(tr("Не поняла, какой проект.", "I didn’t get which project."))
                return Done()
            return await self._terminal(path, a["text"], seen)
        elif do == "named":
            where = a.get("in", "")
            pick = next(iter(sessions.rank(a["name"], now + await old(), where)), None)
            if pick is None:                               # old names take longer to read, so only now
                pick = next(iter(sessions.rank(a["name"], await old(500), where)), None)
            if pick is None and a["project"] and (p := await self.loop.run_in_executor(None, sessions.find_project, a["name"])):
                return await self._terminal(p.path, a["text"], seen)
            if pick is None and (self.claude_mode or not a["sure"]):
                return Done(False, lost=True)
            if pick is None:
                pool, question = there + await old(), tr("Такой сессии не нашла. Какую продолжить?", "I couldn’t find that session. Which one shall I continue?")
        else:
            pool = there if do == "list" and there else [s for s in there if s.id != current] + await old()
            question = tr("Сейчас ни одна не открыта. Какую из прошлых продолжить?", "None are open right now. Which of the earlier ones shall I continue?") if do == "list" and not there else question
        if pick is None:
            pool = pool[:4]                                # the names are read aloud
            if not pool:
                self.say(tr("Не нашла ни одной сессии Клода.", "I couldn’t find any Claude sessions."))
                return Done()
            names = [s.label or tr("Новая сессия", "New session") for s in pool]
            got = await self.ask(question, names)
            if not got or yesno(got) is False:
                return Done()
            i = choice(got, names)
            pick = pool[i] if i is not None else next(iter(sessions.rank(got, now + await old())), None)
            if pick is None:
                self.say(tr("Не поняла, какую.", "I didn’t get which one."))
                return Done()
        if a.get("win") and not pick.pid:
            return await self._terminal(pick.cwd, a["text"], seen, pick)
        return await self._connect(pick, a["text"], quietly=pick in near and do == "screen", seen=seen)

    async def _titled(self, name: str) -> dict | None:
        """“Open double click on the file name”: there is no such button, but there is such a session."""
        s = await self.loop.run_in_executor(None, lambda: sessions.titled(name, sessions.opened(full=False) + sessions.saved(60, (self.evo.cwd,))))
        return {"do": "named", "name": s.title, "side": "", "text": "", "any": False, "project": False, "sure": True, "win": True} if s else None

    async def _terminal(self, cwd: str, text: str, seen: list[str], old: sessions.Session | None = None) -> Done:
        """Open Claude Code in a terminal window and talk to it right away. old: a saved session, otherwise a new one in the folder cwd."""
        name = tr(f"сессию «{old.title.rstrip('.')}»", f"the session “{old.title.rstrip('.')}”") if old else tr("проект ", "the project ") + sessions.plain_name(cwd)
        was = {s.pid for s in await self.loop.run_in_executor(None, lambda: sessions.opened(full=False))}
        self.phase("act", tr("Открываю ", "Opening ") + name)
        await self.actor.h(launch, ["kitty", "--directory", cwd, "claude", *(["--resume", old.id] if old else [])])
        log.info(tr("открываю в терминале: %s", "opening in a terminal: %s"), self.veil(name))
        if self.claude_mode and self.dialog is not self.live and self.dialog.busy:
            self.say(tr(f"Открыла {name}. Голосом пока остаюсь в прежнем разговоре: он ещё не закончен.", f"I’ve opened {name}. By voice I’m staying in the previous conversation for now: it isn’t finished yet."))
            return Done()
        end, new = time.monotonic() + OPENING, None
        while new is None and time.monotonic() < end:
            await asyncio.sleep(0.2)
            now = await self.loop.run_in_executor(None, lambda: sessions.opened(hj("clients") or [], full=False))
            new = next((s for s in now if s.pid not in was and s.window and s.status and (s.id == old.id if old else os.path.realpath(s.cwd) == os.path.realpath(cwd))), None)
        if new is None:                                    # for example, Claude Code is asking whether to trust the folder
            self.say(tr(f"Открыла {name}, но голос к окну не подключился. Посмотри на него и скажи: продолжи эту сессию.", f"I’ve opened {name}, but couldn’t connect to its window by voice. Take a look at it and say: continue this session."))
            return Done()
        new.project, new.title = (old.project, new.title or old.title) if old else (cwd, new.title)
        return await self._connect(new, text, True, [*seen, new.window["address"]], tr(f"Открыла {name}.", f"I’ve opened {name}.") + ("" if old else tr(" Что делаем?", " What shall we do?")))

    async def _connect(self, s: sessions.Session, text: str, quietly: bool, seen: list[str], words: str = "") -> Done:
        """quietly: it is clear which session this is, do not say its name. words: what to say instead of “Continuing”."""
        d = self.live if s.pid else self.talk
        await self._opened()
        if d is self.talk and d.busy:
            self.say(BUSY)
            return Done(False, note=TAKEN)
        if not self.claude_on(quiet=True, to=d, start=False):
            return Done(False, note=TAKEN)
        log.info(tr("продолжаю сессию: %s", "continuing a session: %s"), tr("открытую в терминале", "open in a terminal") if s.pid else tr("сохранённую", "saved"))
        self.card("")
        try:
            if s.pid:
                await d.attach(s)
                self.tag()
                if d.s.window["address"] not in seen:
                    await self.actor.h(self.desk.focus, d.s.window)
            else:
                d.project, d.label = s.project, s.label
                self.tag()
                self.phase("think", tr("Подключаюсь", "Connecting"), dim=True)
                await d.open(s.cwd, resume=s.id)
                d.intro = "" if s.voice else d.rules()
        except Exception as e:
            if not isinstance(e, Lost):
                log.error(tr("сессия не продолжилась: %r", "the session did not continue: %r"), e)
            why = str(e) if isinstance(e, Lost) else tr("Не удалось продолжить эту сессию.", "I couldn’t continue this session.")
            self.claude_off()
            self.say(why)
            return Done(False, note=why)
        self.phase("idle", "")
        if text:
            await self.to_claude(text)
        elif d is self.talk or d.s.status != "waiting":    # it is waiting for an answer: its question will be said by itself
            self.say(words or (tr("Продолжаем.", "Let’s continue.") if quietly or not s.title else tr("Продолжаем", "Continuing") + f": {s.title.rstrip('.')}.") + (tr(" Она ещё работает.", " It’s still working.") if s.pid and d.turn else ""))
        return Done()

    async def to_claude(self, text: str, sketch: Sketch | None = None) -> None:
        w = norm(text)
        await self._opened()
        if (c := self.grammar.about_session(text)) and not (await self.join(c.a)).lost:
            return
        if T.ANEW.fullmatch(w):
            d, anew = self.dialog, tr("Начали заново.", "A fresh start.")
            if d is self.evo:
                await d.open(d.cwd)
                self.say(anew)
            else:
                await self._begin(d.cwd, bool(d.project), anew)
            return
        if T.TERMINAL.fullmatch(w):
            if self.dialog is self.live:                   # it is there anyway
                await self.actor.h(self.desk.focus, self.live.s.window)
                return
            sid, cwd = self.dialog.session, self.dialog.cwd
            await self.dialog.close()
            self.claude_off()
            launch(["kitty", "--directory", cwd, "claude", *(["--resume", sid] if sid else [])])
            return
        if self.dialog is self.live and self.live.rest and T.READ_ON.fullmatch(w):
            part, self.live.rest = brief(self.live.rest, 1200)
            self.hushed = False
            self.say(part)
            return
        self.hushed = False
        try:
            if self.dialog is not self.live and T.DEEPER.fullmatch(w):
                await self.dialog.set_effort("high")
                self.say(tr("Хорошо, буду думать дольше.", "OK, I’ll think longer."))
                return
            if self.dialog is not self.live and T.FASTER.fullmatch(w):
                await self.dialog.set_effort("low")
                self.say(tr("Хорошо, отвечаю быстрее.", "OK, I’ll answer faster."))
                return
            if m := T.MODEL.fullmatch(w):
                await self.dialog.set_model(T.MODELS.get(m[1], m[1]))
                self.say(tr("Переключилась.", "Switched."))
                return
            self.phase("think", text, dim=True)
            await self.dialog.send(text + (await self.loop.run_in_executor(None, sketch.for_claude) if sketch else ""))
            self.loop.call_later(3.0, self._hold_on, self.dialog.t_sent)
            if self.dialog is self.live and self.live.queued:
                self.voice.say(tr("Передала.", "Passed on."))
            if self.dialog is self.talk:
                self.loop.call_later(2.5, lambda: self.go(self._retitle()))
        except Lost as e:                                  # the session in the terminal did not hear it
            self.phase("idle", "")
            self.say(str(e))
        except Exception as e:
            log.error(tr("Клод: %r", "Claude: %r"), e)
            self.note(tr("Не удалось передать Клоду", "Couldn’t pass it to Claude"), "error")

    def _hold_on(self, sent: float) -> None:
        """Claude has been thinking for more than three seconds: show by voice that the request was heard."""
        d = self.dialog
        if d.busy and d.t_sent == sent and not d.first_ms and not self.hushed and not self.voice.speaking and self.answer is None and self.ears.u is None:
            self.fillers.append(self.fillers.pop(0))
            self.voice.say(self.fillers[-1])

    def say_delta(self, t: str) -> None:
        if not self.hushed:
            self.voice.feed(t)

    def say_flush(self) -> None:
        if not self.hushed:
            self.voice.flush()

    def card(self, text: str, new: bool = False) -> None:
        if new or not text:
            self.card_read = 0
            self.panel.read(0 if self.voice.enabled and not self.hushed else 1 << 20)
        self.card_text = text
        self.panel.card(text)
        if text and self.panel.state_now.get("line"):
            self.panel.state(line="")

    def claude_state(self, busy: bool, seconds: float = 0) -> None:
        if busy:
            return
        log.info(tr("⏱ Клод: первое слово через %.0f мс, ход %.1f с", "⏱ Claude: first word after %.0f ms, turn %.1f s"), self.dialog.first_ms, seconds)
        log.debug(tr("ответ Клода: %s", "Claude’s answer: %s"), self.veil(self.dialog.last_text.replace("\n", " ")[:200]))
        self.last_used = time.monotonic()
        self._leave_evo()
        if self.dialog is self.talk:
            self.go(self._retitle())
        if not self.voice.speaking and not self.voice.pending:
            self.phase("idle", "")
        if seconds > 45 and not self.awake:                # it finished while everyone was asleep
            launch(["notify-send", tr("Клод закончил", "Claude has finished"), (self.dialog.last_text or tr("Готово", "Done"))[:200]])

    # ── eyes and hands for Claude (the desk tools) ────────────────────────────
    async def look(self) -> tuple[str, bytes | None]:
        self._desk_task = Task(self.actor, self.pilot, self, "always")
        try:
            return await self._desk_task.context(tr("Экран пользователя сейчас:", "The user's screen now:"), True)
        except Exception as e:
            return tr("Не удалось посмотреть", "Could not take a look") + f": {e}", None

    async def act(self, commands: str) -> str:
        t = getattr(self, "_desk_task", None)
        if t is None:
            t = self._desk_task = Task(self.actor, self.pilot, self, "always")
            await t.context("", False)
        return await t.script(commands)


def _born() -> float:
    """When this process started (by the clock since the laptop was turned on)."""
    return int(open("/proc/self/stat").read().rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")


class PrivateLog(logging.handlers.RotatingFileHandler):
    """The log holds the person's words: a new file after an overflow can also be read only by them."""

    def _open(self):
        return open(self.baseFilename, self.mode, encoding=self.encoding, opener=lambda p, f: os.open(p, f, 0o600))


def setup_log() -> None:
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    os.chmod(STATE, 0o700)
    h = PrivateLog(os.path.join(STATE, "vibedive.log"), maxBytes=600_000, backupCount=1, encoding="utf-8")
    os.chmod(os.path.join(STATE, "vibedive.log"), 0o600)
    h.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(levelname).1s %(message)s", "%d.%m %H:%M:%S"))
    log.addHandler(h)
    log.setLevel(logging.DEBUG if os.environ.get("VIBEDIVE_DEBUG") else logging.INFO)


def run(first: str = "start") -> None:
    if load()["claude"]["api_key"]:
        keep_key()
    for k in [k for k in os.environ if k.startswith(tuple(STRIP_ENV))]:      # so that Claude uses the subscription and not the key
        del os.environ[k]
    ctypes.CDLL("libc.so.6").prctl(15, b"vibedive", 0, 0, 0)           # the name in the list of processes instead of “python”
    setup_log()
    os.makedirs(RUN, mode=0o700, exist_ok=True)
    pid = os.path.join(RUN, "pid")
    with open(pid, "w") as f:
        f.write(str(os.getpid()))

    async def life() -> None:
        """We leave right from here: before closing, asyncio waits for all tasks, and a program started at the last moment would hold it forever."""
        code, d = 1, None                                  # bin/vibedive will see the error and tell the user
        try:
            d = Daemon()
            await d.main(first)
            code = 0
        except Exception:
            log.exception(tr("упал", "crashed"))
        finally:
            for f in ("pid", "ctl", "ready"):
                if os.path.exists(os.path.join(RUN, f)):
                    os.unlink(os.path.join(RUN, f))
            if d and d.again:
                subprocess.Popen([f"{ROOT}/bin/vibedive", "start"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            os._exit(code)                                 # sound threads do not hold it either
    asyncio.run(life())


__all__ = ["Daemon", "json", "run", "subprocess", "sys"]
