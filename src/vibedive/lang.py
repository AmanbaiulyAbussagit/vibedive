"""The language of the assistant. Everything that depends on it is in vibedive/en:
__init__: words, numbers and similarity, grammar: commands, names: apps and sites, labels: the names of buttons, decide and prompts: words for the models, speech: hearing and voice."""

from __future__ import annotations

from importlib import import_module

from .config import LANG

RU = LANG == "ru"


def tr(ru, en):
    return ru if RU else en


def pack(name: str):
    """A file of the language: pack("grammar") → vibedive/en/grammar.py."""
    return import_module(f"{__package__}.{LANG}.{name}")


_words = import_module(f"{__package__}.{LANG}")
NOT, NUM_RE, ORD_RE, Tok = _words.NOT, _words.NUM_RE, _words.ORD_RE, _words.Tok
fix_numbers, label_score, norm, number, one_script = _words.fix_numbers, _words.label_score, _words.norm, _words.number, _words.one_script
opposite, sim, sound, stem, tokens = _words.opposite, _words.sim, _words.sound, _words.stem, _words.tokens
