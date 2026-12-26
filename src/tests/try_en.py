"""End-to-end test of the English version: an English synthetic voice → the assistant → an invisible desktop.

    eval "$(tests/nest.sh env)"; VIBEDIVE_LANG=en .venv/bin/python tests/try_en.py quick|fast|pilot|claude|misc|learn|evo
How the measurements work is described in e2e.py: the fake microphone and the browser are the same here, only the phrases and the page are English.
"""
import os
import re
import subprocess
import sys
import time

os.environ["VIBEDIVE_LANG"] = "en"
from e2e import HERE, STATE, Run, fresh_browser, learned, open_mail, ready, state  # noqa: E402
from voice_file import synth  # noqa: E402


def quick(r: Run) -> None:
    r.say("Click compose.", "compose")
    r.say("New tab.", "new tab")
    r.say("Close the tab.", "mail")
    r.say("Open the calculator.", "calculator")
    r.say("Go to workspace two.", r"\| 2$")
    r.say("Go back to workspace one.", r"\| 1$")
    r.say("Close the calculator.", "mail")
    r.say("Open the calculator and make it full screen.", r"calculator.*\| 2 \|")
    r.say("Close the window.", "mail")
    r.say("Open the email from Mom.", "open Mom")
    r.say("Click on settings.", "settings")


def fast(r: Run) -> None:
    r.say("Create a new email.", "compose")
    r.say("I want to change the preferences.", "settings")
    r.say("Throw away this draft.", "log:question:", 5, 0.6)
    r.shot("en-ask")
    r.say("No.", "log:Not done|Cancelled", 5)
    r.say("Put on something calm for work.", "YouTube", 10, 1.0)
    r.say("Play some jazz.", "log:end of speech", 6, 2.5)
    r.say("So did you go to the movies yesterday?", "log:decision: noise", 8, 1.0)
    open_mail()
    r.say("Create a new email.", "compose", 6)
    r.say("Throw away this draft.", "log:question:", 6, 0.3)


def pilot(r: Run) -> None:
    r.say("Find the emails from Mom.", "search=|open Mom", 12)
    r.say("Create a new email.", "compose")
    r.shot("en-pill")
    r.say("Write to Dima that I'll be ten minutes late, the subject is meeting.", "log:question:", 20, 0.6)
    r.shot("en-send")
    r.say("Yes.", "SENT", 8)
    r.say("How many emails from banks are there?", "log:pilot: |voice: started", 12, 2.5)
    r.say("Open the email from Mom.", "open Mom", 8, 1.0)
    r.say("No, from Dima.", "open Dima", 12, 1.0)


def claude(r: Run) -> None:
    r.say("Claude, what is seventeen times twenty three?", "log:Claude: first word", 15, 0.8)
    r.shot("en-card")
    time.sleep(1.5)
    r.say("Tell me in detail how a volcano works.", "log:phrase:", 15, 0.3)
    r.until("Claude is telling the story", lambda: re.search(r"volcano(.|\n)*voice: started", r.text()), 15)
    time.sleep(1.6)
    r.say("Uh-huh.", "log:skipping", 5, 1.5)
    r.say("Stop.", "log:went quiet", 5, 0.8)
    r.say("New tab.", "new tab", 5)
    r.say("Create a file called shopping with milk, bread and cheese in it. Don't open it on the screen.", "log:phrase:", 5, 0)
    r.until("Claude created the file", lambda: os.listdir(f"{STATE}/work"), 40)
    time.sleep(2)
    r.say("Quick mode.", "log:quick mode", 5)


def misc(r: Run) -> None:
    r.say("Show numbers.", "log:numbers on the screen", 5, 0.5)
    r.shot("en-marks", "0,0 1280x720")
    r.say("Click number twelve.", "log:end of speech: ", 4)
    r.say("What can you do?", "log:voice: started", 5, 0.5)
    r.shot("en-help")
    r.say("Stop.", "log:went quiet", 5, 0.8)
    r.ctl("mark")
    time.sleep(1.0)
    r.shot("en-draw", "0,0 1280x720")
    r.ctl("mark")
    time.sleep(0.5)
    r.say("Stop listening.", "log:asleep", 5)


def learn(r: Run) -> None:
    r.say("Remember, when I say work mode, open the calculator and go to workspace two.", "log:question: When you say “work mode”", 6, 0.8)
    r.shot("en-learn")
    r.say("Yes.", "log:learned: work mode", 5, 1.2)
    r.say("Work mode.", r"\| 2$", 6)
    r.say("Go back to workspace one.", r"\| 1$")
    r.say("Close the calculator.", "mail")
    r.say("Black screen.", "log:decision|pilot", 8, 1.5)
    r.say("I meant open the terminal.", "kitty", 6, 0.3)
    r.until("asked whether to remember the correction", lambda: "question: Shall I remember that “black" in r.text(), 5)
    time.sleep(0.8)
    r.say("Yes.", "log:learned: black", 5, 1.2)
    r.say("Close the terminal.", "mail")
    r.say("Black screen.", "kitty", 4)
    r.say("Close the terminal.", "mail")
    r.say("What have you learned?", "log:voice: started", 5, 1.0)
    r.shot("en-list")
    r.say("Forget the command work mode.", "log:question: Forget the command", 6, 0.8)
    r.say("Yes.", "log:forgotten: work mode", 5, 1.0)
    print("✓" if "work mode" not in learned() and "black screen" in learned() else "✗", "the command file:\n    " + learned().replace("\n", "\n    "))


def evo(r: Run) -> None:
    r.say("Evolution mode.", "log:mode: Evolution", 5, 2.5)
    r.say("Make a command that says how much free disk space I have.", "log:phrase:", 5, 0)
    r.until("Claude taught it", lambda: 'do = ["run ' in learned(), 120)
    r.until("finished speaking", lambda: re.search(r"learned(.|\n)*Claude: first word", r.text()), 60)
    time.sleep(1.0)
    r.say("Quick mode.", "log:quick mode", 5, 1.5)
    print("    " + learned().replace("\n", "\n    "))
    say = re.search(r'say = \[\s*"([^"{]+)"', learned())
    r.say((say[1] if say else "how much disk space is left").capitalize() + ".", "log:voice: started", 8, 3.0)


GROUPS = {"quick": (quick, False), "fast": (fast, True), "pilot": (pilot, True), "claude": (claude, False), "misc": (misc, False), "learn": (learn, True), "evo": (evo, False)}

if __name__ == "__main__":
    fn, need = GROUPS[sys.argv[1]]
    synth(re.findall(r'r\.say\("([^"]+)"', open(__file__, encoding="utf-8").read()), f"{HERE}/wav")
    fresh_browser()
    open_mail()
    run = Run('model = "sonnet"\n' if sys.argv[1] == "evo" else "")
    try:
        if ready(run, need):
            fn(run)
            print("memory:", run.rss())
            if bad := [x for x in run.text().splitlines() if re.search("[а-яё]", re.sub("/home/.*", "", x), re.I)]:
                print("✗ Russian text in the log:", *bad[:8], sep="\n    ")
    finally:
        run.stop()
        subprocess.run([f"{HERE}/browser.sh", "stop"])
        print("was on the screen:", state()[:2])
