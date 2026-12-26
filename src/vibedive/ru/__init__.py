"""Russian text: words tied to the original string, numbers in words, likeness “by ear”."""

from __future__ import annotations

import re
from functools import lru_cache

from ..text import Tok, likeness, sound

WORD = re.compile(r"\d+(?:[.,:]\d+)*|[^\W\d_]+(?:[-'’][^\W\d_]+)*|[%@#&+]")


SAME = {"stop": "стоп", "claude": "клод", "ok": "ок", "okay": "окей", "enter": "энтер", "escape": "эскейп", "vibedive": "вайбдайв"}   # recognition writes it now one way, now the other


_TO_LAT = str.maketrans("авекмнорстух", "abekmhopctyx")
_TO_CYR = str.maketrans({"a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "и", "j": "дж", "k": "к",
                         "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "q": "к", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в",
                         "w": "в", "x": "кс", "y": "и", "z": "з"})


def _one_script(w: str) -> str:
    """Recognition sometimes mixes alphabets in one word: “Сtop” with a Russian С. Bring it to one."""
    lat, cyr = len(re.findall("[a-z]", w)), len(re.findall("[а-я]", w))
    if not lat or not cyr:
        return w
    if "-" in w:                                    # “web-сайт” is two honest words
        return "-".join(_one_script(p) for p in w.split("-"))
    look = w.translate(_TO_LAT)
    if lat > cyr and re.fullmatch("[a-z]+", look) and not w.startswith("с"):
        return look                                 # “Сhrome” only looks as if it starts with the sound “s”, see below
    if look.startswith("ch") and re.fullmatch("[a-z]+", look):
        return look
    out, was_lat = "", None
    for ch in w:
        c, is_lat = ch.translate(_TO_CYR), "a" <= ch <= "z"
        if not (out and was_lat is not None and is_lat != was_lat and out[-1] == c):      # “Стоop”: the “o” at the joint is written twice
            out += c
        was_lat = is_lat
    return out


_NUMS = ("одиннадцат двенадцат тринадцат четырнадцат пятнадцат шестнадцат семнадцат восемнадцат девятнадцат двадцат тридцат сорок "
         "пятьдесят шестьдесят семьдесят восемьдесят девяност сто двест трист четырест пятьсот шестьсот семьсот восемьсот девятьсот").split()


def fix_numbers(text: str) -> str:
    """Recognition at times mixes digits with the letters of a number: “1венадцать” → “двенадцать”, “17мнадца” → “17”."""
    def back(m: re.Match) -> str:
        glued, digits, tail = m[1], m[2], m[3].lower()
        word = next((w for w, n in {**_UNITS, **_TENS, **_HUND}.items() if n == int(digits)), "")
        if len(tail) >= 3 and tail in word:                # the digits are already right, a piece of the word is left over
            return glued + (" " if glued else "") + digits
        w = next((n for n in _NUMS if tail.startswith(n[1:]) and len(tail) - len(n) < 4), None) if len(digits) == 1 else None
        return f"{glued}{' ' if glued else ''}{w[0]}{m[3]}" if w else m.group()
    text = re.sub(r"\b(стол\w*|сто|экран\w*|номер|вкладк\w+) (?:д(?=2|9)|т(?=3)|ч(?=4)|п(?=5)|ш(?=6)|с(?=7)|в(?=8))(\d)\b", r"\1 \2", text, flags=re.I)      # “стол д2”
    return re.sub(r"([а-яё]?)(\d{1,3})([а-яё]{3,})", back, text, flags=re.I)


_NAME = re.compile(r"f(?:(?:a?i|hi)[pft]?|a?i?p)e?(?:t(?:ai|i)fe?|(?P<one>tefe?|tfe?))")      # вайбдайв, вайпдайв, WibeDive, White Dive, VibeDev


def own_name(text: str) -> str:
    """Recognition writes our own name in a dozen ways: “Вайп дайв”, “Wibe Dive”. The sound of one word or two neighbors is compared."""
    words = [(m.start(), m.end(), re.sub(r"(.)\1+", r"\1", sound(m.group()).translate(str.maketrans("bvgdz", "pfkts")))) for m in WORD.finditer(text)]
    for i in reversed(range(len(words))):
        for n in (2, 1):
            part = words[i:i + n]
            if len(part) < n or n == 2 and (min(len(w) for _, _, w in part) < 2 or text[part[0][1]:part[1][0]].strip(" -")):      # “введи в поле” is not the name
                continue
            m = _NAME.fullmatch("".join(w for _, _, w in part))
            if m and not (n == 2 and (m["one"] or not re.match("t", part[1][2]))):
                text = text[:part[0][0]] + "VibeDive" + text[part[-1][1]:]
                break
    return text


def tokens(text: str) -> list[Tok]:
    out, prev = [], 0
    for m in WORD.finditer(text):
        w = re.sub(r"^([бгдклмнпртфхчш])\1+(?=[аеиоуыэюяр])", r"\1", _one_script(m.group().lower().replace("ё", "е")))      # a stammer: “ддай”
        out.append(Tok(SAME.get(w, w), m.start(), m.end(),
                       bool(re.search(r"[,.;:!?]", text[prev:m.start()]))))
        prev = m.end()
    return out


def norm(text: str) -> str:
    return " ".join(t.norm for t in tokens(text))


_ALIKE = str.maketrans("aceopxykmtbhABCEHKMOPTX", "асеорхукмтвнАВСЕНКМОРТХ")


def one_script(text: str) -> str:
    """Now and then recognition writes a Russian word with a Latin letter: “браoузер”."""
    return re.sub(r"\w*[а-яё]\w*", lambda m: m[0].translate(_ALIKE), text, flags=re.I)


# ── numbers ────────────────────────────────────────────────────────────────────
_UNITS = {"ноль": 0, "один": 1, "одну": 1, "одна": 1, "одно": 1, "два": 2, "две": 2, "три": 3, "четыре": 4,
          "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11,
          "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16,
          "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19, "пару": 2, "полтора": 1.5, "полторы": 1.5}
_TENS = {"двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70,
         "восемьдесят": 80, "девяносто": 90}
_HUND = {"сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500, "шестьсот": 600,
         "семьсот": 700, "восемьсот": 800, "девятьсот": 900}
_THOUS = {"тысяча", "тысячу", "тысячи", "тысяч"}
_ORD = [("одиннадцат", 11), ("двенадцат", 12), ("тринадцат", 13), ("четырнадцат", 14), ("пятнадцат", 15),
        ("шестнадцат", 16), ("семнадцат", 17), ("восемнадцат", 18), ("девятнадцат", 19), ("двадцат", 20),
        ("перв", 1), ("втор", 2), ("трет", 3), ("четверт", 4), ("пят", 5), ("шест", 6), ("седьм", 7),
        ("восьм", 8), ("девят", 9), ("десят", 10), ("последн", -1)]
_ORD_END = r"(?:ый|ий|ой|ая|яя|ое|ее|ую|юю|ого|его|ом|ем|ым|им|ье|ья|ью|ьего|ьем|ей|ые|ие)"
NUM_WORDS = "|".join(sorted([*_UNITS, *_TENS, *_HUND, *_THOUS], key=len, reverse=True))
NUM_RE = rf"(?:\d+(?:[.,]\d+)?|(?:{NUM_WORDS})(?: (?:{NUM_WORDS}))*)"
ORD_RE = rf"(?:\d+(?:-?(?:й|я|е|ю|ый|ой|ая|ое|ую|го|м))?|(?:{'|'.join(s for s, _ in _ORD)}){_ORD_END})"


@lru_cache(8192)
def number(s: str | None) -> float | None:
    """“двадцать пять” → 25, “50” → 50, “вторую” → 2, “последний” → -1."""
    if not s:
        return None
    s = s.strip().lower().replace("ё", "е")
    m = re.match(r"\d+(?:[.,]\d+)?", s)
    if m:
        v = float(m.group().replace(",", "."))
        return int(v) if v == int(v) else v
    total, cur, seen = 0, 0, False
    for w in s.split():
        if w in _UNITS:
            cur += _UNITS[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w in _HUND:
            cur += _HUND[w]
        elif w in _THOUS:
            total, cur = total + max(cur, 1) * 1000, 0
        else:
            for stem, v in _ORD:
                if re.fullmatch(stem + _ORD_END, w):
                    return v
            return None
        seen = True
    return total + cur if seen else None


# ── similarity of sound ────────────────────────────────────────────────────────
_ENDINGS = ("ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ах", "ях", "ов", "ев", "ей", "ом", "ем", "ой",
            "ою", "ую", "юю", "ая", "яя", "ое", "ее", "ые", "ие", "ый", "ий", "ам", "ям", "а", "я", "о", "е", "и",
            "ы", "у", "ю", "ь", "й")


@lru_cache(8192)
def stem(w: str) -> str:
    """A rough stem of a Russian word: “телеграме” → “телеграм”, “настройки” → “настройк”."""
    if not re.search("[а-я]", w):
        return w
    for e in _ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 3:
            return w[: -len(e)]
    return w


_SYM = {"=": "равно", "+": "плюс", "-": "минус", "−": "минус", "–": "минус", "×": "умножить", "÷": "разделить", "/": "разделить",
        "*": "умножить", "%": "процент", "?": "справка", "✕": "закрыть", "…": "еще", "⋮": "меню", "√": "корень", "π": "пи",
        "(": "скобка", ")": "скобка", ",": "запятая", ".": "точка"}


def _words(text: str) -> list[str]:
    return [str(number(t.norm)) if t.norm in _UNITS or t.norm in _TENS or t.norm in _HUND else t.norm for t in tokens(text)]


sim, label_score = likeness(stem, _words, _SYM)

# ── words that are almost the same but have different meanings ──────────────────────────────────
NOT = {"не"}
PREFIXES = ("пере", "раз", "рас", "при", "про", "под", "вы", "от", "за", "из", "ис", "об", "по", "на", "до", "с", "в", "у", "о")


def opposite(a: str, b: str) -> bool:
    """“включи” (turn on) and “выключи” (turn off) sound almost the same but mean different things."""
    ra = [(p, a[len(p):]) for p in PREFIXES if a.startswith(p) and len(a) - len(p) >= 3]
    rb = [(p, b[len(p):]) for p in PREFIXES if b.startswith(p) and len(b) - len(p) >= 3]
    return any(p != q and sim(x, y) >= 0.85 for p, x in ra for q, y in rb)


__all__ = ["NOT", "NUM_RE", "ORD_RE", "Tok", "fix_numbers", "label_score", "norm", "number", "one_script", "opposite", "own_name", "sim", "sound", "stem", "tokens"]
