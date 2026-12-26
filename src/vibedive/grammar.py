"""Commands without a neural network: a phrase → a list of actions in a fraction of a millisecond.

parse() cuts a phrase into parts (“open YouTube and turn it up”), returns the parts it understands
as commands and leaves the rest (`rest`) to the models. The words to type and to search for are taken
from the original line, with capitals and punctuation. The words and rules are in en/grammar.py.
"""

from __future__ import annotations

import os
import re

from . import sessions
from .cmd import Cmd, M, Parsed
from .lang import NUM_RE, ORD_RE, Tok, label_score, norm, number, pack, sim, tokens, tr
from .names import SEARCH, Names, is_browser

L = pack("grammar")
CLAUDE, STARTS, YES, NO, SITE_SEARCH = L.CLAUDE, L.STARTS, L.YES, L.NO, {v[1]: k for k, v in SEARCH.items()}
is_stop, play_query = L.is_stop, L.play_query


def lead(words: list[str], i: int = 0, more=frozenset()) -> int:
    """The word where the request itself begins: without “could you please”."""
    n = len(words)
    while i < n - 1:
        if words[i] in L.FILLERS or words[i] in more:
            i += 1
        elif k := next((len(p) for p in L.PREAMBLE.get(words[i], ()) if words[i:i + len(p)] == p and i + len(p) < n), 0):
            i += k
        else:
            break
    return i


def span(words: list[str]) -> tuple[int, int]:
    """Which part of the phrase matters: without “well then” at the beginning and “please” at the end."""
    a, b = lead(words, 0, L.CONNECT), len(words)
    own = words[a:a + 1] and words[a] in L.VERBATIM             # the words that follow are not ours: “type see you now” must not be cut
    while b > a + 1:
        if k := next((len(p) for p in L.TAILS if not own and words[a + 1:b][-len(p):] == p), 0):
            b -= k
        elif words[b - 1] in (L.POLITE if own else L.TAIL_FILLERS) and tuple(words[a:b]) not in L.QUIT:
            b -= 1
        else:
            break
    return a, b


class Grammar(L.Rules):
    def __init__(self, names: Names, learned=None):
        self.names = names
        self.learned, self.use_learned = learned, True      # learned commands (learn.Learned)
        self.deep = False                                   # we are parsing the steps of a lesson
        self.rules: list[tuple[re.Pattern, object]] = []
        self.lessons: list[tuple[re.Pattern, object]] = []
        self._build()
        self._build_lessons()

    def _r(self, pattern: str, fn) -> None:
        pattern = pattern.replace("{N}", NUM_RE).replace("{O}", ORD_RE)
        self.rules.append((re.compile(pattern), fn))

    def about_session(self, text: str) -> Cmd | None:
        """A request to continue some Claude Code session, said to Claude itself."""
        return self._session(tokens(text), text, True)

    @staticmethod
    def _sess(do: str, said: str, **a) -> Cmd:
        return Cmd("session", {"do": do, "name": "", "side": "", "text": "", "any": False, "project": False, "sure": True, **a}, tr("Сессия Клода", "Claude session"), said, closed=False, early=False)

    def _project(self, s: str, text: str, more: str, called: bool = False) -> Cmd | None:
        """A project is named: open it with a new session, or with the session that is named too. s: the words of the request, more: what was said after it."""
        s = L.TAIL_NEW.sub("", s)
        if L.AS_NEW.fullmatch(norm(more)):                   # “open the dev project, a new session”
            more = ""
        for do, pat in L.PROJECTS:
            m = pat.fullmatch(s)
            if not m or len(m["x"].split()) > 12:
                continue
            g, x, name = m.groupdict(), m["x"], ""
            if do in ("open", "name") and (y := L.IN_SESSION.fullmatch(x)):
                x, name = y["x"], y["y"]
            elif do in ("open", "name") and (y := L.ITS_SESSION.fullmatch(norm(more))):
                name, more = y[1], ""
            if len(x.split()) > 6:
                continue
            if g.get("p") and (g.get("v") or do != "name"):
                p = sessions.find_project(x)
            elif g.get("p") or do == "new":
                p = sessions.named_project(x)
            else:                                          # without the word “project”: “claude dev”, “open clouddev”
                p = sessions.named_project(x, called=not (called and g.get("v")))
                if not p and not (called or g.get("v") or more) and (p := sessions.named_project(x)) and os.path.basename(p.path) in ("vibedive", "claude"):
                    p = None                               # that is what the assistant itself and Claude are called
            if p and (do == "latest" or name):
                return self._sess("named", text, name=name, **{"in": p.path}, win=True, text=more)
            if p:
                return self._sess("new", text, path=p.path, text=more)
            if do == "new" and g.get("p"):                 # a new session is wanted, but the project was not heard clearly
                return self._sess("new", text, path="", text=more)
        return None

    def _session(self, toks: list[Tok], text: str, called: bool = False, only: bool = False) -> Cmd | None:
        """called: the phrase is addressed to Claude. The name of a session may be followed by a request to it: “continue this session and fix the site”."""
        n = len(toks)
        for b in [i for i in range(2, n) if toks[i].brk or toks[i].norm == L.AND] + [n]:
            i = b
            while i < n and toks[i].norm in L.LINKS:
                i += 1
            if b < n and (i == n or L.DESCRIBE.fullmatch(toks[i].norm) or not toks[b].brk and toks[i].norm not in STARTS | L.DO_MORE):
                continue
            s = " ".join(t.norm for t in toks[:b])
            if c := self._project(s, text, text[toks[i].start:].strip() if i < n else "", called):
                return c
            for do, pat in L.SESSIONS if not only else ():
                m = pat.fullmatch(s) if called or not do.startswith("called") else None
                if not m:
                    continue
                g, more = m.groupdict(), text[toks[i].start:].strip() if i < n else ""
                if do == "tell":
                    k = b - len(g["t"].split())
                    more = text[toks[k].start:].strip()
                name, where = g.get("x") or "", {}
                if do == "named" and (y := L.IN_PROJECT.fullmatch(name)) and (p := sessions.find_project(y["x"])):      # “the session about wallpapers in the desktop project”
                    name, where = y["y"], {"in": p.path}
                keep = not g.get("v") or bool(re.fullmatch(L.KEEP, g["v"]))
                if do == "named" and not keep:                 # “open” and not “continue”: show the window
                    where["win"] = True
                return Cmd("session", {**where, "do": {"called": "screen", "tell": "screen", "called named": "named"}.get(do, do), "name": name,
                                       "side": L.side(g.get("l") or ""), "text": more, "any": do == "last" and bool(g.get("s")),
                                       "project": bool(g.get("p")), "sure": keep}, tr("Сессия Клода", "Claude session"), text, closed=False, early=False)
        return None

    def _lesson(self, toks: list[Tok], text: str) -> Cmd | None:
        if self.deep:
            return None
        s = " ".join(t.norm for t in toks)
        for pat, fn in self.lessons:
            if m := pat.fullmatch(s):
                if c := fn(M(m, toks, text)):
                    c.text = text[toks[0].start:].strip()
                    return c
        return None

    def understands(self, text: str, soft: bool = True) -> bool:
        """Can parsing manage by itself, without the models."""
        p = self.parse(text)
        return bool(p.cmds) and not p.rest and all(c.op not in ("learn", "evo") and (soft or not c.soft) for c in p.cmds)

    def builtin(self, text: str) -> bool:
        """Is it a built-in command: it will be done as it is, without anything learned and without the models."""
        p = self.parse(text, learned=False)
        return bool(p.cmds) and not p.rest and not any(c.soft for c in p.cmds)

    def unfinished(self, text: str) -> bool:
        """“Remember, when I say work mode…”: the person is thinking about what should happen."""
        s = norm(text)
        return bool(re.match(rf"(?:\w+ ){{0,3}}?{L.WHEN}\b", s)) and not any(c.op == "learn" for c in self.parse(text).cmds)

    def _teach(self, m: M, need_glue: bool = False) -> Cmd | None:
        """“when I say work mode, open Telegram and YouTube”: find where the phrase ends and the job begins."""
        a = m.m.start("t")
        toks = [t for t, (s, _) in zip(m.toks, m.pos) if s >= a]
        best, score = None, 0.0
        for i in range(1, min(len(toks), 16)):                    # a phrase that calls a command is never longer
            j = i
            while j < len(toks) - 1 and toks[j].norm in L.GLUE:
                j += 1
            glue = j > i or bool(re.search("[—–:]", m.text[toks[i - 1].end: toks[i].start]))
            if toks[i].norm in L.INNER and score >= 5:            # “open the calculator and go to workspace two”: the job has already begun
                glue = False
            y = m.text[toks[j].start:].strip()
            first = toks[j].norm in STARTS
            if len(toks) > 30 and not (first and (glue or toks[j].brk)):      # a long story: checking every place takes long
                continue
            self.deep = True                                      # we do not look for a lesson inside a lesson: on long speech, parsing would grow without end
            try:
                p = self.parse(y)
            finally:
                self.deep = False
            full = bool(p.cmds) and not p.rest and all(c.op not in ("learn", "evo") for c in p.cmds)
            sc = (3 if full else 0) + (2 if first else 0) + (1.5 if glue else 0) + (1 if any(t.brk for t in toks[i:j + 1]) else 0)
            if sc > score and (glue or full and first if need_glue else full or first or glue):
                best, score = (i, y), sc
            if L.INNER and first and any(t.brk for t in toks[i:j + 1]) and not need_glue:      # the first pause followed by the verb of a command
                best = (i, y)
                break
        if not best:
            return None
        i, y = best
        x = m.text[toks[0].start: toks[i - 1].end]
        return Cmd("learn", {"do": "teach", "say": x, "then": y}, tr("Запоминаю", "Learning"), closed=False, early=False)

    def _fix(self, m: M) -> Cmd | None:
        """“I meant open YouTube”: a correction will only do if it can be understood by itself."""
        y = next((m.raw(k) for k in ("y", "y2", "y3", "y4") if m.g(k)), "")
        return Cmd("learn", {"do": "fix", "then": y}, tr("Поняла", "Got it"), closed=False, early=False) if self.understands(y) else None

    def _forget(self, m: M) -> Cmd | None:
        x = next((m.raw(k) for k in ("x", "x2", "x3") if m.g(k)), "")
        if m.g("x3") and not (self.learned and self.learned.find(x)):      # “forget about the email” is not about commands
            return None
        return Cmd("learn", {"do": "forget", "what": x}, tr("Забываю", "Forgetting"), closed=False, early=False)

    # ── parsing ───────────────────────────────────────────────────────────────
    def clause(self, toks: list[Tok], text: str) -> Cmd | None:
        a, b = span([t.norm for t in toks])
        toks = toks[a:b]
        if len(toks) > 2 and toks[0].norm not in L.VERBATIM:
            toks = [t for t in toks if t.norm not in L.POLITE]
        if not toks:
            return None
        my = self.learned if self.use_learned else None
        c = my.match(toks, text) if my else None                 # learned word for word: more important than a built-in one
        if c is None:
            c = self._builtin(toks, text)
            if my and (c is None or c.soft):
                c = my.match(toks, text, loose=True) or c        # similar to a learned one: only if nothing else fits
        return c

    def _builtin(self, toks: list[Tok], text: str, _retry: bool = False) -> Cmd | None:
        w = toks[0]
        if w.norm in L.SOON:
            toks = [Tok(L.SOON[w.norm], w.start, w.end, w.brk), *toks[1:]]
        s = " ".join(t.norm for t in toks)
        for pat, fn in self.rules:
            m = pat.fullmatch(s)
            if m:
                c = fn(M(m, toks, text))
                if c is not None:
                    c.text = text[toks[0].start: toks[-1].end]
                    return c
        # a misheard verb (“opin the browser”): a similar word is accepted only if the rest matches exactly
        w = toks[0].norm
        if not _retry and w not in STARTS and len(toks) > 1 and len(w) >= 4:
            for v in sorted(L.VERBS, key=lambda v: -sim(w, v))[:3]:
                near = sim(w, v)
                if near < 0.5:
                    break
                c = self._builtin([Tok(v, toks[0].start, toks[0].end, toks[0].brk), *toks[1:]], text, True)
                if c is None or not c.closed or c.soft or c.risk or c.op not in ("open", "win", "tab", "ws", "scroll", "vol", "media", "bright"):
                    continue
                if near >= 0.72 or (c.op == "ws" and v[0] == w[0]):       # “gow to workspace two”: a workspace cannot be mistaken for anything else
                    return c
        return None

    def _several(self, toks: list[Tok], text: str) -> list[Cmd] | None:
        """“Open Telegram, YouTube and mail”: one word for several names."""
        a, b = span([t.norm for t in toks])
        verb, toks = toks[a:a + 1], toks[a + 1:b]
        if not verb or not re.fullmatch(f"{L.OPEN}|{L.CLOSE}", L.SOON.get(verb[0].norm, verb[0].norm)):
            return None
        parts: list[list[Tok]] = [[]]
        for t in toks:
            if t.norm == L.AND or t.brk and parts[-1]:
                parts.append([])
            if t.norm != L.AND and t.norm not in L.POLITE:
                parts[-1].append(t)
        got = [self._builtin([*verb, *x], text) for x in parts if x] if len(parts) > 1 else []
        return got if len(got) > 1 and all(c and c.op in ("open", "close") and not c.soft for c in got) else None

    def parse(self, text: str, learned: bool = True) -> Parsed:
        self.use_learned = learned
        try:
            return self._parse(text)
        finally:
            self.use_learned = True

    def _parse(self, text: str) -> Parsed:
        toks = tokens(text)
        out = Parsed(words=len(toks))
        p, n = 0, len(toks)
        while p < n and toks[p].norm in L.FILLERS and n - p > 1:
            p += 1
        start = lead([t.norm for t in toks[p:p + 12]]) + p         # “could you ask Claude…”: these words are kept in the rest that goes to the models
        if start < n - 1 and (toks[start].norm in CLAUDE or toks[start].norm in L.ASK and toks[start + 1].norm in CLAUDE):
            p, asked = start, toks[start].norm in L.ASK
            c = self.clause(toks[p:], text)                       # “Claude, enough”
            if c and c.op == "ctl":
                out.cmds.append(c)
                return out
            if c := self._session(toks[p:], text, only=not asked):      # “Claude Dev” is a name and not a call
                out.cmds.append(c)
                return out
            q = p + (2 if asked else 1)
            if asked and q < n - 1 and toks[q].norm in L.DROP:    # “tell Claude to fix it”
                q += 1
            if q < n and (c := self._session(toks[q:], text, True)):
                out.cmds.append(c)
                return out
            if q < n:
                out.cmds.append(Cmd("claude", {"text": text[toks[q].start:].strip()}, tr("Клод", "Claude"), text, closed=False, early=False))
                return out
        if p < n and (c := self._session(toks[p:], text) or self._lesson(toks[p:], text) or start > p and self._lesson(toks[start:], text)):
            out.cmds.append(c)
            return out
        while p < n:
            got = None
            if self.learned and self.use_learned and (c := self.learned.match(toks[p:], text)) and not c.a["slots"]:
                got = [c], n                                      # a learned phrase may have “and open…” inside it
            for b in range(p + 1, n + 1) if got is None else ():
                if b < n and not self._boundary(toks, p, b):
                    continue
                c = self.clause(toks[p:b], text)
                if (c is None or c.soft) and (cs := self._several(toks[p:b], text)):
                    got = cs, b
                    break
                if c is None:
                    continue
                if b < n and c.op in ("type", "timer") and not self._tail_ok(toks, b, text, L.AFTER_TEXT):
                    continue                                      # “and” inside the text to type
                if b < n and c.op == "skill" and not c.closed and not self._tail_ok(toks, b, text):
                    continue
                if b < n and c.op in ("search", "play") and not self._query_ends(toks, b, text):
                    continue
                got = [c], b
                break
            if got is None:
                if not out.cmds and (b := self._after_noise(toks, p, text)):
                    p = b
                    continue
                out.rest = text[toks[self._skip(toks, p)].start:].strip()
                break
            c, prev = got[0][0], out.cmds[-1] if out.cmds else None
            if c.op == "search" and c.a["where"] == "google" and prev and prev.op == "open" and prev.a["kind"] in ("app", "site"):
                where = "google" if is_browser(prev.a["id"]) else SITE_SEARCH.get(prev.a["id"])
                if not where:                                     # “open Telegram and find Dima”: searching inside it is for the model
                    out.rest = text[toks[self._skip(toks, p)].start:].strip()
                    break
                c.a["where"], c.a["here"] = where, True           # “open YouTube and find cats”
            out.cmds += got[0]
            p = got[1]
            if p < n:
                out.followed = len(out.cmds)
        return out

    @staticmethod
    def _after_noise(toks: list[Tok], p: int, text: str) -> int:
        """“Oh my. Close Telegram”: an exclamation before a command. Returns the word to start with, or 0.
        “Mom, close the window” is not for us: only “no”, “damn” and the like are skipped before a comma."""
        for b in range(p + 1, min(p + 3, len(toks))):
            if toks[b].brk and toks[b].norm in STARTS and len(toks) - b > 1:
                alone = re.search("[.!?…]", text[toks[b - 1].end: toks[b].start])
                return b if alone or all(t.norm in L.SIGHS for t in toks[p:b]) else 0
            if toks[b - 1].norm in STARTS or toks[b - 1].norm in L.NOT:
                return 0
        return 0

    @staticmethod
    def _skip(toks: list[Tok], i: int) -> int:
        while i < len(toks) - 1 and toks[i].norm in L.CONNECT:
            i += 1
        return i

    def _starts(self, toks: list[Tok], b: int) -> bool:
        i = self._skip(toks, b)
        i += lead([t.norm for t in toks[i:i + 12]])
        return toks[i].norm in STARTS

    def _boundary(self, toks: list[Tok], p: int, b: int) -> bool:
        """Can a new command begin before the word b."""
        t = toks[b]
        joined = t.brk or t.norm in L.CONNECT and t.norm != L.THAT
        return (joined and self._starts(toks, b)) or (t.norm in L.BARE and b - p >= 2 and toks[b - 1].norm not in L.INSIDE)

    def _tail_ok(self, toks: list[Tok], b: int, text: str, ops: set[str] | None = None) -> bool:
        """Is this a new command after words that could go on. ops: which commands are likely here; without them, any clear one."""
        for e in [len(toks), *range(b + 1, len(toks))]:
            if e < len(toks) and not self._boundary(toks, b, e):
                continue
            if c := self.clause(toks[b:e], text):
                if c.op in ops if ops else not c.soft:
                    return True
                if e == len(toks):
                    return False
        return False


def after_stop(text: str) -> str:
    """“Stop, open the mail instead” → “open the mail instead”: a new request right after stopping."""
    toks = tokens(text)
    for i in range(min(len(toks) - 1, 4), 0, -1) if not is_stop(text) else ():
        if (toks[i].brk or toks[i].norm in STARTS) and is_stop(text[:toks[i - 1].end]):
            return text[toks[i].start:]
    return ""


def yesno(text: str) -> bool | None:
    """The answer to a yes-or-no question. None: does not look like an answer."""
    w = [t.norm for t in tokens(text)]
    if not w:
        return None
    if any(x in NO for x in w) or L.NO_SAID.fullmatch(" ".join(w)):
        return False
    if len(w) > 6:
        return None
    # “Yes, but wait” or “I never said yes” must not grant permission.
    polite = tr({"пожалуйста", "спасибо"}, {"please", "thanks"})
    if (w[0] in YES and all(x in YES or x in polite for x in w)) or L.YES_SAID.fullmatch(" ".join(w)):
        return True
    if len(w) <= 2 and all(L.sounds_like_stop(x) for x in w):
        return False
    return None


def choice(text: str, options: list[str]) -> int | None:
    """“the second one”, “option three”, “the one with buttons” → the number of the option (from zero)."""
    w = L.CHOICE_JUNK.sub("", norm(text))
    m = re.search(rf"{L.OPTION}? ?({ORD_RE}|{NUM_RE})", w)
    if m and len(w.split()) <= 5:
        n = number(m.group(1))
        if n is not None and (n == -1 or 1 <= n <= len(options)):
            return len(options) - 1 if n == -1 else int(n) - 1
    sc = sorted(((label_score(w, o), i) for i, o in enumerate(options)), reverse=True)
    if sc and sc[0][0] >= 0.62 and (len(sc) == 1 or sc[0][0] - sc[1][0] > 0.08):
        return sc[0][1]
    n = L.picked(norm(text))                              # “to” for “two”: the word is like a number only here
    return n - 1 if 1 <= n <= len(options) else None


def hanging(text: str) -> bool:
    t = tokens(text)
    return bool(t) and (t[-1].norm in L.HANG or text.rstrip().endswith((",", "…", "-", "—")))


__all__ = ["CLAUDE", "NO", "STARTS", "YES", "Cmd", "Grammar", "Parsed", "after_stop", "choice", "hanging", "is_stop", "play_query", "span", "yesno"]
