"""Drawing (right Ctrl) and “listen without acting” (right Alt)."""
from fakes import BLUE, RED, draw, end, finish, say, shots
from fakes import drawing as live

from vibedive.ax import El
from vibedive.sketch import Sketch


def test_places():
    s = Sketch([RED, BLUE], *[shots()[0]] * 2, 1280.0)
    assert s.places(1.5, [El(14, 43, "Compose", 50, 50, 80, 30), El(3, 43, "Send", 300, 200, 400, 60)]).splitlines() == [
        "1. red: circled [15, 45, 135, 105], elements: 14 “Compose”", "2. blue: an arrow points to [450, 300], elements: 3 “Send”"]


@live
async def test_marks_go_to_the_model(d, monkeypatch):
    draw(d, RED)
    await d.hear("Click here")
    (phrase, s, (text, shot)), = d.seen
    assert phrase == "Click here" and shot is s.jpeg and "14 “Compose”" in text and not d.drawing
    d.draw(True)
    await d.hear("Workspace two")                            # nothing is circled yet: an ordinary command
    assert d.actor.ran == ["Workspace 2"] and d.drawing and len(d.seen) == 1
    d.draw(False)


@live
async def test_marks_for_claude(d, monkeypatch):
    draw(d, RED, BLUE)
    await d.hear("Claude, move the red one to where the blue arrow points")
    got, = d.talk.sent
    assert got.startswith("move the red one to where the blue arrow points\n\n(I marked this on the screen.") and "2. blue: an arrow points to [450, 300]" in got


@live
async def test_listening_without_acting(d, monkeypatch):
    got = []
    monkeypatch.setattr(d, "phrase", lambda text, done=None: got.append(text))
    d.command("listen")
    say(d, "Open the mail.", "Stop.", "Workspace two")       # neither commands nor “stop” work
    assert not got and d.gathered == ["Open the mail.", "Workspace two"] and d._mode() == "Taking notes"
    end(d)
    await finish(d)
    assert got == ["Open the mail. Workspace two"] and d.gathered is None
