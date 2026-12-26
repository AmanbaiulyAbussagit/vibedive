"""What was learned: commands taught by the user and by Claude, and a diary of recent phrases.

The commands are in ~/.config/vibedive/skills/commands.toml, and the programs they run are next to it.
The file can be edited by hand, changes are picked up with the next phrase. Every change
is recorded in the git of that folder, so any of them can be undone.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import tomllib
from collections import deque
from dataclasses import asdict, dataclass, field

from .grammar import CLAUDE, NO, YES, Cmd, Grammar, is_stop, span
from .lang import NOT, NUM_RE, RU, Tok, norm, number, opposite, sim, stem, tokens, tr
from .pilot import parse_line

HEAD = tr("""# Выученные команды VibeDive. Файл можно править: изменения работают сразу.
#   say   — фразы; {слово} — место для любых слов, {число} — для числа
#   do    — шаги по порядку: обычная фраза («открой ютуб»), точное действие («press ctrl+n») или «run программа»
#   about — что делает: по описанию команду узнают, даже если сказать другими словами
#   ask   — что спросить перед выполнением;  where — работает только в этой программе
""", """# Commands VibeDive has learned. You can edit this file: changes work right away.
#   say   — phrases; {word} stands for any words, {number} for a number
#   do    — steps in order: an ordinary phrase (“open YouTube”), an exact action (“press ctrl+n”) or “run program”
#   about — what it does: this is how the command is recognized when you say it in other words
#   ask   — what to ask before running it;  where — works only in this app
""")
IGNORE = ".env\n*.log\n__pycache__/\ncache/\n"
ACTS = {"click", "double", "right", "type", "press", "scroll", "open", "url", "site", "wait", "look", "say", "confirm"}
SLOT = re.compile(r"\{\s*([^{}]+?)\s*\}")
NUMBER = tr("число", "number")                         # a slot with this name only takes a number
STOPPED = tr("остановлено", "stopped")


# A request begins with the same words as the language of the pilot: “open Telegram and YouTube”, “type hello and press enter”.
# An exact action there is only the strict form: the label and the text in quotes, nothing extra in the others
STRICT = re.compile(r"""(?:click|double|right)\s+(?:#?\d[\d\s,.]*|["“].+["”])|(?:type|open)\s+["“].+["”]|press\s+[^\s+]+(?:\s*\+\s*[^\s+]+)*|"""
                    r"scroll(?:\s+(?:up|down|left|right))?(?:\s+\d+)?|wait(?:\s+\d+)?|look|(?:url|site|say|confirm)\s.+", re.I | re.S)


def kind(step: str) -> str:
    """run: a program, act: an exact action in the language of the pilot, phrase: an ordinary phrase."""
    w = step.split(None, 1)[0].lower() if step.strip() else ""
    if w == "run":
        return "run"
    return "act" if w in ACTS and (RU or STRICT.fullmatch(step.strip())) and parse_line(step) else "phrase"


# ── does what was said match a pattern ───────────────────────────────────────────
def alike(a: list[str], b: list[str]) -> float:
    """How similar two phrases are word by word, 0…1. One different word already makes it a different phrase."""
    if a == b:
        return 1.0
    if NOT.isdisjoint(a) != NOT.isdisjoint(b):
        return 0.0
    if len(a) == len(b):
        s = [1.0 if x == y else 0.0 if number(x) != number(y) or opposite(x, y) else sim(x, y) for x, y in zip(a, b)]
        return sum(s) / len(s) if s and min(s) >= 0.72 else 0.0
    if abs(len(a) - len(b)) == 1 and min(len(a), len(b)) > 0:      # a word fell apart into two or two were joined
        s = sim(" ".join(a), " ".join(b))
        return s if s >= 0.93 else 0.0
    return 0.0


class Phrase:
    """The pattern of a phrase: words and slots {…}. A slot named “number…” only takes a number."""

    def __init__(self, text: str):
        self.text = text
        self.words: list[str] = []
        for i, part in enumerate(SLOT.split(text)):
            self.words += ["{" + part + "}"] if i % 2 else [t.norm for t in tokens(part)]
        a, b = span(self.words)
        self.words = self.words[a:b]
        self.slots = [w[1:-1] for w in self.words if w[0] == "{"]
        self.exact, self.stems = self._regex(lambda w: w), self._regex(self._base)

    @staticmethod
    def _base(w: str) -> str:
        return w if number(w) is not None else stem(w)

    def _regex(self, form) -> re.Pattern:
        out, n = [], 0
        for w in self.words:
            if w[0] == "{":
                out.append(f"(?P<s{n}>{NUM_RE if w.startswith('{' + NUMBER) else '[^ ]+(?: [^ ]+)*?'})")
                n += 1
            else:
                out.append(re.escape(form(w)))
        return re.compile(" ".join(out))

    def match(self, toks: list[Tok], text: str, loose: bool) -> tuple[float, dict] | None:
        said = [self._base(t.norm) if loose else t.norm for t in toks]
        if m := (self.stems if loose else self.exact).fullmatch(" ".join(said)):
            slots = {}
            for i, name in enumerate(self.slots):
                a = " ".join(said)[: m.start(f"s{i}")].count(" ")
                b = a + m[f"s{i}"].count(" ")
                v = text[toks[a].start: toks[b].end]
                slots[name] = str(number(m[f"s{i}"])) if name.startswith(NUMBER) else v
            return 0.97 if loose else 1.0, slots
        if loose and not self.slots:
            s = alike([t.norm for t in toks], self.words)
            return (s, {}) if s >= 0.84 else None
        return None


# ── commands ──────────────────────────────────────────────────────────────────
@dataclass
class Skill:
    name: str                                           # short: shown on the pill
    say: list[str]
    do: list[str]
    about: str = ""
    ask: str = ""
    where: str = ""
    auto: bool = False                                  # learned by itself, from a habit
    phrases: list[Phrase] = field(default_factory=list, repr=False, compare=False)

    def __post_init__(self):
        self.phrases = [Phrase(s) for s in self.say]

    @property
    def slots(self) -> list[str]:
        return list(dict.fromkeys(x for p in self.phrases for x in p.slots))

    @property
    def plain(self) -> str:
        """A phrase without slots: the command can be called with it as it is."""
        return next((p.text for p in self.phrases if not p.slots), "")

    def steps(self, slots: dict[str, str]) -> list[tuple[str, str, list[str]]]:
        """(kind, step, arguments). A program gets the words as arguments and not as the text of a command."""
        out, names = [], self.slots
        for step in self.do:
            k = kind(step)
            if k == "run":
                line = re.sub(r"[\"']?\{\s*([^{}]+?)\s*\}[\"']?", lambda m: f'"${{{names.index(m[1]) + 1}}}"' if m[1] in names else m[0], step.split(None, 1)[1])
                out.append((k, line, [slots.get(n, "") for n in names]))
            else:
                out.append((k, SLOT.sub(lambda m: slots.get(m[1], ""), step), []))
        return out

    def toml(self) -> str:
        q = lambda v: json.dumps(re.sub(r"[\x00-\x1f\x7f]+", " ", v).strip(), ensure_ascii=False)      # noqa: E731

        def many(v: list[str]) -> str:
            one = "[" + ", ".join(map(q, v)) + "]"
            return one if len(one) < 110 else "[\n" + "".join(f"    {q(x)},\n" for x in v) + "]"
        rows = ["[[command]]", f"name = {q(self.name)}", f"say = {many(self.say)}", f"do = {many(self.do)}"]
        rows += [f"{k} = {q(v)}" for k, v in (("about", self.about), ("ask", self.ask), ("where", self.where)) if v]
        return "\n".join(rows + (["auto = true"] if self.auto else [])) + "\n"


class Learned:
    def __init__(self, folder: str):
        self.dir, self.path = folder, os.path.join(folder, "commands.toml")
        self.items: list[Skill] = []
        self.stamp: tuple = ()
        self.error = ""                                 # why the file could not be read; the previous commands keep working
        self.lock = threading.Lock()
        self.refresh()

    # ── reading ───────────────────────────────────────────────────────────────
    def refresh(self) -> None:
        """Read the file again if it has changed."""
        try:
            st = os.stat(self.path)
        except OSError:
            self.items, self.stamp, self.error = [], (), ""
            return
        if (now := (st.st_mtime_ns, st.st_size)) == self.stamp:
            return
        self.stamp = now
        try:
            with open(self.path, "rb") as f:
                rows = tomllib.load(f).get("command", [])
            self.items = [Skill(str(r.get("name") or r["say"][0]), [str(x) for x in r["say"]], [str(x) for x in r["do"]],
                                *(str(r.get(k, "")) for k in ("about", "ask", "where")), bool(r.get("auto"))) for r in rows]
            self.error = ""
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, re.error) as e:
            self.error = (tr("нет строки", "missing line") + f" {e}" if isinstance(e, KeyError) else str(e))[:200]

    def match(self, toks: list[Tok], text: str, loose: bool = False) -> Cmd | None:
        if not self.items or not toks:
            return None
        got = []
        for s in self.items:
            for p in s.phrases:
                if m := p.match(toks, text, loose):
                    got.append((m[0], -len(p.slots), len(p.words), s, p, m[1]))
        if not got:
            return None
        got.sort(key=lambda g: g[:3], reverse=True)
        best = got[0]
        if loose and any(g[3] is not best[3] and g[0] > best[0] - 0.05 for g in got[1:]):      # similar to two different commands
            return None
        _, _, _, s, p, slots = best
        said = [t.norm for t in toks]
        more = p.words[-1][0] == "{" or any(len(q.words) > len(said) and q.words[:len(said)] == said for x in self.items for q in x.phrases)
        return Cmd("skill", {"name": s.name, "slots": slots, "exact": not loose}, s.name[:1].upper() + s.name[1:],
                   text[toks[0].start: toks[-1].end], closed=not more, early=False, risk=s.ask)

    def get(self, name: str) -> Skill | None:
        return next((s for s in self.items if s.name == name), None)

    def owner(self, p: Phrase) -> Skill | None:
        """Whose phrase this is now."""
        return next((s for s in self.items for q in s.phrases if q.words == p.words), None)

    @staticmethod
    def tell(s: Skill) -> str:
        """The steps of a command in human words."""
        return tr(", потом ", ", then ").join(re.sub(r"^run \S+.*", tr("запускаю программу", "running a program"), x) for x in s.do)

    def find(self, words: str) -> Skill | None:
        """By name or by any of its phrases, as heard."""
        w = [t.norm for t in tokens(words)]
        a, b = span(w) if w else (0, 0)
        best, score = None, 0.0
        for s in self.items:
            for p in (*s.phrases, Phrase(s.name)):
                if (v := alike(w[a:b], [x.strip("{}") for x in p.words])) > score:
                    best, score = s, v
        return best if score >= 0.8 else None

    # ── checking ─────────────────────────────────────────────────────────────
    def problems(self, s: Skill, g: Grammar, take: bool = False) -> list[str]:
        """Why such a command cannot be saved. take: the phrase may be taken from another command."""
        out = []
        if self.error:                                  # a broken file must not be added to: the command would not work
            return [tr(f"в файле {self.path} ошибка", f"there is an error in the file {self.path}") + f": {self.error}"]
        if not s.say or not s.do:
            return [tr("нужны хотя бы одна фраза и один шаг", "at least one phrase and one step are needed")]
        for p in s.phrases:
            words = [w for w in p.words if w[0] != "{"]
            if any(a[0] == b[0] == "{" for a, b in zip(p.words, p.words[1:])):
                out.append(tr(f"«{p.text}»: между двумя местами нужно слово", f"“{p.text}”: there must be a word between two slots"))
            if not words or sum(map(len, words)) < 3 or p.words[0][0] == "{" and sum(map(len, words)) < 5:
                out.append(tr(f"«{p.text}»: слишком коротко, будет срабатывать случайно", f"“{p.text}”: too short, it would go off by accident"))
                continue
            plain = " ".join(p.words)
            if is_stop(plain) or set(words) <= YES | NO or words[0] in CLAUDE:
                out.append(tr(f"«{p.text}»: эти слова заняты самим помощником", f"“{p.text}”: the assistant itself uses these words"))
                continue
            was = g.parse(plain, learned=False).cmds
            if was and was[0].op in ("ctl", "learn", "evo", "claude", "session"):
                out.append(tr(f"«{p.text}»: эти слова заняты самим помощником", f"“{p.text}”: the assistant itself uses these words"))
            other = self.owner(p)
            if other and other.name != s.name and not other.auto and not take:
                out.append(tr(f"«{p.text}»: эта фраза уже вызывает команду «{other.name}»", f"“{p.text}”: this phrase already runs the command “{other.name}”"))
        for step in s.do:
            if lost := [x for x in SLOT.findall(step) if x not in s.slots]:
                out.append(tr(f"шаг «{step}»: в фразах нет места {{{lost[0]}}}", f"step “{step}”: the phrases have no slot {{{lost[0]}}}"))
            k = kind(step)
            if k == "run":
                f = re.match(r"\S+\s+(\./[^\s\"']+)", step)
                if not step.split(None, 1)[1:]:
                    out.append(tr("после run нужна команда", "run needs a command after it"))
                elif f and not os.path.isfile(os.path.join(self.dir, f[1])):
                    out.append(tr(f"нет файла {f[1]} в папке {self.dir}", f"there is no file {f[1]} in the folder {self.dir}"))
                elif f:
                    path = os.path.join(self.dir, f[1])
                    os.chmod(path, os.stat(path).st_mode | 0o100)
            elif k == "phrase" and self._loops(SLOT.sub(tr("слово", "word"), step), s, g):
                out.append(tr(f"шаг «{step}» вызывает эту же команду", f"step “{step}” runs this same command"))
        return out

    def _loops(self, step: str, s: Skill, g: Grammar, depth: int = 0) -> bool:
        toks = tokens(step)
        a, b = span([t.norm for t in toks]) if toks else (0, 0)
        if any(p.match(toks[a:b], step, False) for p in s.phrases) and not g.parse(step, learned=False).closed:
            return True
        for c in g.parse(step).cmds:
            x = self.get(c.a["name"]) if c.op == "skill" else None
            if x and (x.name == s.name or depth > 4 or any(kind(d) == "phrase" and self._loops(d, s, g, depth + 1) for d in x.do)):
                return True
        return False

    # ── writing ───────────────────────────────────────────────────────────────
    def save(self, s: Skill, why: str = "", take: bool = False) -> None:
        """Add a command or replace the one with the same name. A habit gives up its phrase, and with take any command does."""
        mine = {tuple(p.words) for p in s.phrases}
        for x in [x for x in self.items if (x.auto or take) and x.name != s.name]:
            left = [p.text for p in x.phrases if tuple(p.words) not in mine]
            if len(left) < len(x.say):
                self._put(x.name, Skill(x.name, left, x.do, x.about, x.ask, x.where, x.auto) if left else None)
        self._put(s.name, s)
        self._commit(why or f"{s.name}: {' | '.join(s.do)}")

    def forget(self, s: Skill) -> None:
        self._put(s.name, None)
        self._commit(tr("забыла", "forgot") + f": {s.name}")

    def alias(self, phrase: str, target: str, auto: bool = False) -> Skill:
        """One more phrase for something the assistant can already do."""
        toks = tokens(target)
        c = self.match(toks, target) if toks else None
        old = self.get(c.a["name"] if c and not c.a["slots"] else target)
        s = Skill(old.name, [*old.say, phrase], old.do, old.about, old.ask, old.where, old.auto and auto) if old else Skill(target, [phrase], [target], auto=auto)
        self.save(s, tr(f"«{phrase}» — это «{target}»", f"“{phrase}” means “{target}”"), take=not auto)
        return s

    def _put(self, name: str, s: Skill | None) -> None:
        """Only our own part of the file is changed: other people's notes stay in it."""
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        try:
            with open(self.path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            text = HEAD
        head, *blocks = re.split(r"(?m)^(?=\[\[command\]\][ \t]*$)", text)
        for i, b in enumerate(blocks):
            row = tomllib.loads(b)["command"][0]
            if (row.get("name") or row["say"][0]) == name:
                blocks[i:i + 1] = [s.toml() + "\n"] if s else []
                break
        else:
            if s:
                blocks.append(s.toml() + "\n")
        parts = [head.rstrip("\n") + "\n\n" if head.strip() else "", *(b.rstrip("\n") + "\n\n" for b in blocks)]
        with open(self.path + ".new", "w", encoding="utf-8") as f:
            os.chmod(self.path + ".new", 0o600)
            f.write("".join(parts).rstrip("\n") + "\n")
        os.replace(self.path + ".new", self.path)
        self.refresh()

    def _commit(self, message: str) -> None:
        if shutil.which("git"):
            threading.Thread(target=self.commit, args=(message,), daemon=True).start()

    def commit(self, message: str) -> None:
        git = ["git", "-C", self.dir, "-c", "user.name=VibeDive", "-c", "user.email=vibedive@localhost", "-c", "commit.gpgsign=false"]
        with self.lock:
            try:
                if not os.path.isdir(os.path.join(self.dir, ".git")):
                    subprocess.run([*git, "init", "-q"], capture_output=True, timeout=10)
                    with open(os.path.join(self.dir, ".gitignore"), "a", encoding="utf-8") as f:
                        f.write(IGNORE)
                subprocess.run([*git, "add", "-A"], capture_output=True, timeout=10)
                subprocess.run([*git, "commit", "-q", "-m", message[:200]], capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def for_model(self, limit: int = 24) -> list[tuple[str, str]]:
        """(the phrase, what it does), so that the quick model recognizes a request said in other words."""
        out = [(s.plain, s.about or " | ".join(s.do)[:120]) for s in self.items if s.plain and not s.auto and not s.where]
        return out[-limit:]


    def for_pilot(self) -> str:
        """A note for the pilot's brief: it can call a learned command with the line do, also with its own words in place of {…}."""
        said = lambda x: tr(f"«{x}»", f"“{x}”")      # noqa: E731
        rows = [f"— {said(s.plain or s.say[0])}" + (f", {said(s.say[-1])}" if s.slots and s.plain else "") + f": {s.about or self.tell(s)}" for s in self.items if not s.auto][-24:]
        return "\n\n" + tr("Команды, которым помощника научил пользователь, тоже вызываются через do:", "Commands the user has taught the assistant are called with do as well:") + "\n" + "\n".join(rows) if rows else ""


# ── the diary ──────────────────────────────────────────────────────────────────
# the short marks in Story.how and how to show them to the person
HOW = {"сразу": "at once", "выучено": "learned command", "быстрая модель": "quick model", "пилот": "pilot", "шум": "noise", "Клод": "Claude", "урок": "lesson", "отказ": "declined"}


@dataclass
class Story:
    """One phrase and how it ended."""
    said: str
    how: str = ""                                       # at once | learned command | quick model | pilot | noise | Claude | lesson | declined; empty: had no time
    did: list[str] = field(default_factory=list)
    ok: bool = True
    s: float = 0.0                                      # seconds from the end of speech to the result
    note: str = ""
    bad: bool = False                                   # the user corrected it or said “not that”
    steps: list[str] = field(default_factory=list)      # the steps of the pilot, if they can be repeated without it
    where: str = ""
    at: float = field(default_factory=time.time)

    def line(self) -> str:
        r = (tr("не то, что просили", "not what was asked for") if self.bad else tr("не получилось", "failed") if not self.ok else
             tr("ничего не сделано", "nothing was done") if not self.did and self.how == "пилот" else tr("сделано", "done"))
        t = time.strftime(tr("%d.%m %H:%M", "%Y-%m-%d %H:%M"), time.localtime(self.at))
        return tr(f"{t} «{self.said}» — {self.how or 'не успела'}, {self.s:.1f} с, {r}", f"{t} “{self.said}” — {HOW.get(self.how, 'had no time')}, {self.s:.1f} s, {r}") + (f": {', '.join(self.did)[:160]}" if self.did else "") + (f" ({self.note})" if self.note else "")


class Diary:
    KEEP = 400

    def __init__(self, path: str, on_disk: bool = True):
        self.path, self.on_disk = path, on_disk
        self.items: deque[Story] = deque(maxlen=self.KEEP)
        if not on_disk:
            return
        n = 0
        try:
            with open(path, encoding="utf-8") as f:
                for n, ln in enumerate(f, 1):
                    try:
                        self.items.append(Story(**json.loads(ln)))
                    except (ValueError, TypeError):
                        continue
        except OSError:
            pass
        if n > 2 * self.KEEP:
            self._rewrite()

    def _write(self, mode: str, rows) -> None:
        if not self.on_disk:
            return
        try:
            with open(self.path, mode, encoding="utf-8") as f:
                os.chmod(self.path, 0o600)
                f.writelines(json.dumps({k: v for k, v in asdict(r).items() if v not in ("", [], False)} | {"ok": r.ok}, ensure_ascii=False) + "\n" for r in rows)
        except OSError:
            pass

    def _rewrite(self) -> None:
        self._write("w", self.items)

    def add(self, e: Story) -> None:
        if not self.on_disk:
            return
        self.items.append(e)
        self._write("a", [e])

    def mark(self, e: Story) -> None:
        """It turns out that the last phrase was understood wrongly."""
        e.bad = True
        self._rewrite()

    @staticmethod
    def same(a: str, b: str) -> bool:
        return alike(norm(a).split(), norm(b).split()) >= 0.9

    def before(self, e: Story, days: float = 30) -> list[Story]:
        """The same phrase before."""
        return [x for x in self.items if x is not e and e.at - x.at < days * 86400 and self.same(x.said, e.said)]

    def recent(self, n: int = 12) -> list[str]:
        return [x.line() for x in list(self.items)[-n:] if x.how != "отказ"]

    def hard(self, understood, days: float = 14, slow: float = 2.5) -> list[tuple[int, Story]]:
        """Phrases the assistant stumbled on and still does not understand by itself: (how many times, the last case)."""
        out: list[list] = []
        for x in self.items:
            if time.time() - x.at > days * 86400 or x.how in ("урок", "отказ", "Клод") or x.how in ("сразу", "выучено") and x.ok and not x.bad:
                continue
            if x.note == STOPPED and not x.bad:             # changed their mind: not a mistake yet
                continue
            if x.ok and not x.bad and x.did and x.s < slow or x.how == "шум" and not x.bad:
                continue
            if g := next((g for g in out if self.same(g[1].said, x.said)), None):
                g[0], g[1] = g[0] + 1, x
            else:
                out.append([1, x])
        return sorted(((n, x) for n, x in out if x.bad or not understood(x.said)), key=lambda g: (g[0], g[1].at), reverse=True)


if __name__ == "__main__":                              # vibedive commands
    from .config import load
    mine = Learned(load()["skills"])
    if mine.error:
        raise SystemExit(tr("✗ Ошибка в файле", "✗ There is an error in the file") + f" {mine.path}: {mine.error}")
    for x in mine.items:
        print(tr("«" + "», «".join(x.say) + "»", "“" + "”, “".join(x.say) + "”") + (tr(" (по привычке)", " (picked up as a habit)") if x.auto else "") + f"\n    {x.about or mine.tell(x)}")
    print("\n" + tr("Файл", "File") + f": {mine.path}" if mine.items else tr("Пока ничего не выучено. Скажи: «режим эволюции»", "Nothing learned yet. Say: “evolution mode”"))

__all__ = ["STOPPED", "Diary", "Learned", "Phrase", "Skill", "Story", "alike", "kind", "opposite"]
