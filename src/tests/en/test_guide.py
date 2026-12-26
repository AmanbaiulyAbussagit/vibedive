"""Check local examples and routing; a model response is not a parser test."""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.en import talk as T
from vibedive.grammar import Grammar, is_stop
from vibedive.lang import norm
from fakes import desktop_names

G = Grammar(desktop_names({"Telegram": "org.telegram.desktop"}))      # an app that may be missing on this computer
MODEL = {"What does this say?", "Write to Mom that I'll be late", "translate this", "what is this?", "Click here", "Move the red one to where the blue arrow points", "look into what went wrong",
         "tell me the weather in any city", "Open the session about wallpapers", "Go back to the session about stickers", "Find my chat with Alikhan", "that one, the first"}
TALK = {"start over": T.ANEW, "Think harder": T.DEEPER, "answer faster": T.FASTER, "switch to Opus": T.MODEL, "Continue in the terminal": T.TERMINAL, "Read on": T.READ_ON}


def phrases() -> list[str]:
    out = []
    for f in ("../README.md", "../docs/guide.md"):
        for line in open(f"{ROOT}/{f}", encoding="utf-8"):
            if line.startswith("| “"):
                out += re.findall(r"“([^”]+)”", line.split("|")[1])
    return sorted({x.replace("*", "") for x in out if "…" not in x})


def test_there_are_enough():
    assert len(phrases()) > 50


@pytest.mark.parametrize("text", phrases())
def test_said_in_the_guide(text):
    if text in MODEL:
        if text in ("What does this say?", "Write to Mom that I'll be late"):
            p = G.parse(text)
            assert not p.cmds and p.rest == text
        else:
            pytest.skip("Requires a live model or a screen; not covered by the local parser")
        return
    if text in TALK:
        assert TALK[text].fullmatch(norm(text))
        return
    p = G.parse(text)
    assert p.cmds and not p.rest or is_stop(norm(text)), p
    expected = {
        "Open the browser": ("open", {"kind": "app"}),
        "workspace two": ("ws", {"n": 2}), "close the window": ("win", {"do": "close"}),
        "Click compose": ("click", {"label": "compose"}), "Show numbers": ("ctl", {"do": "numbers"}),
        "click number five": ("pick", {"n": 5}), "Type I'll be there in an hour": ("type", {"text": "I'll be there in an hour"}),
        "Claude, fix the tests": ("claude", {"text": "fix the tests"}),
    }
    if text in expected:
        op, args = expected[text]
        assert len(p.cmds) == 1 and p.cmds[0].op == op and args.items() <= p.cmds[0].a.items()
    if text.startswith("Claude, "):
        assert p.cmds[0].op in ("claude", "session")


def test_links_and_files():
    """Links inside the guide and README lead to something that exists."""
    for f in ("../README.md", "../docs/guide.md"):
        text = open(f"{ROOT}/{f}", encoding="utf-8").read()
        for link in re.findall(r"\]\(([^)#\s]+)?(?:#([^)]+))?\)", text):
            path, anchor = link
            if path.startswith("http"):
                continue
            target = os.path.normpath(os.path.join(ROOT, os.path.dirname(f), path)) if path else f"{ROOT}/{f}"
            assert os.path.exists(target), link
            if anchor:
                heads = [re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"(?m)^#+ (.+)$", open(target, encoding="utf-8").read())]
                assert anchor in heads, (link, heads)
