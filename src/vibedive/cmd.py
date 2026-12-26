"""A command and the result of parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .lang import Tok, number


@dataclass
class Cmd:
    op: str
    a: dict = field(default_factory=dict)
    say: str = ""            # short, for the pill
    text: str = ""           # what was said
    closed: bool = True      # no continuation is expected, so it can be done right after a pause
    early: bool = True       # can be done while the person is still talking
    risk: str = ""           # not empty → ask for confirmation
    soft: bool = False       # works only if there is such an element on the screen, otherwise it goes to a model

    @property
    def key(self) -> tuple:
        return (self.op, tuple(sorted((k, str(v)) for k, v in self.a.items())))


@dataclass
class Parsed:
    cmds: list[Cmd] = field(default_factory=list)
    rest: str = ""           # what is left of the original phrase
    followed: int = 0        # how many of the first commands are already “closed” by the next part of the phrase
    words: int = 0

    @property
    def closed(self) -> bool:
        return bool(self.cmds) and not self.rest and all(c.closed for c in self.cmds[-1:])


class M:
    """A matched rule: the groups and the original text of the groups."""

    def __init__(self, m: re.Match, toks: list[Tok], text: str):
        self.m, self.toks, self.text = m, toks, text
        self.pos, p = [], 0
        for t in toks:
            self.pos.append((p, p + len(t.norm)))
            p += len(t.norm) + 1

    def g(self, name: str) -> str:
        return (self.m.groupdict().get(name) or "").strip()

    def num(self, name: str = "n") -> float | None:
        return number(self.g(name))

    def raw(self, name: str, part: str = "") -> str:
        """The same group or a part of it, but as in the original phrase (capitals, commas)."""
        a, b = self.m.span(name)
        if part:
            a += self.m.group(name).index(part)
            b = a + len(part)
        ix = [i for i, (s, e) in enumerate(self.pos) if s >= a and e <= b]
        if not ix:
            return ""
        end = self.toks[ix[-1]].end
        tail = re.match(r"[!?)]+", self.text[end:])
        return self.text[self.toks[ix[0]].start: end + (tail.end() if tail else 0)].strip(" «»\"")
