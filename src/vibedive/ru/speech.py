"""Hearing and voice in Russian: which models and how to load them, what to fix in what was heard and how to read Latin letters."""

from __future__ import annotations

import re

from . import fix_numbers, one_script, own_name

EARS, VOICE = "giga-am-v3", "irina"                       # folders in models
DOT = " точка "


def recognizer(d: str, threads: int):
    import sherpa_onnx
    return sherpa_onnx.OfflineRecognizer.from_nemo_ctc(model=f"{d}/model.int8.onnx", tokens=f"{d}/tokens.txt", num_threads=threads)


def clean(text: str) -> str:
    return own_name(fix_numbers(one_script(text.replace("ТT", "T").replace("« ", "«").strip())))


WORDS = {"claude": "Клод", "claude code": "Клод Код", "telegram": "Телеграм", "youtube": "Ютуб", "github": "Гитхаб", "google": "Гугл",
         "gmail": "Джимейл", "api": "эй-пи-ай", "url": "ссылка", "json": "джейсон", "html": "эйч-ти-эм-эль", "css": "си-эс-эс",
         "python": "Пайтон", "javascript": "джаваскрипт", "node": "нод", "npm": "эн-пи-эм", "git": "гит", "commit": "коммит",
         "bash": "баш", "linux": "Линукс", "hyprland": "Хайперлэнд", "ok": "окей", "todo": "туду", "readme": "ридми", "md": "эм-дэ",
         "bug": "баг", "server": "сервер", "worker": "воркер", "workers": "воркерс", "cloudflare": "Клаудфлэр", "brave": "Брейв",
         "mcp": "эм-си-пи", "ssh": "эс-эс-эйч", "wi-fi": "вай-фай", "wifi": "вай-фай", "pdf": "пэ-дэ-эф", "ai": "эй-ай", "id": "ай-ди",
         "kaspi": "Каспи", "whatsapp": "Вотсап", "instagram": "Инстаграм", "docker": "докер", "sql": "эс-кью-эль", "js": "джей-эс",
         "py": "пай", "qml": "кью-эм-эль", "gemini": "Джемини", "sonnet": "Соннет", "opus": "Опус", "haiku": "Хайку", "bluetooth": "блютуз",
         "vibedive": "Вайб Дайв", "vibe": "вайб", "dive": "дайв"}
_PAIR = [("sch", "ш"), ("tch", "ч"), ("sh", "ш"), ("ch", "ч"), ("ph", "ф"), ("th", "т"), ("ck", "к"), ("oo", "у"), ("ee", "и"), ("ea", "и"),
         ("ou", "ау"), ("ow", "оу"), ("ay", "эй"), ("ai", "эй"), ("qu", "кв"), ("igh", "ай"), ("tion", "шн"), ("kn", "н"), ("wh", "в")]
_ONE = dict(zip("abcdefghijklmnopqrstuvwxyz", ["а", "б", "к", "д", "е", "ф", "г", "х", "и", "дж", "к", "л", "м", "н", "о", "п", "к", "р",
                                               "с", "т", "у", "в", "в", "кс", "и", "з"]))


def _latin(m: re.Match) -> str:
    w = m.group()
    low = w.lower()
    if low in WORDS:
        return WORDS[low]
    if len(w) <= 4 and w.isupper():
        return "-".join({"a": "эй", "b": "би", "c": "си", "d": "ди", "e": "и", "f": "эф", "g": "джи", "h": "эйч", "i": "ай", "j": "джей",
                         "k": "кей", "l": "эль", "m": "эм", "n": "эн", "o": "оу", "p": "пи", "q": "кью", "r": "ар", "s": "эс", "t": "ти",
                         "u": "ю", "v": "ви", "w": "дабл-ю", "x": "икс", "y": "уай", "z": "зед"}[c] for c in low)
    s = re.sub(r"(?<=[^aeiouy])e$", "", low)
    for a, b in _PAIR:
        s = s.replace(a, b)
    s = re.sub(r"c(?=[eiy])", "с", s)
    return "".join(_ONE.get(ch, ch) for ch in s)


def readable(t: str) -> str:
    """Latin letters and signs → Russian words."""
    t = re.sub(r"[A-Za-z][A-Za-z'’-]*", _latin, t)
    return t.replace("%", " процентов").replace("₸", " тенге").replace("$", " долларов").replace("№", "номер ").replace("→", ", ").replace("&", " и ")
