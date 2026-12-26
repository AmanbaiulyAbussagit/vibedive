"""Fake terminals with Claude Code: the input line, the state file and the conversation file behave like the real ones."""
import json
import os
import time

from vibedive import daemon, live, sessions
from vibedive.lang import tr

KITTY = 4000


class Desk:
    """A screen with terminals. Keys come here by the address of the window."""

    def __init__(self, tmp_path, monkeypatch):
        self.store, self.terms, self.others, self.space, self.focused = str(tmp_path / "claude"), [], [], 1, []
        os.makedirs(self.store + "/sessions")
        monkeypatch.setattr(sessions, "STORE", self.store)
        monkeypatch.setattr(sessions, "_seen", {})
        monkeypatch.setattr(sessions, "_stat", self._stat)
        monkeypatch.setattr(sessions, "_env", lambda pid: {"KITTY_WINDOW_ID": str(self._term(pid).pane)} if self._term(pid) else {})
        monkeypatch.setattr(sessions, "_panes", lambda pid: sorted(t.pane for t in self.terms if not t.gone))
        monkeypatch.setattr(sessions, "projects", lambda *a: self.projects)
        self.projects = [sessions.Project(f"{sessions.ROOT}/dev", "Dev"), sessions.Project(f"{sessions.ROOT}/dev/vibedive", "VibeDive", tr("Голосовой помощник", "Voice assistant")),
                         sessions.Project(f"{sessions.ROOT}/dev/art-studio", tr("Редактор стикеров", "Sticker editor")), sessions.Project(f"{sessions.ROOT}/desktop", tr("Рабочий стол", "Desktop"))]
        for m in (daemon, live):
            monkeypatch.setattr(m, "hj", self.hj)

    def _term(self, pid):
        return next((t for t in self.terms if t.pid == pid), None)

    def _stat(self, pid):
        t = self._term(pid)
        return [] if t is None or t.gone else ["S", str(KITTY), str(pid), "1", "34816", str(pid if not t.paused else 1), *["0"] * 13, "777"]

    def hj(self, what):
        if what == "monitors":
            return [{"id": 0, "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.5, "activeWorkspace": {"id": self.space}, "specialWorkspace": {"id": 0}}]
        return [t.window for t in self.terms if not t.gone] + self.others

    def open(self, title="", cwd=f"{sessions.ROOT}/dev/vibedive", **kw):
        t = Term(self, title, cwd, **kw)
        self.terms.append(t)
        return t

    def save(self, title, cwd, sid, at=1_700_000_000, voice=False, more=()):
        """A closed conversation."""
        path = f"{self.store}/projects/x/{sid}.jsonl"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        rows = [{"type": "user", "promptSource": "typed", "cwd": cwd, "entrypoint": "sdk-py" if voice else "cli", "message": {"content": tr("Привет, сделай дело", "Hello, do something")}}, *more]
        if title:
            rows.append({"type": "ai-title", "aiTitle": title})
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)
        os.utime(path, (at, at))
        return path

    # ── hands ─────────────────────────────────────────────────────────────────
    def _at(self, address):
        return next(t for t in self.terms if t.window["address"] == address)

    def type_in(self, address, text): self._at(address).type(text)
    def tap_in(self, address, key, mods=""): self._at(address).tap(key, mods)
    def focus(self, w): self.focused.append(w["address"]); self.space = w["workspace"]["id"]


class Term:
    def __init__(self, desk, title, cwd, status="idle", space=1, x=0, focus=None, waits=""):
        n = len(desk.terms) + 1
        self.desk, self.title, self.cwd, self.status, self.waits = desk, title, cwd, status, waits
        self.pid, self.pane, self.gone, self.paused = 5000 + n, n, False, False
        self.id = f"{n:08d}-0000-4000-8000-000000000000"
        self.window = {"address": f"0x{n}", "pid": KITTY, "class": "kitty", "title": title or "Claude Code", "stableId": f"{16 + n:x}", "at": [x, 0], "size": [640, 700],
                       "workspace": {"id": space, "name": str(space)}, "focusHistoryID": n if focus is None else focus, "mapped": True, "hidden": False}
        self.line, self.stash, self.keys, self.got, self.deaf = "", "", [], [], 0
        self.path = f"{desk.store}/projects/x/{self.id}.jsonl"
        self.emptied, self.effort = 0.0, ""
        self.guard, self.held = False, ""                 # the user's hook asks before sending
        if title:
            self.write({"type": "user", "promptSource": "typed", "cwd": cwd, "entrypoint": "cli", "message": {"content": tr("начало", "the beginning")}}, self.answer(tr("Старый ответ.", "An old answer.")), {"type": "ai-title", "aiTitle": title})
        self.publish()

    def publish(self, **kw):
        self.__dict__.update(kw)
        with open(f"{self.desk.store}/sessions/{self.pid}.json", "w", encoding="utf-8") as f:
            json.dump({"pid": self.pid, "sessionId": self.id, "cwd": self.cwd, "kind": "interactive", "entrypoint": "cli", "procStart": "777", "status": self.status,
                       "name": self.title or "work-3f", "nameSource": "auto" if self.title else "derived", **({"waitingFor": self.waits} if self.waits else {})}, f, ensure_ascii=False)

    def write(self, *rows):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)

    @staticmethod
    def answer(text, last=True):
        return {"type": "assistant", "message": {"stop_reason": "end_turn" if last else "tool_use", "content": [{"type": "text", "text": text}]}}

    def finish(self, text):
        """It has answered and is free."""
        self.publish(status="idle", waits="")
        self.write(self.answer(text), {"type": "system", "subtype": "turn_duration"})

    def ask(self, waits="input needed"):
        self.publish(status="waiting", waits=waits)

    # ── keys ──────────────────────────────────────────────────────────────────
    def type(self, text):
        self.line += text

    def tap(self, key, mods=""):
        self.keys.append(f"{mods}+{key}".lower() if mods else key)
        if mods == "CTRL" and key == "s":
            self.line, self.stash, self.emptied = ("", self.line, time.monotonic()) if self.line else (self.stash, "", self.emptied)
        elif self.status == "waiting":
            if key.isdigit() and self.line:               # the draft is not empty: the digit lands in it
                self.line += key
            elif key.isdigit() and time.monotonic() - self.emptied < live.SETTLE / 2:
                self.effort = key                         # too early: the button of a mod caught the digit
            elif key in ("Escape", "Return") or key.isdigit():
                held, self.held = self.held, ""
                self.publish(status="idle" if key == "Escape" else "busy", waits="")
                if held and key == "Escape":
                    self.line = " ".join(x for x in (self.line, held) if x)
                elif held:
                    self.accept(held)
        elif key == "Escape" and self.status == "busy":
            self.publish(status="idle")
        elif key == "Return" and self.line.strip():
            if self.deaf:
                self.deaf -= 1
                return
            text, self.line, self.stash = self.line.strip(), self.stash, ""
            if self.guard:                                # like the mod effort-band: “effort high, send it like this?”
                self.held = text
                self.ask()
            else:
                self.accept(text)

    def accept(self, text):
        self.got.append(text)
        if self.status == "busy" and not self.guard:
            self.write({"type": "queue-operation", "operation": "enqueue", "content": text})
        else:
            self.publish(status="busy")
            self.write({"type": "user", "promptSource": "typed", "cwd": self.cwd, "message": {"content": text}})
