"""A word of a phrase and how similar words sound. What depends on the language is in en/__init__.py."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache


@dataclass(frozen=True)
class Tok:
    norm: str       # lower case
    start: int      # the place in the original line
    end: int
    brk: bool       # there is , . ; : ! ? before the word


_CYR = dict(zip("абвгдезийклмнопрстуфхъыьэюя",
                ["a", "b", "v", "g", "d", "e", "z", "i", "i", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
                 "f", "h", "", "i", "", "e", "u", "a"]))
_CYR |= {"ж": "z", "ц": "c", "ч": "c", "ш": "s", "щ": "s", "ё": "e", "қ": "k", "ң": "n", "ғ": "g", "ү": "u",
         "ұ": "u", "ө": "o", "һ": "h", "ә": "a", "і": "i"}
_LAT = [("you", "u"), ("oo", "u"), ("ou", "u"), ("ee", "i"), ("ea", "i"), ("ph", "f"), ("th", "t"), ("ck", "k"),
        ("sch", "s"), ("sh", "s"), ("ch", "c"), ("zh", "z"), ("qu", "kv")]


@lru_cache(8192)
def sound(w: str) -> str:
    """A word in the Latin or the Cyrillic alphabet (or a mix of them) → a common “sound”, so that names in either can be compared."""
    w = w.lower().replace("ё", "е")
    latin = bool(re.search("[a-z]", w)) and not re.search("[а-я]", w)
    if latin:
        for a, b in _LAT:
            w = w.replace(a, b)
        w = re.sub(r"c(?=[eiy])", "s", w)
        w = w.translate(str.maketrans({"c": "k", "q": "k", "w": "v", "y": "i", "x": "ks", "j": "z"}))
        w = re.sub(r"(?<=\w\w\w)e$", "", w)
    else:
        w = "".join(_CYR.get(ch, ch) for ch in w)
        w = w.replace("x", "ks").replace("y", "i").replace("w", "v")
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[^a-z0-9]", "", w))


def likeness(stem, words, symbols: dict[str, str]):
    """Comparing words and labels: stem: the stem of a word, words: the words of a label (numbers as digits),
    symbols: how a label of a single character is read. Returns sim and label_score."""

    @lru_cache(16384)
    def sim(a: str, b: str) -> float:
        """How similar two words or short phrases are, 0…1."""
        if a == b:
            return 1.0
        best = 0.0
        for x in {a, " ".join(stem(w) for w in a.split())}:
            for y in {b, " ".join(stem(w) for w in b.split())}:
                sx, sy = "".join(sound(w) for w in x.split()), "".join(sound(w) for w in y.split())
                if not sx or not sy:
                    continue
                if sx == sy:
                    return 0.98
                if abs(len(sx) - len(sy)) > max(len(sx), len(sy)) * 0.5:
                    continue
                best = max(best, SequenceMatcher(None, sx, sy, autojunk=False).ratio())
        # in short words one letter decides everything
        n = min(len(a), len(b))
        return best if n >= 5 else best * (0.8 if n <= 3 else 0.9)

    def label_score(query: str, name: str) -> float:
        """How well the label of an element matches what was said: “save” ↔ “Save as…”."""
        name = symbols.get(name.strip(), name)
        q, n = words(query), words(name)
        if not q or not n:
            return 0.0
        if q == n:
            return 1.0
        whole = sim(" ".join(q), " ".join(n)) if len(name) < 80 else 0.0
        used, got = set(), 0.0
        for w in q:
            best, bi = 0.0, None
            for i, v in enumerate(n[:40]):
                if i in used:
                    continue
                s = sim(w, v)
                if s > best:
                    best, bi = s, i
            if best >= 0.74:
                used.add(bi)
                got += best
        cover = got / len(q)                                  # how many of the spoken words were found
        extra = max(0, len(n) - len(used)) / max(len(n), 1)   # how much in the label is extra
        first = 0.04 if 0 in used else 0.0
        return max(whole, cover * (0.93 - 0.25 * extra) + first if cover > 0.6 else 0.0)

    return sim, label_score
