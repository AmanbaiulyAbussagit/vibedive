"""“Continue this session” and projects by name, on fake terminals."""
import asyncio

from fakes import DEV, OLD, tag
from fakes import terminals as live

from vibedive import sessions
from vibedive.decide import Verdict


@live
async def test_the_one_on_screen(d, s):
    a, b = s.open("Stickers", f"{DEV}/art-studio", x=0, focus=3), s.open("Pill", x=700, focus=1)
    s.open("Wallpaper", f"{sessions.ROOT}/desktop", space=2, focus=0)
    await d.hear("Continue this session")
    assert tag(d) == "vibedive · Pill" and d.said == ["Let’s continue."] and not s.focused
    await d.hear("Fix the button")
    assert b.got == ["Fix the button"] and not a.got
    await d.hear("Switch to the left session")
    assert tag(d) == "art-studio · Stickers"
    await d.hear("Tell this session to run the tests")
    assert b.got[-1] == "run the tests" and tag(d) == "vibedive · Pill"
    await d.hear("Leave this session")
    assert tag(d) == "" and not d.claude_mode


@live
async def test_words_after_the_name_go_to_the_session(d, s):
    t = s.open("Pill")
    await d.hear("Claude, continue this session and fix the send button.")
    assert t.got == ["fix the send button."] and tag(d) == "vibedive · Pill" and not d.said


@live
async def test_by_name_on_another_desktop(d, s):
    s.open("Pill")
    t = s.open("AI agent for drawing stickers", f"{DEV}/art-studio", space=2)
    await d.hear("Go back to the session about stickers")
    assert tag(d) == "art-studio · AI agent for drawing stickers" and s.focused == [t.window["address"]] and "Continuing: AI agent" in d.said[0]


@live
async def test_list_choice_and_unknown(d, s):
    s.open("Pill", focus=0), s.open("Stickers", f"{DEV}/art-studio", focus=1)
    await d.hear("Which sessions are open?", "stickers")
    assert sorted(d.options) == ["art-studio · Stickers", "vibedive · Pill"] and tag(d) == "art-studio · Stickers"
    await d.hear("What sessions are open?", "the first one")
    assert tag(d) in d.options[:1]
    await d.hear("Which sessions are open?", "never mind")
    assert len(d.said) == 1
    await d.hear("Quick mode")
    await d.hear("Continue the session about cucumbers", None)
    assert "Which one" in d.asked[0] and not d.claude_mode


@live
async def test_projects(d, s):
    s.open("Pill", DEV)
    for i, words in enumerate(("Open Claude Dev", "Cloud Dev.", "Open the project dev", "Start a new session in the project dev", "New session in dev"), 1):
        await d.hear(words)
        assert s.launched == [[DEV]] * i and d.dialog is d.live and tag(d) == "dev", words
        assert d.said == ["I’ve opened the project dev. What shall we do?"], words
        await d.hear("Quick mode")
    await d.hear("Open the project VibeDive and fix the send button")
    assert s.launched[-1] == [f"{DEV}/vibedive"] and s.terms[-1].got == ["fix the send button"] and not d.said
    await d.hear("Claude Desktop")                              # in the middle of a conversation too
    assert s.launched[-1] == [f"{sessions.ROOT}/desktop"] and tag(d) == "desktop"


@live
async def test_saved_session(d, s):
    s.save("Double click on a file name", sessions.ROOT, OLD)
    await d.hear("Open the session double click on a file")
    assert s.launched == [[sessions.ROOT, "--resume", OLD]] and "Double click on a file name" in d.said[0]


@live
async def test_inside_the_terminal(d, s):
    t = s.open("Pill")
    await d.hear("Continue this session")
    await d.hear("Tell me")
    t.finish("This is a long sentence of the answer. " * 20)
    for _ in range(100):
        await asyncio.sleep(0.01)
        if d.live.rest:
            break
    await d.hear("Read on")
    assert "long sentence" in d.said[0] and t.got == ["Tell me"]
    await d.hear("Switch to Haiku")                             # /model in a terminal changes the model for all new sessions too
    assert not t.got[1:] and "in its own window" in d.said[0]
    await d.hear("Make the pill rounder")
    assert t.got[-1] == "Make the pill rounder"
    await d.hear("Stop")
    assert t.keys[-1] == "Escape"


@live
async def test_busy_and_loose_wording(d, s):
    s.open("Pill")
    await d.hear("Claude")
    d.talk.busy = True
    await d.hear("Continue this session")
    assert d.dialog is d.talk and "still busy" in d.said[0]
    d.talk.busy = False
    await d.hear("Quick mode")
    d.verdicts = [Verdict("session", 0.9)]
    await d.hear("Let's go on chatting with that window where we were coding")
    assert tag(d) == "vibedive · Pill"
