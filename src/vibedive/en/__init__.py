"""English text: words tied to the original line, numbers in words, similarity of sound."""

from __future__ import annotations

import re
from functools import lru_cache

from ..text import Tok, likeness, sound

# words with a hyphen are separate (“full-screen”, “twenty-five”), an apostrophe is a part of the word (“what's” → whats)
WORD = re.compile(r"\d+(?:st|nd|rd|th)\b|\d+(?:[.,:]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)*|[%@#&+]", re.I)
SAME = {"okay": "ok", "claud": "claude", "klaud": "claude", "colour": "color", "maximise": "maximize", "minimise": "minimize", "ctrl": "control", "esc": "escape",
        "cancelled": "canceled", "grey": "gray", "favourite": "favorite", "centre": "center", "mum": "mom", "mums": "moms", "mommy": "mom", "mummy": "mom"}      # recognition and people write it both ways


def tokens(text: str) -> list[Tok]:
    out, prev = [], 0
    for m in WORD.finditer(text):
        w = re.sub("['’]", "", m.group().lower()).replace("ё", "е")
        out.append(Tok(SAME.get(w, w), m.start(), m.end(), bool(re.search(r"[,.;:!?]", text[prev:m.start()]))))
        prev = m.end()
    return out


def norm(text: str) -> str:
    return " ".join(t.norm for t in tokens(text))


# ── misheard words ──────────────────────────────────────────────────────────────────
_NOUN = r"(?! (?:bars?|watch(?:es)?|shops?|sites?|spots?|trips?|masks?|suits?|boats?|lights?|computers?|classes|lessons?|cent(?:er|re)s?)\b)"      # “five dive bars” is not the name
_HEARD = [(re.compile(a, re.I), b) for a, b in (
    # its own name: “Five dive, open the mail”, “the project via dive”
    (rf"^((?:hey|ok|okay),? )?(?:(?:five|fight|wide|white|vide|vied|phy|phi|vi) dives?|vi ?bive|vidive),? (?=\w){_NOUN.replace('(?! ', '(?!')}", r"\1VibeDive, "),
    (rf"\b(?:vibes?|vybe|fibe|five|fi|phi|phy|fied|vied|vide|vai|via|vi)[- ]dive\b{_NOUN}|\bvib(?:edives?|e[- ](?:dives|bive|byve|vive|ive)|ev)\b|\bvi bive\b|\bvidive\b", "VibeDive"),
    # joined and separate
    (r"\byou[- ]?(?:tube|tub)\b", "YouTube"), (r"\b(open|launch|start) what'?s (?:up|app|happen)\b", r"\1 WhatsApp"), (r"\bwhat'?s[- ]?app?\b", "WhatsApp"), (r"\btele[- ]gram\b", "Telegram"),
    (r"\bscreen[- ]shot", "screenshot"), (r"\bwork[- ]space", "workspace"), (r"\bdesk[- ]top", "desktop"), (r"\bper[- ]cent\b", "percent"), (r"\bwi[- ]fi\b", "Wi-Fi"), (r"\bblue[- ]tooth\b", "Bluetooth"),
    (r"\bface[- ]book\b", "Facebook"), (r"\bgit[- ]hub\b", "GitHub"), (r"\binsta[- ]gram\b", "Instagram"), (r"\bnet[- ]flix\b", "Netflix"), (r"\bchat g\.? ?p\.? ?t\b\.?", "ChatGPT"),
    (r"\b(to|on|in) work(?:s|ed)? ?(?:this|these|stays|stick|place|pays|base|face|pace|paste) (?=(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b)", r"\1 workspace "),
    (r"\blo?o?w?f[iy]e?\b|\blow?[- ]fi(?:ne)?\b", "lo-fi"), (r"\b(open|launch|close|search|on) you t(?:wo|oo|u)\b", r"\1 YouTube"), (r"\bno\. ?(?=\d)", "number "),
    (r"^((?:hey|hi|ok|okay),? )?(?:quad|clot|glod|klod)(?=[,. ])", r"\1Claude"), (r"^hey,? (?:cold|called|clad|cloud|clown)\b", "Hey Claude"),
    # what sounds similar at the beginning of a command: on the left is what requests never begin with
    (r"^(?:up (?:in|on)|op|openp) (?=\w)", "Open "), (r"^good back\b", "Go back"), (r"^hypes? (?=\w)", "Type "), (r"^we load\b", "Reload"), (r"^(?:love|lop|loock|lobbed|luck) (?=(?:the|my) screen)", "Lock "),
    (r"^(?:we |may |they |then a?)?(?:mi?mi[sz]ed?|m[ai]zed?|mimimize) (?=(?:the|this) window|it\b)", "Minimize "), (r"^(?:show?|chill|shell|shill) (?:n|l)umbers\b", "Show numbers"),
    (r"^(?:prow|throe|throwa?|[bp]ro) ?away(?= (?:this|that|the|it|my|all|these|those)\b)", "Throw away"), (r"\bdraught(s?)\b", r"draft\1"),
    (r"^[bchkpt][ae]n[cs]el(?=[.!,]?$| (?:that|it|this|the)\b)", "Cancel"), (r"^yet(?=[.!]?$)", "Yep"), (r"^cop(?=[.!]?$)", "Stop"),
    (r"^tone (?=(?:it|(?:the|this) (?:volume|music|sound)) (?:up|down)\b)", "Turn "),
    (r"^next (?:tract|trot|truck|chuck|tracked)\b", "Next track"), (r"\b(close|closed|new|next|previous|this|another|last|first|second|third|fourth|fifth) ((?:the |this )?)(?:tap|tub|tow|gap)(?=[.!?]?$| and\b)", r"\1 \2tab"))]
_HOMO = {"to": "two", "too": "two", "tu": "two", "for": "four", "won": "one", "ate": "eight", "tree": "three", "free": "three", "sex": "six"}


def fix_numbers(text: str) -> str:
    """What the hearing model writes wrong: “workspace to” → “workspace two”, “you tube” → “YouTube”."""
    for pat, good in _HEARD:
        text = pat.sub(good, text)
    return re.sub(rf"\b(workspace|desktop|tab|number|option)(,?) ({'|'.join(_HOMO)})(?=\s*(?:[.,!?;]|$|(?:and|then|please)\b))",
                  lambda m: f"{m[1]} {_HOMO[m[3].lower()]}", text, flags=re.I)


def one_script(text: str) -> str:
    return text


# ── numbers ────────────────────────────────────────────────────────────────────
_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)} | {"fourty": 40}
_ORD = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth "
                                   "eighteenth nineteenth".split(), 1)} | {"twentieth": 20, "thirtieth": 30, "last": -1}
_WORDS = "|".join(sorted([*_UNITS, *_TENS], key=len, reverse=True))
_BIG = "hundred|thousand"
NUM_RE = rf"(?:\d+(?:[.,]\d+)?|(?:a (?:{_BIG})|{_WORDS})(?: (?:and )?(?:{_WORDS}|{_BIG}))*)"
ORD_RE = rf"(?:\d+(?:st|nd|rd|th)|(?:(?:twenty|thirty) )?(?:{'|'.join(sorted(_ORD, key=len, reverse=True))}))"


@lru_cache(8192)
def number(s: str | None) -> float | None:
    """“twenty five” → 25, “50” → 50, “second” → 2, “last” → -1."""
    if not s:
        return None
    s = s.strip().lower().replace("-", " ")
    if m := re.match(r"\d+(?:,\d{3})+\b|\d+(?:[.,]\d+)?", s):
        t = m.group()
        v = float(t.replace(",", "") if re.fullmatch(r"\d+(?:,\d{3})+", t) else t.replace(",", "."))
        return int(v) if v == int(v) else v
    total, cur, seen = 0, 0, False
    for w in s.split():
        if w in _UNITS:
            cur += _UNITS[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w == "hundred":
            cur = max(cur, 1) * 100
        elif w == "thousand":
            total, cur = total + max(cur, 1) * 1000, 0
        elif w in _ORD:
            return -1 if w == "last" else total + cur + _ORD[w]
        elif w in ("and", "a"):
            continue
        else:
            return None
        seen = True
    return total + cur if seen else None


# ── similarity of sound ────────────────────────────────────────────────────────
@lru_cache(8192)
def stem(w: str) -> str:
    """Without the plural: “downloads” → “download”, “batteries” → “battery”."""
    if len(w) < 4 or not w.endswith("s") or w.endswith(("ss", "us", "is", "news")):
        return w
    return w[:-3] + "y" if w.endswith("ies") and len(w) > 4 else w[:-2] if w.endswith(("shes", "ches", "xes", "sses")) else w[:-1]


_SYM = {"=": "equals", "+": "plus", "-": "minus", "−": "minus", "–": "minus", "×": "times", "÷": "divide", "/": "divide", "*": "times", "%": "percent",
        "?": "help", "✕": "close", "…": "more", "⋮": "menu", "√": "root", "π": "pi", "(": "bracket", ")": "bracket", ",": "comma", ".": "point"}


def _label(text: str) -> list[str]:
    """The words of a label without articles, numbers as digits: “the second tab” and “Tab 2” are compared the same way."""
    w = [str(number(t.norm)) if t.norm in _UNITS or t.norm in _TENS else t.norm for t in tokens(text)]
    return [x for x in w if x not in ("the", "a", "an")] or w


sim, label_score = likeness(stem, _label, _SYM)

# ── words that are almost the same but have different meanings ──────────────────────────────────
NOT = {"not", "dont", "never", "without"}
PREFIXES = ("", "un", "dis", "en", "in", "de", "im", "ex", "up", "down", "re", "out", "pre", "post", "mis")
_PAIRS = [set(p.split()) for p in ("on off", "in out", "minimize maximize", "monday sunday", "tuesday thursday", "start stop", "more less", "before after", "morning evening", "his her", "north south", "east west")]


def opposite(a: str, b: str) -> bool:
    """“mute” and “unmute”, “Tuesday” and “Thursday” sound almost the same but mean different things."""
    if {a, b} in _PAIRS:
        return True
    ra = [(p, a[len(p):]) for p in PREFIXES if a.startswith(p) and len(a) - len(p) >= 3]
    rb = [(p, b[len(p):]) for p in PREFIXES if b.startswith(p) and len(b) - len(p) >= 3]
    return any(p != q and x == y for p, x in ra for q, y in rb)


__all__ = ["NOT", "NUM_RE", "ORD_RE", "Tok", "fix_numbers", "label_score", "norm", "number", "one_script", "opposite", "sim", "sound", "stem", "tokens"]
