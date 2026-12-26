"""Teaching: storing commands, recognizing phrases, lessons by voice."""
import asyncio

import pytest
from fakes import called

from vibedive.learn import Learned, Skill, alike, opposite


def test_exact_and_free(L, G):
    L.save(Skill("work mode", ["work mode", "turn on work mode"], ["open telegram"]))
    assert called(G, "Work mode.") == ("work mode", {}, True)
    assert called(G, "Okay, please turn on work mode") == ("work mode", {}, True)
    assert called(G, "work modes") == ("work mode", {}, False)
    assert called(G, "turn off work mode") is None and called(G, "don't turn on work mode") is None
    p = G.parse("Turn on work mode and open YouTube")
    assert [c.op for c in p.cmds] == ["skill", "open"] and not p.rest


def test_slots(L, G):
    L.save(Skill("weather", ["weather", "weather in {city}", "what's the weather in {city}"], ["run ./weather.py {city}"]))
    L.save(Skill("night", ["night brightness {number}"], ["brightness {number}"]))
    assert called(G, "Weather in New Jersey") == ("weather", {"city": "New Jersey"}, True)
    assert called(G, "What's the weather in Saint Louis?") == ("weather", {"city": "Saint Louis"}, True)
    assert called(G, "Night brightness twenty-five") == ("night", {"number": "25"}, True)
    assert called(G, "night brightness a bit more") is None
    p = G.parse("weather in Boston and open YouTube")
    assert [c.op for c in p.cmds] == ["skill", "open"] and p.cmds[0].a["slots"] == {"city": "Boston"}


def test_learned_beats_builtin_only_when_exact(L, G):
    L.save(Skill("all tabs", ["close tabs"], ["press ctrl+shift+w"]))
    assert called(G, "Close tabs") == ("all tabs", {}, True)
    assert G.parse("close the tab").cmds[0].op == "tab" and G.parse("close tab").cmds[0].op == "tab"


@pytest.mark.parametrize("a, b", [("lock", "unlock"), ("mute", "unmute"), ("connect", "disconnect"), ("enable", "disable"), ("tuesday", "thursday"), ("upload", "download"), ("start", "stop")])
def test_opposites(a, b):
    assert opposite(a, b) and alike([a, "it"], [b, "it"]) == 0


@pytest.mark.parametrize("text, say, then", [
    ("Remember, when I say work mode, open Telegram", "work mode", "open Telegram"),
    ("When I say good night, turn the volume down and lock the screen", "good night", "turn the volume down and lock the screen"),
    ("If I say movie time, open YouTube", "movie time", "open YouTube"),
    ("Remember, when I say work mode, open the calculator and go to workspace two.", "work mode", "open the calculator and go to workspace two"),
    ("When I say work mode open the calculator and go to workspace two", "work mode", "open the calculator and go to workspace two"),
    ("When I say work mode, then open Telegram", "work mode", "open Telegram"),
    ("When I say work mode, open Telegram, then open YouTube", "work mode", "open Telegram, then open YouTube"),
    ("When I say bye, write goodbye to Dima and then lock the screen", "bye", "write goodbye to Dima and then lock the screen"),
    ("When I say focus, you should mute the sound", "focus", "mute the sound"),
    ("When I say it's movie time, turn it down and open YouTube", "it's movie time", "turn it down and open YouTube"),
    ("Add a command work mode to open the calculator and go to workspace two", "work mode", "open the calculator and go to workspace two"),
    ("Create a new command called evening: open YouTube and turn it down", "evening", "open YouTube and turn it down")])
def test_teaching_phrases(G, text, say, then):
    c, = G.parse(text).cmds
    assert (c.op, c.a["do"]) == ("learn", "teach") and c.a["say"].strip(" ,.").lower() == say and c.a["then"].strip(" ,.") == then


@pytest.mark.parametrize("text", ["when I was a child, we said hello", "I said that already", "remember the milk", "what did you say", "I mean, who knows", "when he says stop, he means it"])
def test_not_a_lesson(G, text):
    assert not [c for c in G.parse(text).cmds if c.op == "learn"]


def test_teach_by_voice(d, G):
    d.teach("Remember, when I say work mode, open Telegram and YouTube.", True)
    assert d.log_ == ["When you say “work mode”: opening Telegram, then opening YouTube. Shall I remember that?", "Got it, I’ll remember."] and called(G, "Work mode")
    d.teach("When I say work mode, open the mail", False)
    assert "Gmail" in d.log_[0] and d.learned.items[0].do == ["open Telegram and YouTube"]
    d.teach("When I say louder, volume 100", True)
    assert "built-in" in d.log_[0] and called(G, "louder")
    r = d.teach("When I say stop, open the mail")
    assert not r.ok and "uses these words" in d.log_[0]


def test_wrong_and_correction(d, G):
    d.hear("Your what's up.")
    d.teach("I said open WhatsApp", True)
    assert d.ran == ["open WhatsApp"] and called(G, "your what's up")
    d.hear("My tube")
    d.teach("That's wrong", "Open YouTube.", True)
    assert d.log_[0] == "What should I have done?" and d.ran == ["Open YouTube"] and called(G, "my tube")
    d.hear("My Google")
    d.teach("not that", "never mind")


def test_name_forget_and_list(d, G):
    d.teach("what have you learned")
    assert d.log_[0].startswith("Nothing yet")
    d.teach("remember this")
    assert "nothing to remember" in d.log_[0]
    d.hear("Open YouTube.", "сразу")
    d.hear("workspace two", "сразу")
    d.teach("Remember the last two commands as morning", True)
    assert d.learned.get("morning").do == ["Open YouTube", "workspace two"]
    d.learned.alias("i can hardly hear it", "louder", auto=True)
    d.teach("what have you learned")
    assert d.log_ == ["I’ve learned 1 command: “morning”. And 1 habit."]
    d.teach("forget the command morning", True)
    assert not d.learned.get("morning")


def test_loop_is_refused(L, G):
    """The step “open …” is parsed as a phrase, so a loop is noticed in advance."""
    s = Skill("telegram", ["open telegram"], ["open telegram and youtube"])
    assert any("runs this same command" in x for x in L.problems(s, G)) is False
    s = Skill("work", ["work mode"], ["work mode"])
    assert any("runs this same command" in x for x in L.problems(s, G))


def test_commands_file_reads_back(tmp_path):
    a = Learned(str(tmp_path / "skills-en"))
    a.save(Skill("note", ["take a note {text}"], ["open “org.gnome.TextEditor”", "type “{text}”"], about="Writes a note"))
    b = Learned(a.dir)
    b.reload() if hasattr(b, "reload") else None
    s, = b.items
    assert s.steps({"text": "buy milk and press enter"}) == [("act", "open “org.gnome.TextEditor”", []), ("act", "type “buy milk and press enter”", [])]
    assert "# " in open(a.path, encoding="utf-8").read()


def test_claude_teaches(d, G):
    t = {x.name: x for x in d.teacher.tools()}
    call = lambda tool, **a: asyncio.run(t[tool].handler(a))["content"][0]["text"]      # noqa: E731
    assert "there is no file" in call("teach", name="Disk", say=["how much space"], do=["run ./disk.sh"], about="Free space")
    got = call("teach", name="Tubes", say=["“Tube time”", ""], do=["open YouTube", "write to Dima that I'll be late"], about="Opens YouTube")
    assert "works" in got and "YouTube: at once" in got and "through Claude" in got and called(G, "tube time")
    assert "built-in" in call("teach", name="Loud", say=["louder"], do=["volume 100"], about="Very loud")
    assert "Recent phrases" in call("recent") and "forgotten" in call("forget", name="tubes").lower()
