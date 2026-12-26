"""The path of a phrase through the main module with a fake screen, voice and models."""
import asyncio
import os
import types

import fakes
from fakes import utterance

from vibedive import daemon, sessions
from vibedive.act import Done
from vibedive.decide import Verdict
from vibedive.learn import Skill
from vibedive.task import Outcome

LAUNCHED = []
SCREEN = Verdict("screen", 0.8)


def live(fn):
    def test(tmp_path, monkeypatch):
        monkeypatch.setattr(sessions, "STORE", str(tmp_path / "claude"))                     # real sessions cannot be seen, no terminal is opened
        monkeypatch.setattr(daemon, "launch", lambda argv, **kw: LAUNCHED.append(argv))
        LAUNCHED.clear()
        fakes.live(fn)(tmp_path, monkeypatch)
    test.__name__, test.__doc__ = fn.__name__, fn.__doc__
    return test


@live
async def test_lesson_then_use(d):
    await d.hear("Open Telegram and YouTube")
    assert d.actor.ran == ["Opening Telegram", "Opening YouTube"]
    await d.hear("Remember, when I say work mode, open Telegram and YouTube", "yes")
    assert d.asked == ["When you say “work mode”: opening Telegram, then opening YouTube. Shall I remember that?"] and d.said[-1] == "Got it, I’ll remember."
    await d.hear("Work mode.")
    assert d.actor.ran == ["Opening Telegram", "Opening YouTube"] and d.last.how == "выучено"
    await d.hear("Remember this as my morning", "yeah, sure")
    assert d.learned.get("my morning").do == ["Work mode"]
    await d.hear("What have you learned?")
    assert d.said == ["I’ve learned 2 commands: “work mode”, “my morning”."]
    await d.hear("Forget the command my morning", "yes")
    assert not d.learned.get("my morning") and d.learned.get("work mode")
    await d.hear("Forget the command spaceship")
    assert "don’t know" in d.said[0]


@live
async def test_correction_is_done_and_remembered(d):
    d.verdicts, d.plans = [SCREEN], [Outcome(steps=["click 1"])]
    await d.hear("Your what's up")
    await d.hear("I meant open WhatsApp", "yes")
    assert d.actor.ran == ["Opening WhatsApp"] and d.asked == ["Shall I remember that “your what's up” means “open WhatsApp”?"]
    await d.hear("Your what's up")
    assert d.actor.ran == ["Opening WhatsApp"] and d.last.how == "выучено"
    await d.hear("Not that", "open YouTube", "yes")
    assert d.actor.ran == ["Opening YouTube"] and d.learned.items[0].do == ["open YouTube"]


@live
async def test_habit_after_second_time(d):
    for n in (1, 2):
        d.verdicts = [Verdict("screen", 0.8, 0.8, 14, 0.98)]
        await d.hear("Create a new email")
        assert d.last.how == "быстрая модель" and len(d.learned.items) == n - 1
    assert d.learned.items[0].do == ["click “Compose”"]
    await d.hear("Create a new email")
    assert d.last.how == "выучено" and ("click", "left", 1) in d.hands.log


@live
async def test_pilot_offers_to_remember(d):
    for a in ((), ("yes",)):
        d.verdicts, d.plans = [SCREEN], [Outcome(steps=["click 5"], replay=["click “Inbox”", "press enter", "look"], where="brave-origin")]
        await d.hear("Show me the incoming letters", *a)
    assert d.learned.items[0].do == ["click “Inbox”", "press enter"]


@live
async def test_correction_knows_the_last_request(d):
    d.verdicts, d.plans = [SCREEN], [Outcome(steps=["open the email from Mom"])]
    await d.hear("Open the email from Mom")
    d.plans = [Outcome(steps=["open the email from Dima"])]
    await d.hear("No, from Dima")
    assert "The previous phrase: “Open the email from Mom”" in d.tasks[-1][1]


@live
async def test_steps_speak_and_stop(d):
    os.makedirs(d.learned.dir)
    with open(d.learned.dir + "/hi.sh", "w") as f:
        f.write('#!/bin/sh\necho "It is warm in $1"\n')
    d.learned.save(Skill("morning", ["morning in {city}"], ["open youtube", "run sh ./hi.sh {city}", "press f"]))
    await d.hear("Morning in New Alma, please")
    assert d.actor.ran == ["Opening YouTube"] and d.said == ["It is warm in New Alma"] and ("key", ["f"]) in d.hands.log
    d.learned.save(Skill("broken", ["good morning everyone"], ["run echo no network >&2; exit 1", "open youtube"]))
    await d.hear("Good morning, everyone")
    assert not d.actor.ran and not d.last.ok and d.last.note == "no network"
    d.learned.save(Skill("tidy", ["tidy up"], ["close telegram", "open youtube"]))
    d.actor.bad["close"] = Done(note="Telegram isn’t open")
    await d.hear("Tidy up")
    assert d.actor.ran == ["Closing Telegram", "Opening YouTube"] and d.last.ok


@live
async def test_question_before_risky_command(d):
    d.learned.save(Skill("cleanup", ["empty my downloads"], ["open youtube"], ask="Delete everything in Downloads?"))
    await d.hear("Empty my downloads", "no")
    assert d.asked == ["Delete everything in Downloads?"] and not d.actor.ran and d.last.note == "you said no"
    await d.hear("Empty my downloads", "yes")
    assert d.actor.ran == ["Opening YouTube"]


@live
async def test_chat_is_not_a_website(d):
    d.verdicts, d.plans = [Verdict("site", 0.71)], [Outcome(steps=["click 14"])]
    await d.hear("Open Alikhan chat")
    assert [t[0] for t in d.tasks] == ["Open Alikhan chat"] and not d.actor.ran


@live
async def test_talk_nearby_is_ignored(d):
    d.verdicts = [Verdict("noise", 0.95)]
    await d.hear("And then he said come back tomorrow")
    assert not d.tasks and not d.actor.ran and d.last.how == "шум"
    n = len(d.diary.items)
    await d.hear("Yes")                                      # nothing was asked
    assert len(d.diary.items) == n


@live
async def test_evolution_mode(d):
    await d.hear("Evolution mode")
    assert d.claude_mode and d.dialog is d.evo and d._mode() == "Evolution" and "What should I learn" in d.said[0]
    await d.hear("Learn to tell me the weather")
    assert d.evo.sent == ["Learn to tell me the weather"]
    await d.hear("Quick mode")
    assert not d.claude_mode and d.dialog is d.talk
    await d.hear("Learn to tell me the dollar rate")
    assert d.dialog is d.evo and d.evo.sent[-1] == "Learn to tell me the dollar rate"


@live
async def test_talking_to_claude(d):
    await d.hear("Claude, fix the site")
    assert d.talk.sent == ["fix the site"] and d._mode() == "Claude"
    d.talk.session = "abc"
    await d.hear("Start a new session")                      # not a request to Claude but a new conversation
    assert len(d.talk.sent) == 1 and d.said == ["A fresh start."] and not d.talk.session
    d.talk.session = "abc"
    await d.hear("Continue in the terminal")
    assert len(d.talk.sent) == 1 and LAUNCHED == [["kitty", "--directory", d.talk.cwd, "claude", "--resume", "abc"]] and not d.claude_mode
    await d.hear("Claude, what time is it in Tokyo?")
    assert d.talk.sent[-1] == "what time is it in Tokyo?" and d.claude_mode
    await d.hear("Turn off Claude")
    assert not d.claude_mode
    await d.hear("Help")
    assert "speak in plain words" in d.said[0]


@live
async def test_stop_and_do_something_else(d):
    await d.hear("Stop, open YouTube")
    assert d.actor.ran == ["Opening YouTube"] and d.last.ok
    d.claude_on(quiet=True)
    d.talk.busy = True
    await d.hear("Stop. New tab")
    assert d.actor.ran == ["New tab"] and not d.talk.sent and not d.talk.busy
    await d.hear("Stop, better make two files")
    assert d.talk.sent == ["better make two files"] and not d.actor.ran


@live
async def test_claude_tries_a_phrase_silently(d):
    d.learned.save(Skill("hello", ["say hello there"], ["run echo Hello", "open youtube"]))
    got = await d.rehearse("say hello there")
    assert "It would have said aloud: Hello" in got and not d.said and d.actor.ran == ["Opening YouTube"]
    assert "can’t be tried" in await d.rehearse("quick mode")


@live
async def test_how_long_to_wait_for_more(d):
    L = d.cfg["listen"]
    d.decider.on = False
    wait = lambda t: d.on_settled(utterance(), t)      # noqa: E731
    assert wait("Open Telegram") == wait("Louder") == L["pause_command"]
    assert wait("Not that") == wait("What have you learned") == L["pause_phrase"]
    assert wait("Remember, when I say work mode") == wait("Open Telegram and") == 1300
    assert wait("Remember, when I say work mode, open Telegram") == L["pause_claude"]
    d._drop_spec()


@live
async def test_stop_over_the_voice(d):
    dropped = []
    d.ears = types.SimpleNamespace(u=None, held=False, drop=lambda: dropped.append(1))
    d.voice.speaking, d.voice.stop = True, lambda: setattr(d.voice, "speaking", False) or True
    d.actor.prefetch = lambda: asyncio.sleep(0)
    u = utterance()
    d.on_start(u)
    d.on_partial(u, "Sto")
    assert not d.voice.speaking and not dropped
    d.on_partial(u, "Stop")
    assert dropped
