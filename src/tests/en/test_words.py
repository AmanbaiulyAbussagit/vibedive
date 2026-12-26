"""English phrases without a neural network, sound or a screen: VIBEDIVE_LANG=en .venv/bin/python -m pytest -q tests/en"""

import pytest

from vibedive.grammar import (
    Grammar,
    after_stop,
    choice,
    hanging,
    is_stop,
    play_query,
    yesno,
)
from vibedive.lang import fix_numbers, label_score, norm, number, pack, sim
from fakes import desktop_names

T = pack("talk")

G = Grammar(desktop_names({}))


def cmds(text):
    p = G.parse(text)
    return [(c.op, c.a) for c in p.cmds], p


def one(text):
    got, p = cmds(text)
    assert len(got) == 1 and not p.rest, (text, got, p.rest)
    return got[0]


@pytest.mark.parametrize("text,op,a", [
    # the assistant itself
    ("Stop.", "ctl", "stop"), ("Never mind.", "ctl", "stop"), ("Cancel that", "ctl", "stop"), ("OK, stop", "ctl", "stop"), ("Be quiet.", "ctl", "hush"), ("Stop talking", "ctl", "hush"),
    ("Go to sleep", "ctl", "sleep"), ("Stop listening.", "ctl", "sleep"), ("That's all for now", "ctl", "sleep"), ("Goodbye", "ctl", "sleep"), ("Quit VibeDive", "ctl", "quit"), ("Turn off VibeDive.", "ctl", "quit"), ("VibeDive, go to sleep", "ctl", "sleep"), ("Go to sleep, VibeDive", "ctl", "sleep"),
    ("Fast mode", "ctl", "fast"), ("Exit Claude.", "ctl", "fast"), ("Claude, exit.", "ctl", "fast"), ("Thanks, Claude", "ctl", "fast"), ("Exit evolution mode", "ctl", "fast"), ("Evolution is done", "ctl", "fast"),
    ("Leave this session", "ctl", "leave"), ("Exit the session", "ctl", "leave"), ("Claude mode", "ctl", "claude"), ("Hey Claude", "ctl", "claude"), ("Claude", "ctl", "claude"), ("Talk to Claude", "ctl", "claude"),
    ("I want to talk to Claude", "ctl", "claude"), ("Say that again", "ctl", "resay"), ("What did you say?", "ctl", "resay"), ("I didn't catch that", "ctl", "resay"), ("Do it again", "ctl", "again"), ("Once more", "ctl", "again"),
    ("What can you do?", "ctl", "help"), ("Help", "ctl", "help"), ("Show numbers", "ctl", "numbers"), ("Show me the numbers", "ctl", "numbers"), ("Hide the numbers", "ctl", "unnumbers"),
    ("Evolution mode", "ctl", "evo"), ("I want to teach you something new", "ctl", "evo"), ("Learn something new", "ctl", "evo"),
])
def test_control(text, op, a):
    assert one(text) == (op, {"do": a})


@pytest.mark.parametrize("text,op,a", [
    ("Press number five.", "pick", {"n": 5}), ("Number twelve", "pick", {"n": 12}), ("Click number 3", "pick", {"n": 3}),
    # workspaces and windows
    ("Workspace two.", "ws", {"do": "n", "n": 2}), ("Go to workspace 3", "ws", {"do": "n", "n": 3}), ("Switch to the second workspace", "ws", {"do": "n", "n": 2}), ("Desktop four", "ws", {"do": "n", "n": 4}),
    ("Next workspace", "ws", {"do": "next"}), ("Go to the previous workspace", "ws", {"do": "prev"}), ("New workspace", "ws", {"do": "new"}), ("Create a new workspace", "ws", {"do": "new"}),
    ("Open an empty workspace", "ws", {"do": "new"}),
    ("Move this window to workspace two", "win", {"do": "move", "to": 2}), ("Move it to the next workspace", "win", {"do": "move", "to": "next"}), ("Send this to a new workspace.", "win", {"do": "move", "to": "new"}),
    ("Move this window to a new workspace.", "win", {"do": "move", "to": "new"}),
    ("Close the window.", "win", {"do": "close"}), ("Close this", "win", {"do": "close"}), ("Close it, please", "win", {"do": "close"}), ("Quit the app", "win", {"do": "close"}), ("Closed the window.", "win", {"do": "close"}),
    ("Minimize the window.", "win", {"do": "minimize"}), ("Minimize", "win", {"do": "minimize"}), ("Hide this window", "win", {"do": "minimize"}), ("Restore the window", "win", {"do": "restore"}), ("Bring back the window", "win", {"do": "restore"}),
    ("Full screen.", "win", {"do": "fullscreen"}), ("Make it full screen", "win", {"do": "fullscreen"}), ("Maximize the window", "win", {"do": "fullscreen"}), ("Go full screen", "win", {"do": "fullscreen"}),
    ("Exit full screen", "win", {"do": "unfullscreen"}), ("Floating window", "win", {"do": "float"}), ("Next window", "win", {"do": "next"}), ("Switch windows", "win", {"do": "next"}), ("Previous window", "win", {"do": "prev"}),
    ("The window on the left", "win", {"do": "focus", "dir": "l"}), ("Go to the right window", "win", {"do": "focus", "dir": "r"}), ("New window", "window", {}), ("Open another window", "window", {}),
    # tabs and pages
    ("New tab.", "tab", {"do": "new"}), ("Open a new tab", "tab", {"do": "new"}), ("Close the tab.", "tab", {"do": "close", "n": 1}), ("Close three tabs", "tab", {"do": "close", "n": 3}), ("Close this tab", "tab", {"do": "close", "n": 1}),
    ("Reopen the closed tab", "tab", {"do": "reopen"}), ("Bring back the tab", "tab", {"do": "reopen"}), ("Next tab", "tab", {"do": "next"}), ("Previous tab", "tab", {"do": "prev"}), ("Switch to the third tab.", "tab", {"do": "n", "n": 3}),
    ("Tab two", "tab", {"do": "n", "n": 2}), ("Last tab", "tab", {"do": "n", "n": -1}), ("Reload that page.", "tab", {"do": "reload"}), ("Reload the page.", "tab", {"do": "reload"}), ("Refresh", "tab", {"do": "reload"}), ("Go back.", "tab", {"do": "back"}), ("Back", "tab", {"do": "back"}),
    ("Go forward", "tab", {"do": "forward"}), ("Address bar", "tab", {"do": "addr"}), ("Go to the address bar", "tab", {"do": "addr"}), ("Find the word hello on this page", "find", {"q": "hello"}), ("Search this page for prices", "find", {"q": "prices"}),
    ("Zoom in", "key", {"keys": ["ctrl", "plus"]}), ("Make the text bigger", "key", {"keys": ["ctrl", "plus"]}), ("Zoom out", "key", {"keys": ["ctrl", "minus"]}), ("Reset zoom", "key", {"keys": ["ctrl", "0"]}),
    # scrolling
    ("Scroll down.", "scroll", {"dy": 6}), ("Scroll up", "scroll", {"dy": -6}), ("Scroll down a little", "scroll", {"dy": 2}), ("Scroll down a lot", "scroll", {"dy": 16}), ("Go down", "scroll", {"dy": 6}), ("A bit lower", "scroll", {"dy": 2}),
    ("Page down", "scroll", {"dy": 6}), ("Scroll right", "scroll", {"dx": 6}), ("Scroll to the bottom", "scroll", {"to": "bottom"}), ("Go to the top of the page", "scroll", {"to": "top"}), ("Scroll all the way down", "scroll", {"to": "bottom"}),
    # volume, music, brightness
    ("Volume up.", "vol", {"d": 10}), ("Turn it up", "vol", {"d": 10}), ("Turn it down a little.", "vol", {"d": -5}), ("Louder", "vol", {"d": 10}), ("Make it quieter", "vol", {"d": -10}), ("Turn up the volume", "vol", {"d": 10}),
    ("Turn the volume down by 20 percent", "vol", {"d": -20}), ("Turn the volume down to 20", "vol", {"set": 20}), ("Set the volume to forty percent.", "vol", {"set": 40}), ("Volume fifty", "vol", {"set": 50}), ("Max volume", "vol", {"set": 100}), ("Turn the volume all the way up", "vol", {"set": 100}),
    ("Much louder", "vol", {"d": 20}), ("Mute.", "vol", {"mute": True}), ("Turn off the sound", "vol", {"mute": True}), ("Unmute", "vol", {"mute": False}), ("Turn the sound back on", "vol", {"mute": False}),
    # how real people ask (from the SLURP recordings)
    ("Turn up the volume on my speakers", "vol", {"d": 10}), ("Raise the volume of the current music", "vol", {"d": 10}), ("Can you turn up your volume?", "vol", {"d": 10}), ("I can barely hear you", "vol", {"d": 10}), ("Speak louder", "vol", {"d": 10}),
    ("Lower the speaker volume", "vol", {"d": -10}), ("Please lower music volume", "vol", {"d": -10}), ("Cut down the volume", "vol", {"d": -10}), ("The music is too loud", "vol", {"d": -10}), ("Speak softer please", "vol", {"d": -10}),
    ("Please mute my speaker", "vol", {"mute": True}), ("Turn off the speakers", "vol", {"mute": True}), ("Silence speakers", "vol", {"mute": True}), ("Put it on mute", "vol", {"mute": True}),
    ("Pause.", "media", {"do": "pause"}), ("Stop the music", "media", {"do": "pause"}), ("Pause the video", "media", {"do": "pause"}), ("Play", "media", {"do": "play"}), ("Resume", "media", {"do": "play"}), ("Play the video", "media", {"do": "play"}),
    ("Play music", "media", {"do": "play"}), ("Next track.", "media", {"do": "next"}), ("Next song", "media", {"do": "next"}), ("Skip this song", "media", {"do": "next"}), ("Skip", "media", {"do": "next"}), ("Previous song", "media", {"do": "prev"}),
    ("Skip ahead thirty seconds", "media", {"do": "seek", "s": 30}), ("Rewind", "media", {"do": "seek", "s": -10}), ("Go back 10 seconds", "media", {"do": "seek", "s": -10}), ("Fast forward a minute", "media", {"do": "seek", "s": 60}),
    ("Brighter", "bright", {"d": 10}), ("Make the screen brighter", "bright", {"d": 10}), ("Dim the screen", "bright", {"d": -10}), ("Turn down the brightness", "bright", {"d": -10}), ("Set brightness to 40", "bright", {"set": 40}),
    # system
    ("Lock the screen.", "sys", {"do": "lock"}), ("Lock my computer", "sys", {"do": "lock"}), ("Take a screenshot.", "sys", {"do": "shot"}), ("Screenshot", "sys", {"do": "shot"}), ("Take a screenshot of an area", "sys", {"do": "shot-area"}),
    ("What time is it?", "sys", {"do": "time"}), ("What's the time", "sys", {"do": "time"}), ("What day is it today?", "sys", {"do": "date"}), ("What's the date", "sys", {"do": "date"}), ("What's today's date?", "sys", {"do": "date"}),
    ("How much battery is left?", "sys", {"do": "battery"}), ("Battery level", "sys", {"do": "battery"}), ("What's my battery", "sys", {"do": "battery"}), ("Switch to English keyboard", "sys", {"do": "layout", "to": "en"}),
    ("Change the keyboard language to Russian", "sys", {"do": "layout", "to": "ru"}), ("Switch the keyboard layout", "sys", {"do": "layout", "to": "next"}), ("Turn on Bluetooth", "sys", {"do": "bt", "on": True}), ("Turn the Wi-Fi off", "sys", {"do": "wifi", "on": False}),
    # timers
    ("Set a timer for five minutes.", "timer", {"s": 300, "text": ""}), ("Five minute timer", "timer", {"s": 300, "text": ""}), ("Set a ten-minute timer", "timer", {"s": 600, "text": ""}), ("Timer for an hour and a half", "timer", {"s": 5400, "text": ""}),
    ("Set a timer for 1 hour and 20 minutes", "timer", {"s": 4800, "text": ""}), ("Start a timer for half an hour", "timer", {"s": 1800, "text": ""}), ("Timer 30 seconds", "timer", {"s": 30, "text": ""}),
    ("Remind me in ten minutes to check the oven", "timer", {"s": 600, "text": "check the oven"}), ("Remind me to call Dima in an hour", "timer", {"s": 3600, "text": "call Dima"}), ("Remind me in a couple of minutes", "timer", {"s": 120, "text": ""}),
    ("How much time is left?", "timer", {"do": "left"}), ("How long is left on the timer", "timer", {"do": "left"}), ("Cancel the timer", "timer", {"do": "cancel", "all": False}), ("Cancel all timers", "timer", {"do": "cancel", "all": True}),
    # keys and editing
    ("Select all", "key", {"keys": ["ctrl", "a"]}), ("Copy", "copy", {"all": False}), ("Copy that", "copy", {"all": False}), ("Copy everything", "copy", {"all": True}), ("Paste", "paste", {}), ("Paste it here", "paste", {}), ("Cut", "key", {"keys": ["ctrl", "x"]}),
    ("Undo", "key", {"keys": ["ctrl", "z"]}), ("Undo that", "key", {"keys": ["ctrl", "z"]}), ("Redo", "key", {"keys": ["ctrl", "shift", "z"]}), ("Save the file", "key", {"keys": ["ctrl", "s"]}), ("Save this", "key", {"keys": ["ctrl", "s"]}),
    ("Delete the last word.", "key", {"keys": ["ctrl", "BackSpace"], "times": 1}), ("Delete three words", "key", {"keys": ["ctrl", "BackSpace"], "times": 3}), ("Delete the last two letters", "key", {"keys": ["BackSpace"], "times": 2}),
    ("Clear the text", "clear", {}), ("Delete everything", "clear", {}), ("New line", "key", {"keys": ["shift", "Return"]}), ("Send it.", "send", {}), ("Send the message", "send", {}), ("Send", "send", {}),
    ("Press enter", "key", {"keys": ["Return"], "times": 1}), ("Hit escape", "key", {"keys": ["Escape"], "times": 1}), ("Press control c", "key", {"keys": ["ctrl", "c"], "times": 1}), ("Control shift T", "key", {"keys": ["ctrl", "shift", "t"], "times": 1}),
    ("Press the down arrow three times", "key", {"keys": ["Down"], "times": 3}), ("Alt tab", "key", {"keys": ["alt", "Tab"], "times": 1}), ("Press F5", "key", {"keys": ["F5"], "times": 1}), ("Press Ctrl+S", "key", {"keys": ["ctrl", "s"], "times": 1}),
    ("Press the space bar", "key", {"keys": ["space"], "times": 1}), ("Backspace", "key", {"keys": ["BackSpace"], "times": 1}),
    # typing and searching
    ("Type: I'll be there in an hour.", "type", {"text": "I'll be there in an hour"}), ("Type hello, how are you?", "type", {"text": "hello, how are you?"}), ("Write I'm running late", "type", {"text": "I'm running late"}),
    ("Type see you now", "type", {"text": "see you now"}), ("Type the cat is here", "type", {"text": "the cat is here"}),
    ("Search for cheap flights to Istanbul", "search", {"q": "cheap flights to Istanbul", "where": "google"}), ("Google the weather in Astana", "search", {"q": "the weather in Astana", "where": "google"}),
    ("Search YouTube for lo-fi music.", "search", {"q": "lo-fi music", "where": "youtube"}), ("Search for cats on YouTube", "search", {"q": "cats", "where": "youtube"}), ("Look up borscht recipe", "search", {"q": "borscht recipe", "where": "google"}),
    ("Look for headphones on Amazon", "search", {"q": "headphones", "where": "amazon"}), ("Search how to save and close a file in vim", "search", {"q": "how to save and close a file in vim", "where": "google"}),
    ("Find me a hotel in Almaty", "search", {"q": "a hotel in Almaty", "where": "google"}), ("Search Wikipedia for black holes", "search", {"q": "black holes", "where": "wiki"}),
])
def test_commands(text, op, a):
    assert one(text) == (op, a)


@pytest.mark.parametrize("text,q", [
    ("Play some relaxing music.", "relaxing music"), ("Play something calm", "calm music"), ("Play Bohemian Rhapsody", "Bohemian Rhapsody"), ("Put on some jazz", "jazz"), ("I want to listen to something calm for work", "calm music for work"),
    ("Watch something funny", "funny video"), ("Play lo-fi on YouTube", "lo-fi"), ("Play a podcast about history", "podcast about history"),
    ("Play the song Yesterday", "song Yesterday"), ("I want to hear Limelight by Rush", "Limelight by Rush"), ("I would like to hear some rap music", "rap music"), ("Put on some Led Zeppelin", "Led Zeppelin"),
])
def test_play(text, q):
    c, = G.parse(text).cmds
    assert (c.op, c.a["q"], c.soft) == ("play", q, True)


def test_sites_that_sound_like_requests():
    assert one("Google maps")[1]["title"] == "Google Maps" and one("Google translate")[1]["title"] == "Google Translate" and one("Google cheap flights")[0] == "search"


def test_play_query():
    assert play_query("I'd like to hear something cheerful") == "cheerful music" and play_query("play some jazz") == "jazz" and play_query("play something") == "music"


@pytest.mark.parametrize("text,title", [
    ("Open the browser.", None), ("Open YouTube", "YouTube"), ("Go to YouTube", "YouTube"), ("Open my email", "Gmail"), ("Open up the calculator", None), ("Launch the terminal", None), ("Show me the weather", "Weather"),
    ("Can you open YouTube for me", "YouTube"), ("Could you please open YouTube", "YouTube"), ("I want you to open YouTube right now", "YouTube"), ("Take me to GitHub", "GitHub"), ("Opened the browser", None), ("Open the YouTube website", "YouTube"),
])
def test_open(text, title):
    op, a = one(text)
    assert op == "open" and (title is None or a["title"] == title), a


def test_open_details():
    assert one("Open example.com")[1]["id"] == "https://example.com" and one("Go to news dot ycombinator dot com")[1]["id"] == "https://news.ycombinator.com"
    assert one("Open YouTube on a new workspace")[1]["ws"] == "new" and one("Open YouTube on workspace three")[1]["ws"] == 3
    assert one("Open the site Temp Mail")[1]["title"] == "Temp Mail"
    got, p = cmds("Open YouTube, GitHub and Reddit")
    assert [a["title"] for _, a in got] == ["YouTube", "GitHub", "Reddit"] and not p.rest


@pytest.mark.parametrize("text,label", [
    ("Press compose.", "compose"), ("Click the send button", "send"), ("Click on Settings", "Settings"), ("Press the Sign in button", "Sign in"), ("Tap save changes", "save changes"), ("Choose dark theme", "dark theme"),
    ("Click the button called Next step", "Next step"), ("Select the Privacy tab", "Privacy tab"), ("Hit play now", "play"),
])
def test_click(text, label):
    c, = G.parse(text).cmds
    assert (c.op, c.a["label"], c.soft) == ("click", label, True), c


def test_click_kinds():
    assert one("Double click the folder")[1] == {"label": "folder", "btn": "double"} and one("Right click on the file")[1] == {"label": "file", "btn": "right"} and one("Click here")[1] == {"label": "", "btn": "left"}


@pytest.mark.parametrize("text,ops,rest", [
    ("Open Telegram and YouTube.", ["open", "open"], ""), ("Open the calculator and make it quieter.", ["open", "vol"], ""), ("Close the tab and open YouTube", ["tab", "open"], ""), ("Open YouTube and search for cats", ["open", "search"], ""),
    ("Go to workspace two, open the browser", ["ws", "open"], ""), ("Type hello and press enter", ["type", "key"], ""), ("Search for cats and open the first one", ["search"], "open the first one"), ("Open YouTube then pause the music", ["open", "media"], ""),
    ("Volume up and next track", ["vol", "media"], ""), ("Take a screenshot and lock the screen", ["sys", "sys"], ""), ("Type I'll be there and we can go", ["type"], ""), ("Open Gmail and find the letter from the bank", ["open"], "find the letter from the bank"),
])
def test_several(text, ops, rest):
    got, p = cmds(text)
    assert [o for o, _ in got] == ops and p.rest == rest, (got, p.rest)


def test_search_inside_opened_site():
    got, _ = cmds("Open YouTube and search for cats")
    assert got[1][1] == {"q": "cats", "where": "youtube", "here": True}


@pytest.mark.parametrize("text", ["Type in the search Alikhan", "Type Alikhan in the search", "Type in the search box Alikhan", "Find Alikhan here", "Look for Alikhan in my chats", "Find Alikhan in this chat",
                                  "Find Alikhan in the list", "Find Alikhan in Telegram"])
def test_look_on_the_screen_not_in_google(text):
    p = Grammar(desktop_names({"telegram": "org.telegram.desktop"})).parse(text)
    assert not p.cmds and p.rest


@pytest.mark.parametrize("text,op", [("Type in the morning I go for a run", "type"), ("Type Alikhan", "type"), ("Find a movie about a chat room", "search"), ("Find a hotel in Astana", "search"),
                                     ("Find how to delete messages in a chat", "search"), ("Google the weather here", "search")])
def test_ordinary_typing_and_search(text, op):
    got, p = cmds(text)
    assert [o for o, _ in got] == [op] and not p.rest


@pytest.mark.parametrize("text", ["Write to Dima that I'm late", "Write Dima I'm late", "Write a letter to my landlord", "How many emails from banks do I have here", "Create a new email", "Open the first video", "Click the second link",
                                  "What does this say?", "I was at the cinema yesterday", "Type hello in the search box", "Turn on the lights and dance", "Tell mom I'll be late.", "Find the settings", "Find my phone", "Let me hear your opinion", "I want to hear about volcanoes",
                                  "The driver stopped the car near the station.", "What kind of type system does this language use?", "Translate this sentence into Russian."])
def test_to_models(text):
    got, p = cmds(text)
    assert not got or p.rest or p.cmds[0].soft, (got, p.rest)
    assert "type" not in [o for o, _ in got]


def test_rest_keeps_words():
    assert G.parse("Can you tell me how many emails I have").rest == "Can you tell me how many emails I have"


def test_claude():
    for t, want in (("Claude, fix the tests.", "fix the tests."), ("Hey Claude, what's on my screen?", "what's on my screen?"), ("Ask Claude to fix the tests", "fix the tests"), ("Cloud, write a letter", "write a letter"),
                    ("Tell Claude that the build is broken", "that the build is broken")):
        assert one(t) == ("claude", {"text": want}), t


def test_power_asks():
    for t, do in (("Shut down the computer", "poweroff"), ("Restart the laptop", "reboot"), ("Put the computer to sleep", "suspend"), ("Turn off the computer", "poweroff")):
        c, = G.parse(t).cmds
        assert c.a["do"] == do and c.risk.endswith("?")


@pytest.mark.parametrize("question,which", [
    ("There are three Alikhans. Which one do you need?", True), ("Whose chat shall I open?", True), ("Open Alikhan S. or Alikhan B.?", True), ("For what time?", True),
    ("Delete the file?", False), ("This file exists. Replace it?", False), ("Delete everything that is selected?", False), ("Replace it or not?", False)])
def test_questions_without_yes_and_no(question, which):
    assert bool(T.WHICH.search(question)) == which


def test_answers():
    for t in ("Yes.", "Yeah, sure", "Yep", "Go ahead", "Do it", "OK", "Send it", "Of course", "Yes, please"):
        assert yesno(t) is True, t
    for t in ("No.", "Nope", "No, don't", "Cancel", "Don't do it", "Stop", "Hold on", "Never mind"):
        assert yesno(t) is False, t
    for t in ("Go back to the browser", "Tell me about the weather", "Open YouTube", "What is it"):
        assert yesno(t) is None, t
    o = ["Black", "White", "Gray"]
    assert [choice(s, o) for s in ("the second one", "option three", "let's go with black", "the last one", "number one", "one", "white please", "this one")] == [1, 2, 0, 2, 0, 0, 1, None]
    assert hanging("open the file and") and hanging("open the") and not hanging("open the file")


def test_stop():
    for t in ("Stop", "Stop!", "Stop it", "OK, stop", "Claude, stop", "Stop, stop, stop", "Enough", "Cancel", "Never mind", "Shut up", "Wait"):
        assert is_stop(t), t
    for t in ("Stuff.", "Stock.", "Top", "Start.", "Step"):
        assert is_stop(t, busy=True) and not is_stop(t), t
    for t in ("Yes", "No", "Next", "Louder", "What?", "Good", "Thanks", "Three", "Stop the music", "Top ten movies", "Go on"):
        assert not is_stop(t, busy=True), t
    assert after_stop("Stop, open the mail instead") == "open the mail instead"


def test_words():
    assert norm("What's the Wi-Fi?") == "whats the wi fi" and norm("Okay") == "ok" and number("twenty first") == 21 and number("a hundred and five") == 105 and number("hello") is None
    assert fix_numbers("Workspace too.") == "Workspace two." and fix_numbers("workspace for and open") == "workspace four and open" and fix_numbers("tab to the right") == "tab to the right"
    assert fix_numbers("open you tube") == "open YouTube" and fix_numbers("forty per cent") == "forty percent" and fix_numbers("I meant open what's up") == "I meant open WhatsApp"
    assert sim("telegram", "телеграм") > 0.9 and label_score("save", "Save as…") > 0.62 and label_score("five", "5") == 1 and sim("open", "close") < 0.6


@pytest.mark.parametrize("text,do,a", [
    ("When I say work mode, open Telegram and YouTube.", "teach", {"say": "work mode", "then": "open Telegram and YouTube."}), ("If I say good night then lock the screen", "teach", {"say": "good night", "then": "lock the screen"}),
    ("Remember, whenever I say focus, close the terminal", "teach", {"say": "focus", "then": "close the terminal"}), ("Add a command morning: open Gmail", "teach", {"say": "morning", "then": "open Gmail"}),
    ("Remember this as morning", "name", {"say": "morning", "n": 1}), ("Save the last three commands as setup", "name", {"say": "setup", "n": 3}), ("Call this evening routine", "name", {"say": "evening routine", "n": 1}),
    ("I meant open WhatsApp.", "fix", {"then": "open WhatsApp"}), ("No, I said open YouTube", "fix", {"then": "open YouTube"}), ("Not that.", "wrong", {}), ("That's wrong", "wrong", {}), ("That's not what I meant", "wrong", {}),
    ("You misunderstood me", "wrong", {}), ("Forget the command work mode.", "forget", {"what": "work mode"}), ("Forget that", "forget", {"what": ""}), ("What commands have you learned?", "list", {}), ("Show my commands", "list", {}),
])
def test_lessons(text, do, a):
    op, got = one(text)
    assert op == "learn" and got == {"do": do, **a}


@pytest.mark.parametrize("text", ["Learn to order pizza", "Learn how to translate selected text", "I want you to be able to change my wallpaper", "Add a new command that changes the wallpaper"])
def test_evolution(text):
    assert one(text)[0] == "evo"


@pytest.mark.parametrize("text", ["Save this as a PDF", "I meant the other one", "I said hello to him", "Remember the milk"])
def test_not_lessons(text):
    assert all(c.op not in ("learn", "evo") for c in G.parse(text).cmds)


def test_unfinished_lesson():
    assert G.unfinished("Remember, when I say work mode") and not G.unfinished("Open the browser")


def test_ambiguous_consent():
    for phrase in ('Yes, but actually no', 'Yes please wait', 'I said yes yesterday', 'I am not sure', 'Yes but not now', 'Are you sure', 'yes and send it tomorrow'):
        assert yesno(phrase) is not True, phrase
