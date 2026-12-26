"""Hearing and voice: what is corrected in what was heard and how other alphabets are read."""
import pytest

from vibedive.en.speech import clean, readable


@pytest.mark.parametrize("heard, text", [
    ('Play"Poker Face" by Lady Gaga.', "Play Poker Face by Lady Gaga."), ("Go to workspace to.", "Go to workspace two."), (" open you tube ", "open YouTube"), ('"Stop."', "Stop."),
    ("Don’t stop", "Don’t stop"), ("Press No. 5.", "Press number 5."), ("Search you two for lo-fi music.", "Search YouTube for lo-fi music."), ("I love you two", "I love you two"),
    ("Quad exit.", "Claude exit."), ("Hey Cold, what's on my screen?", "Hey Claude, what's on my screen?"), ("It is a cold day", "It is a cold day"), ("Switch to the third tap.", "Switch to the third tab."),
    ("Tone it down a little.", "Turn it down a little."), ("Hencel.", "Cancel."), ("Cop.", "Stop."), ("The cop is here", "The cop is here"),
    # its own name
    ("Five dive, open the mail.", "VibeDive, open the mail."), ("Hey Vibe Dive, turn it up.", "Hey VibeDive, turn it up."), ("Vidive, open the mail.", "VibeDive, open the mail."),
    ("Open the project via dive and fix the button.", "Open the project VibeDive and fix the button."), ("Quit fied dive.", "Quit VibeDive."), ("Turn off Five Dive.", "Turn off VibeDive."),
    ("Find five dive bars near me.", "Find five dive bars near me."), ("I did five dives today", "I did five dives today"), ("Open five tabs", "Open five tabs")])
def test_what_was_heard(heard, text):
    assert clean(heard) == text


@pytest.mark.parametrize("text, said", [
    ("Opening Дима", "Opening Deema"), ("README.md", "read me.M D"), ("5 ₸", "5  tenge"), ("cats & dogs", "cats  and  dogs"), ("Workspace 2", "Workspace 2")])
def test_what_is_said(text, said):
    assert readable(text) == said
