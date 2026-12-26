"""The language is chosen once per process: Russian tests are tests/test_*.py, English ones are tests/en with VIBEDIVE_LANG=en."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("VIBEDIVE_LANG", "ru")
# Unit tests must never send IPC commands to the actual compositor.
os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
collect_ignore_glob = ["test_*.py"] if os.environ["VIBEDIVE_LANG"] == "en" else ["en/*"]

from fakes import NAMES, Pupil, claude_desk  # noqa: E402

from vibedive.grammar import Grammar  # noqa: E402
from vibedive.learn import Learned  # noqa: E402


@pytest.fixture
def L(tmp_path):
    return Learned(str(tmp_path / "skills"))


@pytest.fixture
def G(L):
    return Grammar(NAMES, L)


@pytest.fixture
def d(L, G, tmp_path):
    return Pupil(L, G, tmp_path)


@pytest.fixture
def screen(tmp_path, monkeypatch):
    return claude_desk(tmp_path, monkeypatch)
