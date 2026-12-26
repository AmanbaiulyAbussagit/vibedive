"""The words of a conversation with Claude and the briefs for the models."""
import re

import pytest

from vibedive.en import prompts
from vibedive.en import talk as T
from vibedive.grammar import Grammar
from vibedive.lang import norm
from vibedive.learn import kind
from fakes import desktop_names

G = Grammar(desktop_names({}))


def full(pat, *phrases):
    return [t for t in phrases if not pat.fullmatch(norm(t))]


def test_requests_inside_a_conversation():
    assert not full(T.ANEW, "Start over", "Start a new session", "Let's start from scratch", "New conversation", "forget everything", "begin a new chat")
    assert not full(T.TERMINAL, "Open this in the terminal", "Continue in the terminal", "Move this conversation to the terminal", "Let's continue in the terminal", "Switch to the terminal")
    assert not full(T.READ_ON, "Read the rest", "Read on", "What's next?", "keep reading", "and the rest", "Read me everything")
    assert not full(T.DEEPER, "Think harder", "Think a bit longer", "please think more carefully")
    assert not full(T.FASTER, "Answer faster", "think less", "reply a bit quicker")
    assert [T.MODEL.fullmatch(norm(t))[1] for t in ("Switch to Opus", "use the sonnet model", "Change the model to Haiku, please")] == ["opus", "sonnet", "haiku"]
    for pat in (T.ANEW, T.TERMINAL, T.READ_ON, T.DEEPER, T.FASTER, T.MODEL):          # Claude's ordinary work does not get here
        assert len(full(pat, "Read the file config.toml", "Think about the design", "Write a sonnet", "Open the terminal and run the tests", "Start the server", "Answer the question faster")) == 6


def test_conversation_is_not_a_session():
    """“Continue in the terminal” in the middle of a conversation moves it there instead of looking for a session on the screen."""
    for t in ("Continue in the terminal", "Start a new session", "Start over", "Open this in the terminal"):
        assert not G.about_session(t), t
    for t in ("Continue this session", "Continue in this terminal", "Continue the session on my screen"):
        assert G.about_session(t), t


@pytest.mark.parametrize("said, rest", [("Claude, fix the tests", "fix the tests"), ("Hey Claude, what's up?", "what's up?"), ("Cloud, fix it", "fix it"),
                                        ("Cloud servers are down", "Cloud servers are down")])
def test_name(said, rest):
    assert T.NAME.sub("", said) == rest


def test_claude_is_called():
    assert all(T.CALLED.match(norm(t)) for t in ("Claude, fix the tests", "Hey Claude, what's on my screen", "Claude, can you fix it"))
    assert not any(T.CALLED.match(norm(t)) for t in ("Claude", "Claude, continue this session", "Claude, open the VibeDive project", "Cloud servers"))


def test_help_and_prompts_show_phrases_that_work():
    """Everything that the hints and the brief promise in quotes is understood without a model."""
    for t in ("open the browser", "find cats on YouTube", "click compose", "scroll down", "make it louder"):
        assert t in T.HELP and G.understands(t), t
    c, = G.parse("evolution mode").cmds
    assert (c.op, c.a["do"]) == ("ctl", "evo") and "“evolution mode”" in T.HELP
    a, b = prompts.TEACH.index("1. A phrase"), prompts.TEACH.index("2. An exact action")
    promised = [x for x in re.findall(r"“([^”…{]+)”", prompts.TEACH[a:b])]
    assert len(promised) > 20 and not [x for x in promised if not G.understands(x)]


@pytest.mark.parametrize("step, what", [
    ("open Telegram and YouTube", "phrase"), ("type hello and press enter", "phrase"), ("click compose", "phrase"), ("scroll to the bottom", "phrase"), ("right click on the file", "phrase"),
    ("press enter and open YouTube", "phrase"), ("wait two seconds", "phrase"), ("look at my screen", "phrase"),
    ("type “hello and press enter”", "act"), ("click “Compose”", "act"), ('click "Compose"', "act"), ("click 5", "act"), ("click 200 340 Compose", "phrase"), ("click 200 340", "act"), ("open “brave”", "act"),
    ("press ctrl+n", "act"), ("press enter", "act"), ("scroll down 5", "act"), ("wait 500", "act"), ("look", "act"), ("url https://example.com", "act"), ("site temp mail", "act"), ("run ./weather.py {city}", "run")])
def test_exact_action_or_phrase(step, what):
    """An ordinary request begins with the same words as the language of the pilot."""
    assert kind(step) == what
