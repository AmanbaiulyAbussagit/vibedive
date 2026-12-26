"""Drawing: a place on the screen was circled and the human said what to do with it."""
import asyncio
import json
import os

from fakes import BLUE, RED, WRITE, draw, shots
from fakes import drawing as live

from vibedive import daemon, sketch
from vibedive.ax import El
from vibedive.decide import Verdict
from vibedive.sketch import Sketch
from vibedive.task import Outcome, Task


def test_places():
    s = Sketch([RED, BLUE, {**RED, "type": "box"}], *[shots()[0]] * 2, 1280.0)
    big = El(3, 43, "Отправить", 300, 200, 400, 60)
    assert s.places(1.5, [WRITE, big]).splitlines() == [
        "1. красный: обведено [15, 45, 135, 105], элементы: 14 «Написать»",
        "1. красный: рамка [15, 45, 135, 105], элементы: 14 «Написать»",
        "2. синий: стрелка указывает на [450, 300], элементы: 3 «Отправить»"]
    assert s.scale == 1.0 and s.jpeg[:2] == b"\xff\xd8"
    part = {**RED, "box": [390, 190, 420, 210]}            # a small part of a big button was circled
    assert Sketch.under(part, [big]) == [big]


@live
async def test_pilot(d, monkeypatch):
    draw(d, RED)
    await d.hear("нажми сюда")                             # without the marks this would be a button called “here”
    (phrase, s, (text, shot)), = d.seen
    assert phrase == "нажми сюда" and shot is s.jpeg and "14 «Написать»" in text
    assert not d.drawing and not d.drawn and d.actor.ran == []
    assert d.last.how == "пилот" and not d.last.steps      # the marks cannot be repeated, so this will not become a habit


@live
async def test_desk_commands_while_empty(d, monkeypatch):
    d.draw(True)
    await d.hear("второй стол")
    assert d.actor.ran and d.drawing and not d.seen         # nothing is circled yet: an ordinary command, the drawing stays
    d._panel_event({"t": "drawn", "marks": [RED], "stroke": False})
    await d.hear("громче")
    assert d.drawing and not d.seen
    await d.hear("закрой вкладку")                         # and now it is about the circled tab
    assert len(d.seen) == 1 and not d.actor.ran


@live
async def test_said_before_drawn(d, monkeypatch):
    d.draw(True)
    d.loop.call_later(0.1, d._panel_event, {"t": "drawn", "marks": [], "stroke": True})
    d.loop.call_later(0.3, d._panel_event, {"t": "drawn", "marks": [RED], "stroke": False})
    await d.hear("что это такое")
    assert d.seen[0][1].marks == [RED]


@live
async def test_never_drawn(d, monkeypatch):
    monkeypatch.setattr(daemon, "WAIT_MARK", 0.1)
    d.verdicts = [Verdict()]
    d.draw(True)
    await d.hear("что это такое")
    assert d.seen[0][1] is None and not d.drawing


@live
async def test_continued_thought(d, monkeypatch):

    async def slow(task, phrase, before=""):
        d.seen.append((phrase, task.sketch))
        await asyncio.sleep(0.3)
        return Outcome()
    monkeypatch.setattr(Task, "run", slow)
    draw(d, RED)
    d.phrase("что это")
    await asyncio.sleep(0.25)
    await d.hear("и сколько оно стоит")                    # they finished the sentence: the marks are the same
    assert [p for p, _ in d.seen] == ["что это", "что это и сколько оно стоит"]
    assert d.seen[0][1] is d.seen[1][1] is not None


@live
async def test_claude(d, monkeypatch):
    draw(d, RED, BLUE)
    await d.hear("Клод, поправь отступ здесь")
    assert d.claude_mode and not d.seen
    got, = d.talk.sent
    assert got.startswith("поправь отступ здесь\n\n(Я обвёл") and "2. синий: стрелка указывает на [450, 300]" in got
    files = [f.path for f in os.scandir(sketch.SENT)]
    assert len(files) == 2 and all(f in got for f in files)
    await d.hear("спасибо")                                # the next phrase comes without a picture
    assert d.talk.sent[1] == "спасибо"
    draw(d, RED)
    await d.hear("а тут убери рамку")
    assert d.talk.sent[2].startswith("а тут убери рамку\n\n(Я обвёл")


@live
async def test_call_keeps_marks(d, monkeypatch):
    draw(d, RED)
    await d.hear("Клод")
    assert d.claude_mode and d.drawing and d.drawn == [RED]


@live
async def test_off(d, monkeypatch):
    for off in ("mark", "esc", "stop", "sleep"):
        d.awake = True
        draw(d, RED)
        d.command(off)
        assert not d.drawing and not d.drawn, off
    assert not d.awake
    d.command("mark")                                      # right Ctrl does nothing to a sleeping assistant
    assert not d.drawing


def test_message_is_small():
    assert len(json.dumps([RED] * 100)) < 60_000           # a line from the pill is not longer than the asyncio limit

