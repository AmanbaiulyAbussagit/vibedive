"""Hearing and voice: which models there are and how to load them, what to correct in what was heard and how to read other alphabets."""

from __future__ import annotations

import re
import tempfile

from . import fix_numbers

EARS, VOICE = "giga-am-v4", "kristin"                     # folders in models
DOT = " dot "
# Words of commands that the model should expect more than others. The strength of the hints is 0.75: at 1.5 the model hears “Claude Claude Claude” in any speech
HINTS = ["Claude", "Hey Claude", "stop", "yes", "no", "yeah", "nope", "cancel", "mute", "unmute", "pause", "play", "louder", "quieter", "volume up", "volume down", "next track", "next song",
         "new tab", "close the tab", "close the window", "go back", "reload", "refresh", "scroll down", "scroll up", "full screen", "minimize", "screenshot", "lock the screen", "show numbers",
         "press", "click", "type", "search", "find", "open", "send", "send it", "delete", "compose", "switch to", "workspace", "browser", "terminal", "session", "timer",
         "YouTube", "Telegram", "WhatsApp", "lo-fi", "work mode", "evolution mode", "forget the command", "when I say", "I meant", "not that"]


def recognizer(d: str, threads: int):
    import sherpa_onnx
    with tempfile.TemporaryDirectory(prefix="vibedive-") as tmp:  # the hints are read during loading, the files are not needed afterwards
        with open(f"{d}/tokens.txt", encoding="utf-8") as f:
            pieces = [ln.rsplit(" ", 1)[0] for ln in f.read().splitlines()]
        with open(f"{tmp}/vocab", "w", encoding="utf-8") as f:
            f.writelines(f"{p}\t{-i}\n" for i, p in enumerate(pieces) if p != "<blk>")
        with open(f"{tmp}/hints", "w", encoding="utf-8") as f:
            f.writelines(f"{h}\n" for h in dict.fromkeys(x for w in HINTS for x in (w, w[0].upper() + w[1:])))
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=f"{d}/encoder.int8.onnx", decoder=f"{d}/decoder.onnx", joiner=f"{d}/joiner.onnx", tokens=f"{d}/tokens.txt", num_threads=threads, model_type="nemo_transducer",
            decoding_method="modified_beam_search", max_active_paths=4, modeling_unit="bpe", bpe_vocab=f"{tmp}/vocab", hotwords_file=f"{tmp}/hints", hotwords_score=0.75)


def clean(text: str) -> str:
    return fix_numbers(re.sub(r"\s+", " ", text.replace('"', " ")).strip())      # it puts names in quotes: Play"Poker Face" by…


WORDS = {"hyprland": "hyper land", "json": "jason", "npm": "N P M", "mcp": "M C P", "qml": "Q M L", "todo": "to do", "readme": "read me", "wifi": "wi-fi", "kaspi": "kaspee", "js": "J S", "py": "pie",
         "md": "M D", "toml": "tom L", "gui": "gooey", "cli": "C L I", "ssh": "S S H", "ui": "U I", "id": "I D", "vibedive": "vibe dive"}
_CYR = dict(zip("абвгдезийклмнопрстуфхцчшщъыьэюя", ["a", "b", "v", "g", "d", "e", "z", "ee", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "oo", "f", "h", "ts", "ch", "sh", "sch", "", "i", "", "e", "yu", "ya"]))
_CYR |= {"ё": "yo", "ж": "zh", "қ": "k", "ң": "ng", "ғ": "g", "ү": "u", "ұ": "u", "ө": "o", "һ": "h", "ә": "a", "і": "i"}


def _cyrillic(m: re.Match) -> str:
    s = "".join(_CYR.get(ch, ch) for ch in m.group().lower())
    return s.capitalize() if m.group()[:1].isupper() else s


def readable(t: str) -> str:
    """Cyrillic and symbols → what the voice can read."""
    t = re.sub(r"[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]+", _cyrillic, t)
    t = re.sub(r"[A-Za-z]+", lambda m: WORDS.get(m.group().lower(), m.group()), t)
    return t.replace("₸", " tenge").replace("№", "number ").replace("→", ", ").replace("&", " and ")
