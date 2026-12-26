"""“Listen without acting” (right Alt): phrases add up until the key is pressed again."""

from fakes import RED, end, finish, say
from fakes import drawing as live


@live
async def test_waits_and_joins(d, monkeypatch):
    got = []
    monkeypatch.setattr(d, "phrase", lambda text, done=None: got.append(text))
    d.command("listen")
    say(d, "Открой почту.", "Стоп.", "Второй стол")          # neither commands nor “stop” work
    assert not d.actor.ran and not got and not d.early and d.gathered == ["Открой почту.", "Второй стол"]
    assert d._mode() == "Записываю"
    end(d)
    await finish(d)
    assert got == ["Открой почту. Второй стол"] and d.gathered is None and d._mode() == ""


@live
async def test_runs_after(d, monkeypatch):
    d.command("listen")
    say(d, "Второй стол")
    end(d)
    await finish(d)
    assert len(d.actor.ran) == 1


@live
async def test_with_marks(d, monkeypatch):
    d.command("listen")
    d.draw(True)
    d._panel_event({"t": "drawn", "marks": [RED], "stroke": False})
    say(d, "Нажми сюда", "и напиши привет")
    assert d.drawing and not d.seen
    end(d)
    await finish(d)
    assert d.seen[0][0] == "Нажми сюда и напиши привет" and d.seen[0][1].marks == [RED]


@live
async def test_claude(d, monkeypatch):
    d.claude_on(quiet=True)
    d.command("listen")
    say(d, "Поправь кнопку", "и проверь тесты")
    assert d._mode() == "Записываю · Клод" and not d.talk.sent
    end(d)
    await finish(d)
    assert d.talk.sent == ["Поправь кнопку и проверь тесты"]


@live
async def test_does_not_interrupt(d, monkeypatch):
    """2026-12-24: the mode is for collecting your thoughts and not interrupting while the assistant speaks."""
    stops = []
    d.voice.speaking, d.voice.stop = True, lambda: stops.append(1)
    d.command("listen")
    say(d, "Подожди, я думаю")
    assert not stops and not d.hushed and d.gathered == ["Подожди, я думаю"]
    d._voice_state(False)                                     # it finished speaking: the pill shows again what has been collected
    assert d.panel.log[-1][0] != "card" and d.gathered


@live
async def test_empty_and_cancel(d, monkeypatch):
    d.command("listen")
    end(d)
    await finish(d)
    assert d.gathered is None and not d.actor.ran
    d.command("listen")
    say(d, "Второй стол")
    assert d.stop_all() and d.gathered is None and d.awake    # Esc twice: forget, but do not fall asleep
    await finish(d)
    assert not d.actor.ran


@live
async def test_sleep_keeps_words(d, monkeypatch):
    from vibedive import daemon
    notes = []
    monkeypatch.setattr(daemon.subprocess, "Popen", lambda a, **kw: notes.append(a))
    d.command("listen")
    say(d, "Второй стол")
    d.sleep()
    assert notes[0][-1] == "Второй стол" and d.gathered is None and not d.actor.ran
    d.command("listen")                                       # right Alt does nothing to a sleeping assistant
    assert d.gathered is None


@live
async def test_done_on_the_fly(d, monkeypatch):
    """The human started speaking before the press and the command is already done: do not do it twice."""
    got = []
    monkeypatch.setattr(d, "phrase", lambda text, done=None: got.append((text, done)))
    d.command("listen")
    say(d, "Второй стол", done=["ключ"])
    say(d, "и открой почту")
    end(d)
    await finish(d)
    assert got == [("Второй стол и открой почту", ["ключ"])]
