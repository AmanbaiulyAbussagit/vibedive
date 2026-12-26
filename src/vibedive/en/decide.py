"""The questions for the quick model and the commands its answers turn into."""

# key → (a command that parsing will understand; what it means)
LOCAL = {
    "vol_up": ("louder", "make the sound louder, it is hard to hear"), "vol_down": ("quieter", "make the sound quieter, it is too loud"),
    "mute": ("mute", "turn the sound off completely"), "unmute": ("unmute", "bring the sound back"),
    "pause": ("pause", "pause the music or video"), "play": ("resume", "carry on playing the music or video"),
    "next_track": ("next track", "another song, the next one"), "prev_track": ("previous track", "the song before this one"),
    "bright_up": ("brighter", "the screen is too dark, make it brighter"), "bright_down": ("dimmer", "the screen is too bright, it hurts the eyes"),
    "win_close": ("close the window", "close the current window or app"), "win_min": ("minimize the window", "minimize, get the window out of sight"),
    "win_restore": ("restore the window", "bring back a minimized window"), "win_full": ("full screen", "make the window fill the whole screen"),
    "win_unfull": ("exit full screen", "leave full screen"), "win_next": ("next window", "switch to another window"),
    "ws_next": ("next workspace", "the next workspace"), "ws_prev": ("previous workspace", "the previous workspace"),
    "ws_new": ("new workspace", "an empty workspace"), "tab_new": ("new tab", "a new browser tab"),
    "tab_close": ("close the tab", "close the browser tab"), "tab_reopen": ("reopen the tab", "bring back a closed tab"),
    "tab_next": ("next tab", "the next tab"), "tab_prev": ("previous tab", "the previous tab"),
    "reload": ("reload the page", "load the page again"), "back": ("go back", "return to the previous page"),
    "forward": ("go forward", "forward through the page history"), "scroll_down": ("scroll down", "scroll lower, show what comes next"),
    "scroll_up": ("scroll up", "scroll higher"), "top": ("scroll to the top", "the very top of the page"),
    "bottom": ("scroll to the bottom", "the very bottom of the page"), "zoom_in": ("zoom in", "make the text on the page bigger, it is too small"),
    "zoom_out": ("zoom out", "make the text on the page smaller"), "copy": ("copy", "copy the selection"),
    "paste": ("paste", "paste from the clipboard"), "undo": ("undo", "undo the last action, put it back the way it was"),
    "save": ("save", "save the file"), "select_all": ("select all", "select everything"), "enter": ("press enter", "press Enter"),
    "escape": ("press escape", "close a pop-up or a menu, press Esc"), "lock": ("lock the screen", "lock the computer, the person is leaving"),
    "shot": ("take a screenshot", "take a picture of the screen"), "time": ("what time is it", "find out the time"), "date": ("what's the date", "find out the date"),
    "battery": ("battery level", "find out how much battery is left"), "browser": ("open the browser", "open the browser, just go online"),
    "terminal": ("open the terminal", "open the terminal"), "files": ("open files", "open the file manager"),
    "calc": ("open the calculator", "open the calculator"), "mail": ("open mail", "open the mail"),
    "youtube": ("open YouTube", "open YouTube without searching"), "numbers": ("show numbers", "show the numbers of the buttons on the screen"),
    "stop": ("stop", "stop what the assistant is doing now"), "sleep": ("stop listening", "stop listening, the assistant is no longer needed"),
    "claude": ("Claude mode", "call Claude, start a conversation with Claude"),
}
OTHER = {
    "site": "open a website or an app by a name that is not among the other options, and nothing else",
    "screen": "click, find, choose, fill in or write something specific in an app or on a website; several actions in a row; a command with a detail that is not among the other options",
    "play": "put on music, a song, an artist, radio, a film or a clip: something to listen to or watch",
    "question": "a question that needs an answer in words: a fact, advice, a calculation, a translation, what is on the screen",
    "project": "a big job: write a program or code, fix a project, sort out files, write a document, do research",
    "session": "continue by voice a conversation with Claude (Claude Code) that is already open in a terminal on the screen",
    "noise": "a meaningless fragment, talk with another person, sound from a video, a phrase not meant for the assistant",
}
QUESTIONS = {
    "act": {"type": "choice", "instructions": "The phrase was said to a computer voice assistant. What should it do? Choose a simple command only if the phrase asks for exactly that and nothing more.",
            "criteria": {**{k: v[1] for k, v in LOCAL.items()}, **OTHER}},
    "whole": {"type": "noul", "instructions": "Is the thought complete: can the phrase be carried out without waiting for more?"},
}


PICK = "These buttons are on the screen. If the request takes just ONE click, which button should be clicked?"
NONE = "it takes several actions, typing or an answer in words, or there is no suitable button"
