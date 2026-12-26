"""The README video, part 1: filming on the hidden desktop. Everything is real except the human voice, which is read by Piper. The video is entirely in English.

    LANGUAGE=en_US:en LANG=en_US.UTF-8 tests/nest.sh start; eval "$(tests/nest.sh env)"
    .venv/bin/python tools/demo/record.py FOLDER panel|photo|chain|menus|evo|mail
Every scene has its own folder with raw.mp4, sound.npy and events.json; render.py makes the video out of them. Claude is real in every scene, so this spends the limit.
In the final cut voices.py replaces the human voice: john is only needed for filming. The user's settings do not change: the panel, the chat and the project are samples (folder set).
The human voice is john and the assistant's is kristin (both from the Piper set, LibriVox recordings in the public domain); john lives in models/john:
github.com/k2-fsa/sherpa-onnx, release tts-models, vits-piper-en_US-john-medium.
"""
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NEST = f"{os.environ['XDG_RUNTIME_DIR']}/vibedive-nest"
if not os.path.exists(f"{NEST}/env") or f"NEST_SIG={os.environ.get('HYPRLAND_INSTANCE_SIGNATURE')}\n" not in open(f"{NEST}/env").read():
    raise SystemExit("film only on the hidden desktop: every window here is closed at the end")
os.environ |= {"VIBEDIVE_LANG": "en", "LANGUAGE": "en_US:en", "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}
sys.path[:0] = [ROOT, f"{ROOT}/tests"]
import hotkey  # noqa: E402
import numpy as np  # noqa: E402
from e2e import HERE, STATE, Run, state  # noqa: E402
from hotkey import Hotkey  # noqa: E402
from try_common import find, line, until  # noqa: E402
from voice_file import RATE, synth  # noqa: E402

from vibedive.desk import Desk  # noqa: E402

RC, VOICE_RATE = 97, 22050
hotkey.MODS[RC] = 4
SCENE = sys.argv[2]
OUT = f"{os.path.abspath(sys.argv[1])}/{SCENE}"
DEMO = os.path.dirname(os.path.abspath(__file__))
LOOK = """
hl.monitor({ output = "TEST", mode = "2560x1440@60", position = "0x0", scale = 2 })
hl.config({ general = { gaps_in = 6, gaps_out = { top = 58, right = 18, bottom = 18, left = 18 } },
    decoration = { rounding = 14, shadow = { enabled = true, range = 30, color = "rgba(00000088)" } }, animations = { enabled = true } })
"""
NUM = dict(zip(range(1, 21), "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()))
raw, events, sounds, heard, going = f"{OUT}/raw.mp4", [], [], [], True
os.makedirs(OUT, exist_ok=True)


def mark(**kw):
    events.append({"t": kw.pop("t", None) or time.monotonic(), **kw})


def quote(text):
    """VibeDive's words in quotation marks; the marks inside are single."""
    return "“" + text.translate(str.maketrans({"“": "‘", "”": "’", "'": "’"})) + "”"


def wav(text, voice="", speed=1.0):
    """Read aloud in advance, when the answer has to come at once. voice is how to read it if the voice mangles a name."""
    return synth([(voice or text + "." * (text[-1] != "?")).replace("’", "'")], f"{STATE}-wav", "john", speed)[0]


def say(r, text, voice="", speed=1.0, **kw):
    path = wav(text, voice, speed)
    end = r._feed(text, path)
    assert end, "the microphone is off"
    start = end - os.path.getsize(path) / 2 / RATE
    mark(t=start, cap=f"“{text}”", who="you", **kw)
    sounds.append((start, path))


def listen():
    """When VibeDive spoke and what it said: the file of the fake speaker grows in real time."""
    path, at = f"{STATE}/voice.pcm", 0
    while going:
        size = os.path.getsize(path) if os.path.exists(path) else 0
        if size > at:
            heard.append((time.monotonic(), at, size))
            at = size
        time.sleep(0.005)


def need(r, fn, timeout, what):
    if not until(fn, timeout):
        raise SystemExit(f"✗ {what}: {state()[:2]}\n" + "\n".join(r.text().splitlines()[-25:]))
WORK, WEB = f"{STATE}/work", "http://mail.localhost:8123"      # the folder where Claude works: it already trusts this one
title = lambda: state()[1]  # noqa: E731
key = lambda t: re.sub("[^a-z]", "", t.lower().split(" - brave")[0].split(" – brave")[0])  # noqa: E731
quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
helpers, rec = [], None
TOP = f'projects = "{WORK}"\n'
CFG = f'model = "sonnet"\n[names]\n"lesson" = "{WEB}/work/planets/index.html"\n'      # [claude] continues: the model
os.environ["QS_NO_RELOAD_POPUP"] = "1"
os.environ["IS_DEMO"] = "1"                                # Claude Code does not show the email and the organization


def start(hands, x=760, y=520):
    """Start recording."""
    global rec
    subprocess.run(["hyprctl", "dismissnotify"], stdout=subprocess.DEVNULL)
    hands.move(x, y)
    threading.Thread(target=listen, daemon=True).start()
    time.sleep(0.6)
    rec = subprocess.Popen(["wf-recorder", "-y", "-D", "-o", "TEST", "-r", "30", "-c", "libx264", "-p", "preset=ultrafast", "-p", "crf=14", "-f", raw],
                           env={**os.environ, "WF_RECORDER_FORCE": "1"}, **quiet)
    assert until(lambda: os.path.exists(raw) and os.path.getsize(raw) > 0, 5), "the recording did not start"
    time.sleep(1.0)


def spoken(gap=0.5, limit=30):
    """Wait until VibeDive finishes speaking."""
    until(lambda: heard and time.monotonic() - heard[-1][0] > gap, limit)


def answer(r, start, **kw):
    """A caption with what VibeDive asked aloud."""
    m = r.wait("question: (.*)", 40, start)
    if not m:
        raise SystemExit("✗ did not ask:\n" + r.text()[start:])
    mark(cap=quote(m[1]), who="vibedive", **kw)


def voiced(r, text):
    """VibeDive is speaking: add a caption and listen to the end."""
    said = len(heard)
    mark(cap=quote(text), who="vibedive")
    need(r, lambda: len(heard) > said, 8, f"was not spoken: {text}")
    spoken()
    mark(done=1)


def reply(r, start):
    """Listen to what Claude said at the end."""
    m = r.wait("Claude’s answer: (.*)", 60, start)
    if not m:
        raise SystemExit("✗ Claude did not answer:\n" + r.text()[start:])
    voiced(r, m[1])


def panel(r, hk, hands):
    """Circle a row of a widget and ask Claude to change the widget itself."""
    start(hands, 700, 420)
    mark(scene="Circle it. Say it. It changes.", zoom=[900, 250, 1.35])
    time.sleep(0.9)
    hk.tap(RC)
    time.sleep(0.4)
    line(hands, [(1076 + 172 * np.cos(a), 350 + 58 * np.sin(a)) for a in np.linspace(-0.4, 2 * np.pi - 0.3, 26)], 0.03)
    time.sleep(0.25)
    qml, n = f"{WORK}/panel/shell.qml", len(r.text())
    was = open(qml).read()
    say(r, "Claude, hide this when there’s nothing new")
    need(r, lambda: open(qml).read() != was, 120, "Claude did not fix the widget")
    mark(done=1)
    reply(r, n)
    time.sleep(0.6)
    mark(end=1)


def photo(r, hk, hands):
    """A picture editor by voice: the first steps from a blank page."""
    start(hands, 640, 640)
    mark(scene="A photo editor, hands-free", zoom=[640, 360, 1.0])
    time.sleep(0.4)
    for text, log, seen in (("Open PhotoCraft", "Opening PhotoCraft", ""), ("Create a new project", "pilot: .*[|]", "Untitled"),
                            ("Now put a rectangle there", "pilot: .*[|]", "*Untitled"), ("Make it orange", "pilot: .*[|]", "")):
        n = len(r.text())
        say(r, text)
        if "Open" not in text:
            time.sleep(0.3)
            mark(fast=1)
        need(r, lambda: re.search(log, r.text()[n:]), 40, text)  # noqa: B023
        need(r, lambda: "photocraft" in state()[0], 10, "the editor did not open")
        assert not seen or until(lambda: seen in title(), 3), (text, title())  # noqa: B023
        if "Open" not in text:
            mark(slow=1)
        mark(done=1)
        time.sleep(1.6 if "Open" in text else 0.7)
    time.sleep(1.2)
    mark(end=1)


def menus(r, hk, hands):
    """Circle what is not needed in two menus at once: Claude finds those rows and removes them."""
    start(hands, 640, 560)
    mark(scene="Circle what you don’t need", zoom=[640, 300, 1.2])
    time.sleep(0.7)
    hk.tap(RC)
    time.sleep(0.4)
    for x, y, w in ((369, 338, 72), (771, 338, 104), (716, 426, 50)):
        line(hands, [(x + w * np.cos(a), y + 22 * np.sin(a)) for a in np.linspace(-0.4, 2 * np.pi - 0.3, 20)], 0.02)
        time.sleep(0.15)
    n = len(r.text())
    say(r, "Claude, delete everything I marked", speed=0.95)
    time.sleep(0.3)
    mark(fast=1)
    qml = f"{WORK}/menus/shell.qml"
    need(r, lambda: not any(x in open(qml).read() for x in ("Use Stacks", "Import from Phone", "Share")), 120, "Claude did not remove the items")
    mark(slow=1)
    reply(r, n)
    time.sleep(0.8)
    mark(end=1)


def chain(r, hk, hands):
    """A chat → files → Claude Code in a terminal → a finished lesson."""
    wav("That one, the first that came up")
    start(hands)
    # VibeDive typed the name into the search and found three: the human looks at the list and says which one
    mark(scene="Just say which one", zoom=[427, 240, 1.5])       # the edge of the frame is the edge of the screen: the pill is visible
    time.sleep(0.5)
    n = len(r.text())
    say(r, "Find my chat with Alikhan", "Find my chat with Aleekhahn.")
    need(r, lambda: key(title()).endswith("alikhan"), 30, "not found")
    assert "Alikhan" in title(), "the name is not typed as it is on the screen: " + title()
    mark(done=1)
    time.sleep(0.4)
    say(r, "That one, the first that came up")
    need(r, lambda: "Alikhan S." in title(), 30, "the chat did not open")
    assert "I question: " not in r.text()[n:], "asked again:\n" + r.text()[n:]
    mark(done=1)
    time.sleep(1.1)
    mark(scene="From a chat to a finished lesson", zoom=[560, 300, 1.2])
    time.sleep(0.3)
    say(r, "Download both files")
    files = f"{WORK}/planets/files"
    need(r, lambda: len([f for f in os.listdir(files) if f.endswith((".csv", ".txt"))]) == 2, 25, "the files did not download")
    mark(done=1)
    time.sleep(1.2)
    mark(zoom=[640, 360, 1.0])
    say(r, "Open the Planets project", speed=0.95)
    need(r, lambda: "continuing a session: open" in r.text(), 25, "the session did not open")
    mark(done=1)
    voiced(r, "I’ve opened the project Planets. What shall we do?")
    mark(cut=1)
    time.sleep(0.5)
    mark(keep=1)
    n = len(r.text())
    say(r, "Turn these files into an interactive lesson")
    need(r, lambda: "phrase: " in r.text()[n:], 8, "did not hear")
    time.sleep(0.3)
    mark(fast=1)
    page = f"{WORK}/planets/index.html"
    need(r, lambda: os.path.exists(page), 240, "the lesson did not appear")
    r.wait("turn ", 90, n)
    mark(slow=1)
    voiced(r, "The lesson is ready.")                      # as CLAUDE.md of the sample project says
    time.sleep(0.3)
    say(r, "Quick mode")
    time.sleep(1.0)
    say(r, "Open the lesson")
    need(r, lambda: "chat" not in title().lower() and "brave" in state()[0], 10, "the lesson did not open")
    mark(done=1)
    time.sleep(1.0)
    say(r, "Full screen")
    time.sleep(1.2)
    mark(done=1)
    time.sleep(1.5)
    n = len(r.text())
    say(r, "Press Jupiter")
    r.wait("pilot: |end of speech: ", 10, n)
    mark(done=1)
    time.sleep(2.5)
    mark(end=1)


def evo(r, hk, hands):
    """Evolution mode: Claude writes a command, and it works at once."""
    start(hands, 700, 420)
    mark(scene="Missing a feature? Teach it.", zoom=[640, 260, 1.4])
    time.sleep(0.4)
    say(r, "Evolution mode")
    need(r, lambda: "mode: Evolution" in r.text(), 6, "the mode did not turn on")
    voiced(r, "Evolution mode. What should I learn?")
    n = len(r.text())
    say(r, "Learn to tell me how much free space I have")
    time.sleep(0.3)
    mark(fast=1)
    skills = f"{STATE}/skills-en"
    need(r, lambda: os.path.exists(f"{skills}/commands.toml") and "run " in open(f"{skills}/commands.toml").read(), 150, "the command did not appear")
    r.wait("Claude’s answer: ", 60, n)
    mark(slow=1)
    reply(r, n)
    said = len(heard)
    say(r, "How much free space do I have?")          # what was learned works in the middle of a conversation too
    need(r, lambda: len(heard) > said, 10, "did not answer")
    done = open(f"{skills}/commands.toml").read()
    print(done)
    out = subprocess.run(["sh", "-c", re.search(r"(?m)^do = .*?run ([^\"']+)", done)[1]], cwd=skills, capture_output=True, text=True).stdout.strip()
    mark(cap=quote(out), who="vibedive")
    spoken(0.6, 10)
    time.sleep(0.6)
    mark(done=1, end=1)


def mail(r, hk, hands):
    """Email: a letter to Alikhan, numbers, quick commands."""
    start(hands)
    # 1. a task in several steps
    mark(scene="Give it a task", zoom=[640, 360, 1.0])
    time.sleep(0.5)
    n = len(r.text())
    say(r, "Tell Alikhan the meeting moved to five o’clock", "Tell Aleekhahn the meeting moved to five o'clock.")
    need(r, lambda: "compose" in title(), 20, "the letter was not started")
    mark(zoom=[698, 327, 1.1], hush=1, fast=1)            # remove the caption: it would cover the letter
    need(r, lambda: "question: " in r.text()[n:], 40, "did not ask")
    mark(slow=1)
    answer(r, n, left=1)
    time.sleep(0.5)
    until(lambda: heard and time.monotonic() - heard[-1][0] > 0.35, 8)
    time.sleep(0.2)
    say(r, "Yes", left=1)
    need(r, lambda: "sent" in title(), 12, "not sent")
    mark(done=1)
    time.sleep(1.8)

    # 2. numbers
    mark(scene="Or call out a number", zoom=[640, 360, 1.0])
    time.sleep(0.4)
    say(r, "Show numbers")
    need(r, lambda: "numbers on the screen" in r.text(), 6, "no numbers")
    mark(zoom=[330, 250, 1.6])
    time.sleep(1.2)
    mark(cut=1)
    num = asyncio.run(find("Inbox"))[0].n
    mark(keep=1)
    say(r, f"Press number {num}", f"Press number {NUM.get(num, num)}.")
    need(r, lambda: "inbox" in title(), 8, "did not press the number")
    mark(done=1)
    time.sleep(0.9)

    # 3. quick commands
    mark(scene="Everyday commands are instant", zoom=[640, 360, 1.0])
    time.sleep(0.3)
    say(r, "Open the calculator")
    need(r, lambda: "alculator" in state()[0], 8, "no calculator")
    mark(done=1)
    time.sleep(1.0)
    say(r, "Go to workspace two")
    need(r, lambda: state()[5] == 2, 6, "not the second workspace")
    mark(done=1)
    time.sleep(1.6)
    mark(end=1)
    time.sleep(0.5)


PAGE = {"mail": "/", "chain": "/chat.html"}
subprocess.run([f"{HERE}/browser.sh", "stop"])
if subprocess.run([f"{HERE}/nest.sh", "room"]).returncode:
    raise SystemExit(3)
# Create the wallpaper from scratch for each take, outside the source tree.
from wallpaper import make_wallpaper  # noqa: E402
make_wallpaper(f"{OUT}/wall.png")
with open(f"{OUT}/paper.conf", "w") as f:
    f.write(f"splash = false\nwallpaper {{\n monitor = TEST\n path = {OUT}/wall.png\n fit_mode = cover\n}}\n")
hk, r = Hotkey("true", LOOK), None
try:
    helpers.append(subprocess.Popen(["hyprpaper", "-c", f"{OUT}/paper.conf"], **quiet))
    r = Run(CFG, TOP)
    for d in ("panel", "menus", "planets"):
        shutil.copytree(f"{DEMO}/set/{d}", f"{WORK}/{d}", dirs_exist_ok=True)
    shutil.copy(f"{DEMO}/set/CLAUDE.md", WORK)
    if SCENE == "evo":                                     # the commands are next to WORK, not inside it
        with open(f"{STATE}/CLAUDE.md", "w") as f:
            f.write("Always answer in English. When the new command is saved and works, answer only: Done. Try it.\n")
    os.makedirs(f"{WORK}/planets/files")
    os.makedirs(f"{WORK}/planets/.claude")
    with open(f"{WORK}/planets/.claude/settings.json", "w") as f:      # without the user's hooks and status line
        json.dump({"model": "sonnet", "disableAllHooks": True, "permissions": {"defaultMode": "acceptEdits"}}, f)
    www = f"{OUT}/www"                                     # the chat, the mail and the finished lesson
    os.makedirs(www, exist_ok=True)
    for f in ("index.html", "chat.html", "planets.csv", "quiz.txt"):
        shutil.copy(f"{DEMO}/{f}", www)
    if not os.path.islink(f"{www}/work"):
        os.symlink(WORK, f"{www}/work")
    helpers.append(subprocess.Popen([sys.executable, "-m", "http.server", "8123", "--bind", "127.0.0.1", "-d", www], **quiet))
    if SCENE in ("panel", "menus"):
        helpers.append(subprocess.Popen(["quickshell", "-p", f"{WORK}/{SCENE}/shell.qml"], **quiet))
    if SCENE == "photo":                                   # its own settings and a separate copy: do not touch the user's PhotoCraft
        os.makedirs(f"{OUT}/photocraft", exist_ok=True)
        with open(f"{OUT}/photocraft/config.toml", "w") as f:
            f.write('schema_version = 2\n[interface]\nlanguage = "en"\n')
        run = f"{NEST}/bin/photocraft"      # on the hidden desktop this folder comes first in PATH
        with open(run, "w") as f:
            f.write(f'#!/bin/sh\nPHOTOCRAFT_CONFIG_DIR="{OUT}/photocraft" PHOTOCRAFT_NEW_INSTANCE=1 exec /usr/bin/photocraft "$@"\n')
        os.chmod(run, 0o755)
    if SCENE in PAGE:
        os.environ["VIBEDIVE_TEST_DOWNLOADS"] = f"{WORK}/planets/files"  # and not the user's Downloads
        subprocess.run([f"{HERE}/browser.sh", "start", WEB + PAGE[SCENE]])
    assert r.wait("pilot is ready", 25), r.text()[-800:]
    time.sleep(1.0)
    {"panel": panel, "photo": photo, "chain": chain, "menus": menus, "evo": evo, "mail": mail}[SCENE](r, hk, Desk(browser=["/bin/true"]).hands)
    time.sleep(0.5)
finally:
    going = False
    if rec:
        rec.send_signal(signal.SIGINT)
        stopped = time.monotonic()
        rec.wait(20)
    if r and r.p.poll() is None:
        r.ctl("quit")
        try:
            r.p.wait(6)
        except subprocess.TimeoutExpired:
            r.p.kill()
    subprocess.run([f"{HERE}/browser.sh", "stop"])
    subprocess.run("hyprctl -j clients | grep -oP '\"pid\": \\K\\d+' | xargs -r kill", shell=True)
    for p in helpers:
        p.terminate()
    hk.close()

# the recording has no gaps, so its start is its end minus its length
length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", raw], capture_output=True, text=True).stdout)
t0 = stopped - length
track = np.zeros((int((length + 1) * 48000), 2), np.float32)      # human | VibeDive


def put(at, x, rate, col):
    y = np.interp(np.arange(int(len(x) * 48000 / rate)) * rate / 48000, np.arange(len(x)), x.astype(np.float32) / 32768)
    i = max(0, int((at - t0) * 48000))
    y = y[:len(track) - i]
    track[i:i + len(y), col] += y


for at, path in sounds:
    put(at, np.fromfile(path, np.int16), RATE, 0)
voice, i = np.fromfile(f"{STATE}/voice.pcm", np.int16) if heard else [], 0
while i < len(heard):                                      # the pieces of one phrase go one after another, without clicks
    j = i
    while j + 1 < len(heard) and heard[j + 1][0] - heard[j][0] < 0.3:
        j += 1
    put(heard[i][0], voice[heard[i][1] // 2:heard[j][2] // 2], VOICE_RATE, 1)
    i = j + 1
np.save(f"{OUT}/sound.npy", track)
for e in events:
    e["t"] = round(e["t"] - t0, 3)
with open(f"{OUT}/events.json", "w") as f:
    json.dump(events, f, ensure_ascii=False, indent=1)
print(f"recorded {length:.1f} s", json.dumps(events, ensure_ascii=False))
print("\n".join(x for x in r.text().splitlines() if re.search("question: |marks: |phrase: |pilot: ", x)))
