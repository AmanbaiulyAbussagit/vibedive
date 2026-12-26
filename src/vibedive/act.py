"""The performer: a parsed command → an action on the computer."""

from __future__ import annotations

import asyncio
import datetime as dt
import glob
import os
import re
import shlex
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .ax import CLICKABLE, Ax, El
from .config import ROOT, tied, xdg
from .desk import HOME, Desk, DeskError, dispatch, hypr, launch, run, switch_layout, wait_window
from .grammar import Cmd
from .lang import RU, label_score, tr
from .names import BROWSER_IDS, SEARCH, Names, search_url
from .pilot import clean_env
from .safety import question, risk_of

PLAYERS = re.compile(r"spotify|яндекс.?музык|yandex.?music|(?:vk|вк) музык|vk music|apple music|youtube music|deezer|soundcloud", re.I)
BROWSERS = BROWSER_IDS
TERMINALS = {"kitty", "alacritty", "foot"}
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
DAYS = "понедельник вторник среда четверг пятница суббота воскресенье".split()
EN_MONTHS = "January February March April May June July August September October November December".split()      # not strftime: it speaks the language of the system
EN_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


def plural(n: int, one: str, few: str, many: str, en: str = "") -> str:
    """A number with a word. en is the English word in the singular."""
    n = abs(int(n))
    if not RU:
        return f"{n} {en}{'s' * (n != 1)}"
    w = one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many
    return f"{n} {w}"


def kitty_maps(path: str = "", depth: int = 0) -> dict[str, str]:
    """The person's own shortcuts in kitty: keys → action, the last one wins, included files count too."""
    if not path:
        folder = os.environ.get("KITTY_CONFIG_DIRECTORY") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or f"{HOME}/.config", "kitty")
        path = os.path.join(folder, "kitty.conf")
    maps: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return maps
    for x in lines:
        word, _, rest = x.strip().partition(" ")
        rest = rest.strip()
        if word == "map" and not rest.startswith("--"):          # with options the shortcut works only in some windows
            keys, _, action = rest.partition(" ")
            maps[keys.lower().replace("control+", "ctrl+")] = action.strip()
        elif word == "include" and rest and depth < 5:
            maps |= kitty_maps(os.path.join(os.path.dirname(path), os.path.expandvars(os.path.expanduser(rest))), depth + 1)
    return maps


def clipboard_keys(app: str, key: str) -> list[str]:
    """What copies (c) or pastes (v) in this app. In a terminal plain Ctrl+C interrupts the program, unless kitty is set up to copy with it."""
    own = {"c": "copy_to_clipboard", "v": "paste_from_clipboard"}[key]
    if app not in TERMINALS or app == "kitty" and kitty_maps().get(f"ctrl+{key}", "").startswith(own):
        return ["ctrl", key]
    return ["ctrl", "shift", key]


@dataclass
class Done:
    ok: bool = True
    say: str = ""        # say aloud
    note: str = ""       # show in the pill (why it failed and so on)
    lost: bool = False   # what was needed is not on the screen: a model can take over


class Actor:
    def __init__(self, desk: Desk, ax: Ax, names: Names, on_click=None, on_timer=None):
        self.desk, self.ax, self.names = desk, ax, names
        self.pool = ThreadPoolExecutor(1, "hands")
        self.on_click = on_click or (lambda x, y: None)
        self.on_timer = on_timer or (lambda text: None)
        self.confirm = None                                         # ask aloud: confirm(question) → bool
        self.numbered: list[El] = []
        self.timers: dict[asyncio.Task, tuple[float, str]] = {}      # when it rings (by the clock that runs during sleep too) and what it is called
        self.pulls: set[asyncio.Task] = set()                       # output of learned programs
        self.ready: tuple[float, str, list[El]] = (0, "", [])       # elements read ahead of time

    async def h(self, fn, *a):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *a)

    # ── read the window's elements ahead of time, while the person is still talking ──────────────────────────
    async def prefetch(self) -> None:
        w = await self.h(self.desk.active)
        els = await self.ax.elements(w)
        self.ready = (time.monotonic(), w["address"] if w else "", els)

    async def fresh(self, max_age: float = 0.6) -> tuple[dict | None, list[El]]:
        w = await self.h(self.desk.active)
        at, addr, els = self.ready
        if not w:
            return None, []
        if addr == w["address"] and time.monotonic() - at < max_age and els:
            return w, els
        els = await self.ax.elements(w)
        self.ready = (time.monotonic(), w["address"], els)
        return w, els

    # ── carrying out ───────────────────────────────────────────────────────────
    async def run(self, c: Cmd) -> Done:
        try:
            ok, why = await self.h(self.desk.visible)
            if not ok and c.op not in ("vol", "media", "timer", "sys"):
                return Done(False, note=tr("Не выполняю", "Can’t do that") + f": {why}")
            return await getattr(self, "do_" + c.op)(c.a) or Done()
        except (DeskError, OSError, asyncio.TimeoutError) as e:
            return Done(False, note=tr("Не получилось", "That didn’t work") + f": {str(e)[:120]}")

    async def do_open(self, a: dict) -> Done:
        kind = a["kind"]
        if kind == "search":
            return await self._url(SEARCH[a["name"]][1])
        if kind == "site" and a.get("browser"):
            if a.get("ws"):
                await self.h(self.desk.workspace, a["ws"])
            await self.h(launch, ["gtk-launch", a["browser"], a["id"]])
            return Done()
        if a.get("ws"):
            return await self._open_there(a)
        if kind == "app":
            t = next((t for t in self.names.items if t.kind == "app" and t.id == a["id"]), None)
            cls = t.classes if t else [a["id"]]
            how = await self.h(self.desk.open_app, a["id"], cls, a.get("new", False))
            if how == "launch":
                await self.h(wait_window, self.desk, cls, 5)
        elif kind == "folder":
            await self.h(self.desk.open_path, a["id"])
        else:
            if a.get("back") and await self._tab_by_title(a["title"]):
                return Done()
            await self._url(a["id"])
        return Done()

    async def _open_there(self, a: dict) -> Done:
        """“… on a new workspace”: move an app that is open there, open the rest there anew."""
        t = next((t for t in self.names.items if t.kind == a["kind"] and t.id == a["id"]), None)
        web = a["kind"] == "site"
        if a["kind"] == "app" and t and not web and not a.get("new") and not {c.lower() for c in t.classes} & TERMINALS:
            if ws := await self.h(self.desk.app_windows, t.classes):
                await self.h(self.desk.focus, ws[0])
                await self.h(self.desk.move_window, a["ws"])
                return Done()
        await self.h(self.desk.workspace, a["ws"])
        if web:
            return await self._appears(self.desk.new_window, a["id"] if a["kind"] == "site" else "")
        return await self.do_open({**{k: v for k, v in a.items() if k != "ws"}, "new": True})

    async def _appears(self, fn, *args, timeout: float = 6) -> Done:
        """Do it and wait for the new window."""
        was = {w["address"] for w in await self.h(self.desk.windows)}
        await self.h(fn, *args)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            w = await self.h(self.desk.active)
            if w and w["address"] not in was:
                return Done()
            await asyncio.sleep(0.04)
        return Done(False, note=tr("Окно не появилось", "The window didn’t open"))

    async def do_window(self, a: dict) -> Done:
        """One more window of the named app or, if none is named, of the one in front."""
        aid, cls = a.get("id", ""), await self.app()
        t = next((t for t in self.names.items if t.kind == "app" and (t.id == aid if aid else cls in {c.lower() for c in t.classes})), None)
        if cls and not aid and not t and cls not in BROWSERS:
            return Done(False, note=tr("Не знаю, как открыть ещё одно такое окно", "I don’t know how to open another window of this app"))
        if a.get("ws"):
            await self.h(self.desk.workspace, a["ws"])
        if t is None:
            return await self._appears(self.desk.new_window)
        return await self._appears(self.desk.open_app, t.id, t.classes, True)

    async def script(self, line: str, args: list[str], cwd: str, limit: float = 60) -> Done:
        """The program of a learned command. What it prints is said aloud."""
        p = await asyncio.create_subprocess_exec(*tied(["sh", "-c", line, "vibedive", *args]), cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, start_new_session=True,
                                                 env={**clean_env(), "VIBEDIVE": f"{ROOT}/bin/vibedive"})
        out, err = bytearray(), bytearray()

        async def pull(f, buf: bytearray) -> None:
            while b := await f.read(65536):
                buf += b

        async def gone() -> int:                               # p.wait() would also wait for whatever the program has left running
            while p.returncode is None:
                await asyncio.sleep(0.01)
            return p.returncode
        pulls = {asyncio.create_task(pull(p.stdout, out)), asyncio.create_task(pull(p.stderr, err))}
        self.pulls |= pulls                                    # keep reading so that a program left running does not trip over a closed output
        for t in pulls:
            t.add_done_callback(self.pulls.discard)
        try:
            code = await asyncio.wait_for(gone(), limit)
            await asyncio.wait(pulls, timeout=0.15)
        except (asyncio.TimeoutError, asyncio.CancelledError) as e:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            if isinstance(e, asyncio.CancelledError):
                raise
            return Done(False, note=tr("Не закончила за ", "Didn’t finish in ") + plural(limit, "секунду", "секунды", "секунд", "second"))
        said, why = (b.decode(errors="replace").strip() for b in (out, err))
        if code:
            return Done(False, note=((why or said).splitlines() or [tr("ошибка, код", "error, code") + f" {code}"])[-1][:160])
        return Done(say=said[:1500])

    async def _url(self, url: str) -> Done:
        before = await self.h(self.desk.active)
        await self.h(self.desk.open_url, url)
        for _ in range(60):                    # return once the browser is in front
            w = await self.h(self.desk.active)
            if w and w["class"].lower() in BROWSERS and (not before or w["address"] != before["address"] or w["title"] != before["title"]):
                break
            await asyncio.sleep(0.05)
        return Done()

    async def _tab_by_title(self, title: str) -> bool:
        for w in await self.h(self.desk.windows):
            if w["class"].lower() not in BROWSERS:
                continue
            for e in await self.ax.elements(w, [37]):
                if label_score(title, e.name) >= 0.8:
                    await self.h(self.desk.focus, w)
                    await self._tap(e.x, e.y)
                    return True
        return False

    async def do_close(self, a: dict) -> Done:
        if a["kind"] == "app":
            t = next((t for t in self.names.items if t.kind == "app" and t.id == a["id"]), None)
            ws = await self.h(self.desk.app_windows, t.classes if t else [a["id"]])
            if ws:
                await self.h(self.desk.close, ws[0])
                return Done()
        w = await self.h(self.desk.active)
        if w and w["class"].lower() in BROWSERS and label_score(a["title"], w["title"]) > 0.6 or await self._tab_by_title(a["title"]):
            await self.h(self.desk.hands.key, ["ctrl", "w"])
            return Done()
        return Done(note=a["title"] + tr(" не открыт", " isn’t open"))              # nothing to close is not an error: the rest of the phrase goes on

    async def do_search(self, a: dict) -> Done:
        url = search_url(a["where"], a["q"])
        if a.get("here") and await self.app() in BROWSERS:         # the site has just been opened by this very phrase
            await self.h(self.desk.hands.key, ["ctrl", "l"])
            await asyncio.sleep(0.05)
            await self.h(self.desk.hands.type, url)
            await self.h(self.desk.hands.key, ["Return"])
            return Done()
        return await self._url(url)

    async def do_play(self, a: dict) -> Done:
        """Straight to the first YouTube video: faster than opening the results and clicking."""
        import httpx
        w = await self.h(self.desk.active)
        if w and PLAYERS.search(f"{w['class']} {w['title']}"):       # a player is open: search inside it, Claude will do that
            return Done(False)
        url = search_url("youtube", a["q"])
        try:
            async with httpx.AsyncClient(timeout=2.5, headers={"Accept-Language": tr("ru", "en"), "User-Agent": "Mozilla/5.0"}) as c:
                page = (await c.get(url)).text
            m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
            if m:
                url = f"https://www.youtube.com/watch?v={m[1]}"
        except httpx.HTTPError:
            pass
        return await self._url(url)

    async def do_win(self, a: dict) -> Done:
        d, do = self.desk, a["do"]
        if a.get("id"):                                             # “move Telegram to this workspace”
            t = next((t for t in self.names.items if t.kind == "app" and t.id == a["id"]), None)
            ws = await self.h(d.app_windows, t.classes if t else [a["id"]])
            if not ws:
                return Done(False, note=a["title"] + tr(" не открыт", " isn’t open"))
            if a["to"] == "here":
                await self.h(d.bring, ws[0])
                return Done()
            await self.h(d.focus, ws[0])
        await self.h({"close": d.close, "minimize": d.minimize, "restore": d.restore, "float": d.float,
                      "fullscreen": lambda: d.fullscreen(True), "unfullscreen": lambda: d.fullscreen(False),
                      "next": d.cycle, "prev": lambda: d.cycle(True), "focus": lambda: d.focus_dir(a["dir"]),
                      "move": lambda: d.move_window(a["to"])}[do])
        return Done()

    async def do_ws(self, a: dict) -> Done:
        await self.h(self.desk.workspace, a["n"] if a["do"] == "n" else a["do"])
        return Done()

    async def app(self) -> str:
        w = await self.h(self.desk.active)
        return w["class"].lower() if w else ""

    async def do_tab(self, a: dict) -> Done:
        app, k, do = await self.app(), self.desk.hands.key, a["do"]
        if app in TERMINALS:
            keys = {"new": ["ctrl", "shift", "t"], "close": ["ctrl", "shift", "q"], "next": ["ctrl", "shift", "Right"], "prev": ["ctrl", "shift", "Left"]}.get(do)
            if keys:
                await self.h(k, keys, a.get("n", 1) if do == "close" else 1)
                return Done()
        if app not in BROWSERS and do in ("new", "reopen", "next", "prev", "n", "addr"):
            for w in await self.h(self.desk.windows):
                if w["class"].lower() in BROWSERS:
                    await self.h(self.desk.focus, w)
                    break
            else:
                if do == "new":
                    await self.h(self.desk.new_window)
                    return Done()
                return Done(False, note=tr("Браузер не открыт", "The browser isn’t open"))
        n = a.get("n", 1)
        keys = {"new": ["ctrl", "t"], "close": ["ctrl", "w"], "reopen": ["ctrl", "shift", "t"], "next": ["ctrl", "Tab"],
                "prev": ["ctrl", "shift", "Tab"], "reload": ["ctrl", "r"], "back": ["alt", "Left"], "forward": ["alt", "Right"],
                "addr": ["ctrl", "l"], "n": ["ctrl", "9" if n == -1 or n > 8 else str(n)]}[do]
        await self.h(k, keys, min(n, 20) if do == "close" else 1)
        return Done()

    async def do_find(self, a: dict) -> Done:
        await self.h(self.desk.hands.key, ["ctrl", "f"])
        if a["q"]:
            await asyncio.sleep(0.08)
            await self.h(self.desk.hands.type, a["q"])
            await self.h(self.desk.hands.key, ["Return"])
        return Done()

    async def do_scroll(self, a: dict) -> Done:
        w = await self.h(self.desk.active)
        hands = self.desk.hands
        if "to" in a:
            keys = ["ctrl", "shift", "Home" if a["to"] == "top" else "End"] if w and w["class"].lower() in TERMINALS else ["ctrl", "Home" if a["to"] == "top" else "End"]
            await self.h(hands.key, keys)
            return Done()
        if w:                                   # the wheel scrolls whatever is under the pointer
            (x, y), (ww, wh) = w["at"], w["size"]
            cx, cy = await self.h(hands.cursor)
            if not (x <= cx < x + ww and y <= cy < y + wh):
                await self.h(hands.move, x + ww / 2, y + wh / 2)
        dy, dx = a.get("dy", 0), a.get("dx", 0)
        for _ in range(abs(dy) or abs(dx)):
            await self.h(hands.scroll, (dy > 0) - (dy < 0), (dx > 0) - (dx < 0))
            await asyncio.sleep(0.012)
        return Done()

    async def do_key(self, a: dict) -> Done:
        await self.h(self.desk.hands.key, a["keys"], a.get("times", 1))
        return Done()

    async def do_copy(self, a: dict) -> Done:
        app = await self.app()
        if a.get("all") and app not in TERMINALS:
            await self.h(self.desk.hands.key, ["ctrl", "a"])
            await asyncio.sleep(0.03)
        await self.h(self.desk.hands.key, clipboard_keys(app, "c"))
        return Done()

    async def do_paste(self, a: dict) -> Done:
        await self.h(self.desk.hands.key, clipboard_keys(await self.app(), "v"))
        return Done()

    async def do_clear(self, a: dict) -> Done:
        if await self.app() in TERMINALS:
            await self.h(self.desk.hands.key, ["ctrl", "u"])
        else:
            await self.h(self.desk.hands.key, ["ctrl", "a"])
            await self.h(self.desk.hands.key, ["BackSpace"])
        return Done()

    async def ensure_field(self) -> None:
        """There is no cursor anywhere and the window has only one field: put the cursor there (this happens right after an app opens)."""
        w, els = await self.fresh(0.3)
        if not w or not els or any(e.focused and (e.field or e.role == 60) for e in els):
            return
        browser = w["class"].lower() in BROWSERS
        fields = [e for e in els if e.field and e.role != 40 and (e.web or not browser)]
        if len(fields) == 1 and not await self.ax.focus(fields[0]):
            await self._tap(fields[0].x, fields[0].y)

    async def do_type(self, a: dict) -> Done:
        if not await self.h(self.desk.active):
            return Done(False, note=tr("Нет окна, куда печатать", "There’s no window to type in"))
        await self.ensure_field()
        await self.h(self.desk.hands.type, a["text"])
        if a.get("enter"):
            await self.h(self.desk.hands.key, ["Return"])
        return Done()

    async def do_send(self, a: dict) -> Done:
        w, els = await self.fresh()
        btn = [(max(label_score(q, e.name) for q in ("отправить", "send", "отправить сообщение", "send message")), e) for e in els if e.role in (43, 62) and e.name]
        best = max(btn, key=lambda t: t[0], default=(0, None))
        if best[0] >= 0.86:
            await self._tap(best[1].x, best[1].y)
        else:
            await self.h(self.desk.hands.key, ["Return"])
        return Done()

    # ── clicking ──────────────────────────────────────────────────────────────
    async def _tap(self, x: float, y: float, btn: str = "left") -> None:
        self.on_click(x, y)
        await self.h(self.desk.hands.move, x, y)
        await self.h(self.desk.hands.click, "right" if btn == "right" else "left", 2 if btn == "double" else 1)

    async def locate(self, label: str) -> tuple[El | None, float]:
        """Where on the screen the element with this label is (for soft commands and quick clicks)."""
        w, els = await self.fresh()
        return await self.ax.find(label, w, els)

    async def do_click(self, a: dict) -> Done:
        if not a["label"]:
            x, y = await self.h(self.desk.hands.cursor)
            self.on_click(x, y)
            await self.h(self.desk.hands.click, "right" if a["btn"] == "right" else "left", 2 if a["btn"] == "double" else 1)
            return Done()
        e, score = await self.locate(a["label"])
        if not e:
            return Done(False, note=tr(f"Не вижу «{a['label']}»", f"I can’t see “{a['label']}”"))
        risk = risk_of(e.name)                                      # “delete” was said outright: do it; if it only sounds similar, ask
        if risk and (risk == "pay" or risk_of(a["label"]) != risk) and self.confirm and not await self.confirm(question(risk, e.name)):
            return Done(False, note=tr("Отменено", "Cancelled"))
        await self._tap(e.x, e.y, a["btn"])
        return Done()

    async def tap_el(self, e: El, w: dict) -> Done:
        """A button chosen by the model: dangerous ones only after a “yes”."""
        if not await self.ax.alive(e, w):
            return Done(False, note=tr("Экран изменился", "The screen has changed"))
        risk = risk_of(e.name)
        if risk and self.confirm and not await self.confirm(question(risk, e.name)):
            return Done(True, note=tr("Отменено", "Cancelled"))
        await self._tap(e.x, e.y)
        return Done()

    async def numbers(self) -> list[El]:
        w = await self.h(self.desk.active)
        self.numbered = (await self.ax.elements(w, CLICKABLE))[:99]
        return self.numbered

    async def do_pick(self, a: dict) -> Done:
        if not 1 <= a["n"] <= len(self.numbered):
            return Done(False, note=tr("Нет номера", "There’s no number") + f" {a['n']}")
        e = self.numbered[a["n"] - 1]
        await self._tap(e.x, e.y)
        return Done()

    # ── sound, brightness, system ───────────────────────────────────────────────
    async def do_vol(self, a: dict) -> Done:
        s = "@DEFAULT_AUDIO_SINK@"
        if "mute" in a:
            await self.h(run, "wpctl", "set-mute", s, "1" if a["mute"] else "0")
        else:
            arg = f"{a['set']}%" if "set" in a else f"{abs(a['d'])}%{'+' if a['d'] > 0 else '-'}"
            if "set" in a or a["d"] > 0:
                await self.h(run, "wpctl", "set-mute", s, "0")
            await self.h(run, "wpctl", "set-volume", "-l", "1", s, arg)
        return Done()

    async def do_bright(self, a: dict) -> Done:
        arg = f"{max(a['set'], 1)}%" if "set" in a else f"{abs(a['d'])}%{'+' if a['d'] > 0 else '-'}"
        await self.h(run, "brightnessctl", "-q", "-e4", "-n2", "set", arg)
        if self.desk.shell_minimize:
            await self.h(dispatch, 'hl.dsp.global("quickshell:osd-brightness")')
        return Done()

    async def do_media(self, a: dict) -> Done:
        if not await self.h(run, "playerctl", "-l"):
            return Done(False, note=tr("Сейчас ничего не играет", "Nothing is playing right now"))
        do = a["do"]
        if do == "seek":
            await self.h(run, "playerctl", "position", f"{abs(a['s'])}{'+' if a['s'] > 0 else '-'}")
        else:
            await self.h(run, "playerctl", {"pause": "pause", "play": "play", "next": "next", "prev": "previous"}[do])
        return Done()

    @staticmethod
    def _clock() -> float:
        return time.clock_gettime(time.CLOCK_BOOTTIME)              # a program's ordinary clock stands still while the laptop sleeps

    async def _timers(self, a: dict) -> Done:
        """“Cancel the timer”, “how much time is left”."""
        mine = [(t, *x) for t, x in self.timers.items() if not t.done()]
        if not mine:
            return Done(say=tr("Таймеров сейчас нет", "There are no timers"))
        if a["do"] == "left":
            def left(s: float) -> str:
                s = max(1, round(s))
                h, m = s // 3600, s % 3600 // 60
                parts = ([plural(h, "час", "часа", "часов", "hour")] * (h > 0) + [plural(m, "минута", "минуты", "минут", "minute")] * (m > 0)
                         + [plural(s % 60, "секунда", "секунды", "секунд", "second")] * (s < 600 and s % 60 > 0))
                return " ".join(parts)
            rows = [(end - self._clock(), what) for _, end, what in sorted(mine, key=lambda x: x[1])[:3]]
            return Done(say=left(rows[0][0]) if len(rows) == 1 else ". ".join(f"{what}: {left(s)}" for s, what in rows))
        gone = mine if a.get("all") else mine[-1:]
        for t, *_ in gone:
            t.cancel()
            self.timers.pop(t, None)
        what = gone[0][2]
        return Done(say=tr("Все таймеры отменены", "All timers cancelled") if len(gone) > 1 else tr(f"Отменено: {what[:1].lower()}{what[1:]}", f"Cancelled: {what if what[:1].isdigit() else what[:1].lower() + what[1:]}"))

    async def do_timer(self, a: dict) -> Done:
        if a.get("do"):
            return await self._timers(a)
        s, text = a["s"], a["text"]
        human = (plural(s // 3600, "час", "часа", "часов", "hour") if s >= 3600 and s % 3600 == 0 else
                 plural(s // 60, "минуту", "минуты", "минут", "minute") if s >= 60 and s % 60 == 0 else plural(s, "секунду", "секунды", "секунд", "second"))
        name = tr(f"Таймер на {human}", f"{human[:human.index(' ')]}-{human[human.index(' ') + 1:].rstrip('s')} timer")     # “5-minute timer”
        end = self._clock() + s

        async def wait():
            while (left := end - self._clock()) > 0:
                await asyncio.sleep(min(left, 20))
            await self.h(launch, ["notify-send", "-u", "critical", "VibeDive", text or tr(f"{name} закончился", f"Your {name} is done")])
            self.on_timer(text or tr(f"Время вышло: {human}", f"Time’s up: {human}"))
        t = asyncio.create_task(wait())
        self.timers[t] = end, tr(f"Напоминание «{text}»", f"Reminder “{text}”") if text else name
        t.add_done_callback(lambda t: self.timers.pop(t, None))
        return Done(say=tr(f"Напомню через {human}", f"I’ll remind you in {human}") if text else tr(name, f"Timer set for {human}"))

    async def do_sys(self, a: dict) -> Done:
        do, now = a["do"], dt.datetime.now()
        if do == "time":
            return Done(say=tr(f"{plural(now.hour, 'час', 'часа', 'часов')} {plural(now.minute, 'минута', 'минуты', 'минут')}", f"{now.hour % 12 or 12}:{now.minute:02} {'AM' if now.hour < 12 else 'PM'}"))
        if do == "date":
            return Done(say=tr(f"{DAYS[now.weekday()].capitalize()}, {now.day} {MONTHS[now.month - 1]}", f"{EN_DAYS[now.weekday()]}, {EN_MONTHS[now.month - 1]} {now.day}"))
        if do == "battery":
            for p in glob.glob("/sys/class/power_supply/BAT*"):
                n, st = open(p + "/capacity").read().strip(), open(p + "/status").read().strip()
                return Done(say=(plural(int(n), "процент", "процента", "процентов") if RU else f"{n} percent") + (tr(", заряжается", ", charging") if st == "Charging" else ""))
            return Done(False, note=tr("Батарея не найдена", "No battery found"))
        if do == "lock":
            await self.h(launch, ["loginctl", "lock-session"])
        elif do in ("shot", "shot-area"):
            await self.h(launch, screenshot(do == "shot"))
        elif do == "layout":
            await self.h(switch_layout, a["to"])
        elif do == "wifi":
            await self.h(run, "nmcli", "radio", "wifi", "on" if a["on"] else "off")
        elif do == "bt":
            await self.h(run, "bluetoothctl", "power", "on" if a["on"] else "off")
        elif do in ("suspend", "reboot", "poweroff"):
            await self.h(launch, ["systemctl", do])
        return Done()


def screenshot(full: bool) -> list[str]:
    """The user's own script ~/.local/bin/screenshot (area|full) if there is one, otherwise a file in Pictures and a copy in the clipboard."""
    if os.path.exists(own := f"{HOME}/.local/bin/screenshot"):
        return [own, *(["full"] if full else [])]
    shot = 'grim "$f"' if full else 'g=$(slurp) && grim -g "$g" "$f"'
    return ["sh", "-c", f'mkdir -p "$1"; f="$1/$(date +%Y-%m-%d_%H-%M-%S).png"; {shot} && wl-copy < "$f"; [ -f "$f" ] && notify-send -a VibeDive "$2" "$f"',
            "sh", xdg("PICTURES", "Pictures"), tr("Скриншот", "Screenshot")]


def shell_quote(s: str) -> str:
    return shlex.quote(os.path.expanduser(s))
