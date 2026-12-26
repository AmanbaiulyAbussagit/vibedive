"""The pilot: a permanent Claude session (on the subscription) that sees the screen and gives commands line by line.

The commands are carried out while the model is still writing them, so the first action begins
before the answer is finished. The process is kept open: an answer takes about 0.6–0.9 s.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field

from .lang import pack, tr

SYSTEM = pack("prompts").PILOT
LIMIT = tr("Лимит подписки Claude на сейчас закончился. Быстрые команды продолжают работать.", "Your Claude subscription limit has run out for now. Quick commands still work.")
LOGIN = tr("Claude просит войти в аккаунт. Открой терминал и набери claude.", "Claude needs you to log in. Open a terminal and type claude.")
FAULTS = (LIMIT, LOGIN)                                  # the person has to do something about this


def trouble(t: str) -> str:
    """An error of Claude Code in plain words."""
    if re.search("limit|лимит|429", t, re.I):
        return LIMIT
    if re.search("login|auth|401|403", t, re.I):
        return LOGIN
    return tr("Клод ответил ошибкой.", "Claude returned an error.")


STRIP_ENV = ["CLAUDE_CODE", "CLAUDECODE", "ANTHROPIC"]


def clean_env() -> dict[str, str]:
    """Without API keys in the environment: otherwise a paid key would be used instead of the subscription. With api_key = true the key stays (keep_key)."""
    return {k: v for k, v in os.environ.items() if not k.startswith(tuple(STRIP_ENV))}


def keep_key() -> None:
    if "ANTHROPIC" in STRIP_ENV:
        STRIP_ENV.remove("ANTHROPIC")


@dataclass
class Turn:
    first_ms: float = 0
    total_ms: float = 0
    text: str = ""
    error: str = ""
    ctx: int = 0
    lines: list[str] = field(default_factory=list)


class Pilot:
    def __init__(self, model: str = "sonnet", effort: str = "low", claude: str = "claude", max_ctx: int = 42000, web: bool = True, system: str = SYSTEM, extra=lambda: ""):
        self.extra = extra                                      # what to add to the brief at the start: the learned commands
        self.model, self.effort, self.claude, self.max_ctx, self.web, self.system = model, effort, claude, max_ctx, web, system
        self.proc: asyncio.subprocess.Process | None = None
        self.q: asyncio.Queue = asyncio.Queue()
        self.spare: asyncio.Task | None = None
        self.ctx = 0
        self.busy = False
        self.lock = asyncio.Lock()
        self.starting: asyncio.Task | None = None

    # ── the process ──────────────────────────────────────────────────────────────
    async def _spawn(self) -> tuple[asyncio.subprocess.Process, asyncio.Queue]:
        cwd = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "vibedive", "pilot")
        os.makedirs(cwd, exist_ok=True)
        tools = ["--tools", "WebSearch", "--allowedTools", "WebSearch"] if self.web else ["--tools", ""]
        p = await asyncio.create_subprocess_exec(
            self.claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--model", self.model, *tools, "--strict-mcp-config", "--setting-sources", "",
            "--no-session-persistence", "--system-prompt", self.system + self.extra(), "--effort", self.effort,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env=clean_env(), cwd=cwd, limit=16 * 1024 * 1024)
        q: asyncio.Queue = asyncio.Queue()

        async def pump():
            while line := await p.stdout.readline():
                try:
                    q.put_nowait(json.loads(line))
                except json.JSONDecodeError:
                    continue
            q.put_nowait({"type": "eof"})
        asyncio.create_task(pump())
        try:                                                    # warming up: the first turn is always slower, so let it happen before the first request
            await self._send(p, tr("Проверка связи. Ответь: done", "Connection check. Answer: done"))
            while True:
                d = await asyncio.wait_for(q.get(), 40)
                if d["type"] == "result":
                    if d.get("is_error"):
                        raise RuntimeError(str(d.get("result") or d.get("subtype"))[:200])
                    return p, q
                if d["type"] == "eof":
                    raise RuntimeError(tr("claude завершился при запуске", "claude exited while starting"))
        except BaseException:                                   # a failed start must not stay in memory
            if p.returncode is None:
                p.kill()
            raise

    @staticmethod
    async def _send(p, content) -> None:
        p.stdin.write((json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n").encode())
        await p.stdin.drain()

    async def start(self) -> None:
        if self.proc and self.proc.returncode is None:
            return
        if self.starting is None:
            self.starting = asyncio.create_task(self._start())
        try:
            await asyncio.shield(self.starting)
        finally:
            if self.starting and self.starting.done():
                self.starting = None

    async def _start(self) -> None:
        self.proc, self.q = await self._spawn()
        self.ctx = 0

    async def _rotate(self) -> None:
        """Old screenshots only slow it down: prepare a clean session and switch to it."""
        try:
            p, q = await self._spawn()
        except Exception:
            return
        async with self.lock:
            old, self.proc, self.q, self.ctx = self.proc, p, q, 0
        await self._kill(old)

    @staticmethod
    async def _kill(p) -> None:
        if p and p.returncode is None:
            try:
                p.stdin.close()
                await asyncio.wait_for(p.wait(), 2)
            except (asyncio.TimeoutError, OSError):
                p.kill()

    async def stop(self) -> None:
        if self.spare:
            self.spare.cancel()
        p, self.proc = self.proc, None
        await self._kill(p)

    # ── a turn ──────────────────────────────────────────────────────────────────
    async def turn(self, text: str, image: bytes | None, on_line, on_tool=None) -> Turn:
        """One turn. on_line(line) is called as the output comes; if it returns False, stop listening."""
        try:
            await self.start()
        except Exception as e:
            return Turn(error=trouble(str(e)) if str(e) else tr("Claude не отвечает", "Claude isn’t responding"))
        async with self.lock:
            self.busy = True
            res, t = Turn(), time.monotonic()
            try:
                content: list | str = text
                if image:
                    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(image).decode()}},
                               {"type": "text", "text": text}]
                while not self.q.empty():
                    self.q.get_nowait()
                await self._send(self.proc, content)
                buf, going = "", True
                while True:
                    d = await asyncio.wait_for(self.q.get(), 60)
                    kind = d["type"]
                    if kind == "eof":
                        res.error = tr("сессия Claude закрылась", "the Claude session has closed")
                        self.proc = None
                        break
                    if kind == "stream_event" and going:
                        ev = d["event"]
                        if ev.get("type") == "content_block_delta" and ev["delta"].get("type") == "text_delta":
                            buf += ev["delta"]["text"]
                            while "\n" in buf and going:
                                line, buf = buf.split("\n", 1)
                                going = await self._line(line, res, t, on_line)
                        elif ev.get("type") == "content_block_start" and "tool_use" in ev["content_block"].get("type", "") and on_tool:
                            on_tool(ev["content_block"].get("name", ""))
                        elif ev.get("type") == "content_block_stop" and buf.strip():
                            line, buf = buf, ""
                            going = await self._line(line, res, t, on_line)
                    elif kind == "result":
                        u = d.get("usage") or {}
                        self.ctx = res.ctx = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                        if d.get("is_error") and going:
                            res.error = trouble(str(d.get("result") or d.get("subtype")))
                        break
                    if not going and res.error == "":
                        await self.interrupt()
                        going = None                      # once; after that just read on until result
            except asyncio.CancelledError:
                await self.interrupt()
                await self._drain()                       # the lock is still ours: the tail will not get into the next turn
                raise
            except asyncio.TimeoutError:
                res.error = tr("Claude не отвечает", "Claude isn’t responding")
                p, self.proc = self.proc, None
                await self._kill(p)
            finally:
                self.busy = False
            res.total_ms = (time.monotonic() - t) * 1000
        if self.ctx > self.max_ctx and (self.spare is None or self.spare.done()):
            self.spare = asyncio.create_task(self._rotate())
        return res

    @staticmethod
    async def _line(line: str, res: Turn, t: float, on_line) -> bool:
        line = re.sub(r"^(?:[-*•`]+|\d+[.)])\s*", "", line.strip()).strip("`").strip()
        if not line:
            return True
        if not res.lines:
            res.first_ms = (time.monotonic() - t) * 1000
        res.lines.append(line)
        return await on_line(line) is not False

    async def interrupt(self) -> None:
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.stdin.write((json.dumps({"type": "control_request", "request_id": uuid.uuid4().hex, "request": {"subtype": "interrupt"}}) + "\n").encode())
                await self.proc.stdin.drain()
            except OSError:
                pass

    async def _drain(self) -> None:
        """Read the tail of an interrupted turn. If it cannot be read, change the session."""
        try:
            while (d := await asyncio.wait_for(self.q.get(), 3))["type"] not in ("result", "eof"):
                pass
            if d["type"] == "eof":
                self.proc = None
        except asyncio.TimeoutError:
            p, self.proc = self.proc, None
            await self._kill(p)


# ── parsing the lines ─────────────────────────────────────────────────────────────
KEYMAP = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape", "tab": "Tab", "space": "space", "backspace": "BackSpace",
          "delete": "Delete", "del": "Delete", "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next", "up": "Up", "down": "Down",
          "left": "Left", "right": "Right", "plus": "plus", "minus": "minus", "insert": "Insert", **{f"f{i}": f"F{i}" for i in range(1, 13)}}
MODMAP = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt", "shift": "shift", "super": "logo", "win": "logo", "cmd": "ctrl", "meta": "logo"}


QUOTES = " «»“”\"'"


def unquoted(t: str) -> str:
    """Remove the quotes around the whole line. In “Send to Dima: ‘I’ll be there at five’” the last one closes the words inside, so it stays."""
    t = t.strip()
    while len(t) > 1 and t[0] + t[-1] in ('""', "“”", "«»"):
        a, b, inner, depth = t[0], t[-1], t[1:-1], 0
        for ch in inner:
            depth += (ch == a) - (ch == b) if a != b else 0
            if depth < 0 or a == b == ch:
                return t
        t = inner.strip()
    return t


def parse_line(line: str) -> dict | None:
    """A line of the pilot → an action. None: an unclear line (skipped)."""
    m = re.match(r"(\w+)\s*(.*)", line, re.S)
    if not m:
        return None
    op, rest = m[1].lower(), m[2].strip()
    if op in ("click", "double", "right", "dclick", "rclick"):
        btn = {"double": "double", "dclick": "double", "right": "right", "rclick": "right"}.get(op, "left")
        rest = re.sub(r"^click\s+", "", rest)
        if p := re.match(r"#?(\d+(?:\.\d+)?)[ ,]+(\d+(?:\.\d+)?)(?:\s+(.*))?$", rest):
            return {"op": "click", "btn": btn, "x": float(p[1]), "y": float(p[2]), "label": (p[3] or "").strip(QUOTES)}
        if p := re.match(r"#?(\d+)\b\s*(.*)$", rest):
            return {"op": "click", "btn": btn, "n": int(p[1]), "label": p[2].strip(QUOTES)}
        return {"op": "click", "btn": btn, "label": rest.strip(QUOTES)} if rest else None
    if op == "type":
        t = rest[1:-1] if len(rest) > 1 and rest[0] + rest[-1] in ('""', "«»", "“”", "''") else rest
        return {"op": "type", "text": t.replace("\\n", "\n")} if t else None
    if op == "press":
        keys = []
        for k in re.split(r"\s*\+\s*|\s+", rest.lower()):
            if k in MODMAP:
                keys.append(MODMAP[k])
            elif k in KEYMAP or len(k) == 1:
                keys.append(KEYMAP.get(k, k))
            elif k:
                return None
        return {"op": "press", "keys": keys} if keys else None
    if op == "scroll":
        p = re.match(r"(up|down|left|right)?\s*(\d+)?", rest.lower())
        n = min(int(p[2] or 5), 60)
        return {"op": "scroll", **({"dx": n if p[1] == "right" else -n} if p[1] in ("left", "right") else {"dy": -n if p[1] == "up" else n})}
    if op == "drag" and len(v := re.findall(r"\d+(?:\.\d+)?", rest)) >= 4:
        return {"op": "drag", "p": [float(x) for x in v[:4]]}
    if op == "wait":
        n = re.search(r"\d+", rest)
        return {"op": "wait", "ms": min(int(n[0]) if n else 300, 5000)}
    if op in ("open", "url", "site", "say", "ask", "claude", "confirm", "do") and rest:
        return {"op": op, "text": unquoted(rest) if op != "say" else rest.strip(" \"")}
    if op in ("look", "done"):
        return {"op": op}
    return None
