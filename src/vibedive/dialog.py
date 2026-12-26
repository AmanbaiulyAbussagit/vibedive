"""The “Claude” mode: a live conversation with a full Claude Code session on your subscription.

It is an ordinary session (you can continue it in a terminal: claude --resume), only with
your voice in place of the keyboard. The answer is spoken sentence by sentence while Claude is still writing. Permissions and
Claude's questions are asked aloud. Through the desk tools it sees the screen and can control it.
"""

from __future__ import annotations

import asyncio
import base64
import os
import time

from .config import PROJECTS
from .grammar import choice, yesno
from .lang import pack, tr
from .pilot import clean_env, trouble

HOME = os.path.expanduser("~")
_words = pack("prompts")
VOICE, TOOLS = _words.VOICE, _words.TOOLS


class Dialog:
    """ui: status, say_delta, say_flush, say, card, confirm(question, detail, words=True) → bool | str,
    ask(question, options) → str | None, claude_state(busy), log.
    extra: a special brief for the session, more: its additional tools, dirs: more folders it may work in."""

    def __init__(self, ui, desk_tools=None, model: str = "", mode: str = "auto", effort: str = "", claude: str = "claude", gender: str = "женском",
                 extra: str = "", more=None, dirs: list[str] = ()):
        self.ui, self.tools, self.model, self.mode, self.effort, self.claude, self.gender = ui, desk_tools, model, mode, effort, claude, gender
        self.extra, self.more, self.dirs = extra, more, list(dirs)
        self.later = ""                                         # which conversation to continue at the next connection
        self.project = self.label = ""                          # the folder of the project and the label on the pill; empty: simply “Claude”
        self.intro = ""                                         # what to tell it together with the first phrase: the session was not started by voice
        self.client = None
        self.cwd = PROJECTS if os.path.isdir(PROJECTS) else HOME
        self.session = ""
        self.reader: asyncio.Task | None = None
        self.busy = False
        self.t_sent = 0.0
        self.first_ms = 0.0
        self.last_text = ""
        self.ready = asyncio.Event()
        self.opening: asyncio.Lock = asyncio.Lock()

    def _server(self):
        from claude_agent_sdk import create_sdk_mcp_server, tool
        t = self.tools

        @tool("look", tr("Снимок экрана пользователя, список окон и элементы активного окна с номерами", "A screenshot of the user's screen, the list of windows and the numbered elements of the active window"), {})
        async def look(args):
            text, jpeg = await t.look()
            out = [{"type": "text", "text": text}]
            if jpeg:
                out.insert(0, {"type": "image", "data": base64.b64encode(jpeg).decode(), "mimeType": "image/jpeg"})
            return {"content": out}

        @tool("act", tr("Действия на экране, по одному на строке: click N | click X Y подпись | double/right … | type текст | press ctrl+l | "
                        "scroll down 5 | open программа или известный сайт | url https://… | site название (адрес найдётся сам) | wait 300. N — номер из последнего look, X Y — пиксели снимка. "
                        "Отправку, удаление и оплату система сама подтвердит у пользователя.",
                        "Actions on the screen, one per line: click N | click X Y label | double/right … | type text | press ctrl+l | "
                        "scroll down 5 | open an app or a well-known site | url https://… | site name (the address is found automatically) | wait 300. N is a number from the last look, X Y are screenshot pixels. "
                        "The system itself will ask the user to confirm sending, deleting and paying."), {"commands": str})
        async def act(args):
            return {"content": [{"type": "text", "text": await t.act(args["commands"])}]}
        tools = [look, act, *(self.more() if self.more else [])]
        return create_sdk_mcp_server("desk", "1.0.0", tools), [f"mcp__desk__{x.name}" for x in tools]

    # ── the life of a session ─────────────────────────────────────────────────────────
    async def open(self, cwd: str | None = None, resume: str = "") -> None:
        async with self.opening:
            if self.client and not cwd and not resume:
                return
            await self._close()
            import warnings

            from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, CanUseToolShadowedWarning
            warnings.simplefilter("ignore", CanUseToolShadowedWarning)       # the desk tools ask by themselves
            self.cwd, self.session, self.intro = cwd or self.cwd, resume, ""
            env = {k: v for k, v in clean_env().items() if k not in os.environ}
            server, allowed = self._server() if self.tools else (None, [])
            o = ClaudeAgentOptions(
                cwd=self.cwd, cli_path=await self._which(), setting_sources=["user", "project", "local"],
                system_prompt={"type": "preset", "preset": "claude_code", "append": VOICE.replace("{gender}", self.gender) + self.extra},
                permission_mode=self.mode, can_use_tool=self._permission, include_partial_messages=True,
                add_dirs=[d for d in (PROJECTS, *self.dirs) if os.path.isdir(d)], env=env,
                resume=resume or None, stderr=lambda s: self.ui.log("claude: " + s.strip()[:300]),
                strict_mcp_config=True, ask_when_auto_mode_cannot_check=self.mode == "auto",
                **({"model": self.model} if self.model else {}), **({"effort": self.effort} if self.effort else {}),
                **({"mcp_servers": {"desk": server}, "allowed_tools": allowed} if server else {}))
            self.client = ClaudeSDKClient(o)
            await self.client.connect()
            self.reader = asyncio.create_task(self._read())

    async def _which(self) -> str:
        import shutil
        return shutil.which(self.claude) or f"{HOME}/.local/bin/claude"

    async def _close(self) -> None:
        c, self.client = self.client, None
        if self.reader:
            self.reader.cancel()
            self.reader = None
        if c:
            try:
                await asyncio.wait_for(c.disconnect(), 5)
            except Exception:
                pass
        self.busy = False

    async def close(self) -> None:
        async with self.opening:
            await self._close()

    async def send(self, text: str) -> None:
        await self.open()
        self.t_sent, self.first_ms = time.monotonic(), 0.0
        self.busy = True
        self.ui.claude_state(True)
        intro, self.intro = self.intro, ""
        await self.client.query(self._with(intro, text) if intro else text)

    @staticmethod
    async def _with(intro: str, text: str):
        yield {"type": "user", "parent_tool_use_id": None, "message": {"role": "user", "content": [{"type": "text", "text": intro}, {"type": "text", "text": text}]}}

    async def interrupt(self) -> None:
        if self.client and self.busy:
            try:
                await asyncio.wait_for(self.client.interrupt(), 3)
            except Exception:
                pass

    async def set_model(self, name: str) -> None:
        self.model = name
        if self.client:
            await self.client.set_model(name)

    def rules(self) -> str:
        """The rules of voice mode for a session started in a terminal: its system prompt was written without them and does not change when it is continued."""
        return tr("Дальше я говорю с тобой голосом, через помощника VibeDive.", "From here on I am talking to you by voice, through the VibeDive assistant.") + "\n" + VOICE.replace("{gender}", self.gender).strip()

    async def set_effort(self, level: str) -> None:
        """Think longer or faster: the effort is set at the start, so we connect to the same conversation again."""
        self.effort = level
        if self.client:
            await self.open(self.cwd, resume=self.session)

    # ── the stream of the answer ─────────────────────────────────────────────────────────
    async def _read(self) -> None:
        from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage, ToolUseBlock
        from claude_agent_sdk.types import StreamEvent
        text = ""
        try:
            async for m in self.client.receive_messages():
                if isinstance(m, StreamEvent):
                    if m.parent_tool_use_id:
                        continue
                    ev = m.event
                    if ev.get("type") == "content_block_delta" and ev["delta"].get("type") == "text_delta":
                        if not self.first_ms:
                            self.first_ms = (time.monotonic() - self.t_sent) * 1000
                        if not text:
                            self.ui.card("", new=True)
                        text += ev["delta"]["text"]
                        self.ui.say_delta(ev["delta"]["text"])
                        self.ui.card(text)
                    elif ev.get("type") == "content_block_stop" and text:
                        self.ui.say_flush()
                        self.last_text, text = text, ""
                elif isinstance(m, AssistantMessage) and not m.parent_tool_use_id:
                    for b in m.content:
                        if isinstance(b, ToolUseBlock):
                            self.ui.status(self.describe(b.name, b.input))
                elif isinstance(m, SystemMessage) and m.subtype == "init":
                    self.session = m.data.get("session_id", self.session)
                elif isinstance(m, ResultMessage):
                    self.session = m.session_id or self.session
                    self.busy = False
                    if m.is_error and m.subtype != "error_during_execution":
                        why = str(getattr(m, "result", "") or m.subtype)
                        self.ui.log(tr("ошибка Claude: ", "Claude error: ") + why[:300])
                        self.ui.say(self.trouble(why))
                    self.ui.claude_state(False, seconds=time.monotonic() - self.t_sent)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.busy = False
            self.ui.log(tr("сессия Claude оборвалась", "the Claude session broke off") + f": {e!r}")
            self.ui.claude_state(False)
            self.ui.say(tr("Связь с Клодом оборвалась. Скажи ещё раз, и я подключусь заново.", "I lost the connection to Claude. Say it again and I’ll reconnect."))
            self.client = None

    trouble = staticmethod(trouble)

    @staticmethod
    def describe(name: str, a: dict) -> str:
        what = TOOLS.get(name, "")
        if name == "Bash":
            return (a.get("description") or tr("Выполняю: ", "Running: ") + a.get("command", ""))[:70]
        if name in ("Read", "Edit", "Write", "NotebookEdit"):
            return f"{what} {os.path.basename(a.get('file_path') or a.get('notebook_path') or '')}"
        if name in ("Grep", "Glob", "WebSearch"):
            return f"{what}: {(a.get('query') or a.get('pattern') or '')[:50]}"
        if what and (x := a.get("name") or a.get("phrase")):
            return f"{what}: {str(x)[:50]}"
        return what or tr("Работаю", "Working")

    @staticmethod
    def _wants(name: str, a: dict, ctx) -> str:
        """The rest of the phrase “Claude wants to …”."""
        f = os.path.basename(a.get("file_path") or a.get("notebook_path") or "")
        if name == "Bash":
            d = (a.get("description") or "").strip(" .")
            return tr("выполнить команду", "run a command") + (f": {d[0].lower() + d[1:]}" if d else "")
        return tr({"Write": f"записать файл {f}", "Edit": f"изменить файл {f}", "NotebookEdit": f"изменить файл {f}", "Read": f"прочитать файл {f}",
                   "WebFetch": "открыть страницу в интернете", "WebSearch": "поискать в интернете"},
                  {"Write": f"write the file {f}", "Edit": f"change the file {f}", "NotebookEdit": f"change the file {f}", "Read": f"read the file {f}",
                   "WebFetch": "open a web page", "WebSearch": "search the web"}).get(name, tr("использовать ", "use ") + (ctx.display_name or name))

    # ── permissions and questions aloud ───────────────────────────────────────────
    async def _permission(self, name: str, inp: dict, ctx):
        from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny
        if name == "AskUserQuestion":
            answers = {}
            for q in inp.get("questions", []):
                labels = [o["label"] for o in q.get("options", [])]
                got = await self.ui.ask(q["question"], labels)
                if got is None:
                    return PermissionResultDeny(message=tr("Пользователь не ответил на вопрос. Подожди его следующей фразы.", "The user did not answer the question. Wait for their next phrase."))
                i = choice(got, labels) if labels else None
                answers[q["question"]] = labels[i] if i is not None else got
            return PermissionResultAllow(updated_input={**inp, "answers": answers})
        if name == "ExitPlanMode":
            self.ui.card(str(inp.get("plan", ""))[:1500], new=True)
            got = await self.ui.confirm(tr("План готов, он на экране. Начинать?", "The plan is ready, it’s on the screen. Shall I start?"), "", words=True)
        else:
            detail = inp.get("command") or inp.get("file_path") or inp.get("url") or ""
            got = await self.ui.confirm(tr("Клод хочет ", "Claude wants to ") + self._wants(name, inp, ctx) + tr(". Можно?", ". OK?"), str(detail)[:400], words=True)
        if got is True:
            return PermissionResultAllow()
        if isinstance(got, str) and yesno(got) is not False:
            return PermissionResultDeny(message=tr(f"Пользователь вместо разрешения сказал: «{got}». Учти это.", f"Instead of giving permission the user said: “{got}”. Take that into account."))
        return PermissionResultDeny(message=tr("Пользователь не разрешил это действие.", "The user did not allow this action."))
