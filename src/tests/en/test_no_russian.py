"""There is no Russian in the English conversation words and model prompts. This file is not part of the separate English version."""
import re

from vibedive.en import prompts
from vibedive.en import talk as T
from vibedive.lang import LANG

CYR = re.compile("[а-яё]", re.I)


def test_no_russian_left():
    for name in ("PILOT", "VOICE", "TOOLS", "TEACH"):
        assert not CYR.search(str(getattr(prompts, name))), name
    assert not [k for k, v in vars(T).items() if not k.startswith("__") and CYR.search(getattr(v, "pattern", str(v)))]


def test_language():
    assert LANG == "en"
