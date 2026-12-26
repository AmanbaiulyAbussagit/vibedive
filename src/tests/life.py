"""The life of the assistant through bin/vibedive: sleep after silence, unloading from memory, a crash, a new start.

    eval "$(tests/nest.sh env)"; .venv/bin/python tests/life.py [panel|sleep|talk|again|language|away|crash]
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
from e2e import MIC, NAME, RUN, STATE  # noqa: E402
from voice_file import synth  # noqa: E402

bad = 0


def check(ok, text):
    global bad
    bad += not ok
    print("✓" if ok else "✗", text, flush=True)


def wait(fn, limit):
    t = time.monotonic()
    while time.monotonic() - t < limit:
        if fn():
            return time.monotonic() - t
        time.sleep(0.05)
    return None


def ours() -> list[str]:
    """Every process the assistant started (by its environment), except the browser and the test itself."""
    found = []
    for p in os.listdir("/proc"):
        if p.isdigit() and int(p) != os.getpid():
            try:
                with open(f"/proc/{p}/environ", "rb") as f:
                    if f"VIBEDIVE_LIFE={os.getpid()}".encode() not in f.read().split(b"\0"):
                        continue
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    found.append(f"{p} " + f.read().replace(b"\0", b" ").decode(errors="replace")[:80])
            except OSError:
                pass
    return found


shutil.rmtree(STATE, ignore_errors=True)
os.makedirs(f"{STATE}/bin")
for f in (MIC, MIC + ".log"):
    if os.path.exists(f):
        os.unlink(f)
os.mkfifo(MIC)


def config(sleep_after: int, exit_after: int) -> None:
    with open(f"{STATE}/config.toml", "w") as f:
        f.write(f"[listen]\necho_cancel = false\nsleep_after = {sleep_after}\nexit_after = {exit_after}\n")


config(3, 2)
with open(f"{STATE}/bin/notify-send", "w") as f:          # notifications go to a file, not to the user's screen
    f.write(f'#!/bin/sh\necho "$@" >> {STATE}/notes\n')
os.chmod(f"{STATE}/bin/notify-send", 0o755)
env = {**os.environ, "VIBEDIVE_NAME": NAME, "XDG_STATE_HOME": STATE, "VIBEDIVE_CONFIG": f"{STATE}/config.toml", "VIBEDIVE_DEBUG": "1", "VIBEDIVE_LIFE": str(os.getpid()),
       "PATH": f"{STATE}/bin:{os.environ['PATH']}", "VIBEDIVE_MIC_CMD": f"{sys.executable} {HERE}/fake_mic.py {MIC}",
       "VIBEDIVE_SPEAKER_CMD": f"{sys.executable} {HERE}/fake_speaker.py {STATE}/voice.pcm {{rate}}"}
vibedive = lambda *a: subprocess.run([f"{ROOT}/bin/vibedive", *a], env=env, capture_output=True, text=True).stdout.strip()  # noqa: E731
log = lambda: open(f"{STATE}/{NAME}/vibedive.log", encoding="utf-8").read() if os.path.exists(f"{STATE}/{NAME}/vibedive.log") else ""  # noqa: E731
notes = lambda: open(f"{STATE}/notes").read() if os.path.exists(f"{STATE}/notes") else ""  # noqa: E731
escapes = lambda: sum(b["key"].upper() == "ESCAPE" for b in json.loads(subprocess.run(["hyprctl", "-j", "binds"], capture_output=True, text=True).stdout))  # noqa: E731
pid = lambda: int(open(f"{RUN}/pid").read())  # noqa: E731


def sleeping():
    print("— sleep and unloading —")
    vibedive("start")
    n = len(log())
    check(wait(lambda: "слух готов" in log()[n:], 15) is not None, "started")
    check(escapes() == 1, f"Esc is bound while it listens ({escapes()})")
    with open(f"/proc/{pid()}/oom_score_adj") as f:
        check(int(f.read()) >= 700, "when memory runs short, it goes before the browser")
    t = wait(lambda: "сплю" in log()[n:], 9)
    check(t is not None, f"fell asleep by itself in {t or 0:.1f} s")
    check(wait(lambda: escapes() == 0, 1) is not None, "Esc is free")
    t = wait(lambda: vibedive("status") == "не запущен", 10)
    check(t is not None, f"unloaded from memory in another {t or 0:.1f} s")
    check(wait(lambda: not ours(), 2) is not None, f"no processes are left {ours()}")
    check(not notes(), f"no needless notifications {notes()!r}")


def talking():
    print("— people talk nearby —")
    talk = synth(["Слушай, а ты вчера ходил в кино?", "Да, мне понравилось, особенно актёры.", "А я смотрел дома, было скучновато."], f"{HERE}/wav")
    vibedive("start")
    n = len(log())
    wait(lambda: "слух готов" in log()[n:], 15)
    t0 = time.monotonic()
    for f in talk * 2:                                     # a conversation with ordinary pauses
        if "сплю" in log()[n:]:
            break
        with open(MIC, "w") as m:
            m.write(f + "\n")
        wait(lambda: "сплю" in log()[n:], os.path.getsize(f) / 32000 + 1.3)
    check("сплю" in log()[n:], f"other people talking does not keep it awake: {time.monotonic() - t0:.1f} s")
    print("   ", "; ".join(re.findall(r"решение: (\w+ [\d.]+)", log()[n:])))
    vibedive("quit")
    wait(lambda: not ours(), 6)


def crash():
    print("— a crash —")
    vibedive("start")
    n = len(log())
    wait(lambda: "пилот готов" in log()[n:], 15)
    os.kill(pid(), signal.SIGKILL)
    check(wait(lambda: not ours(), 4) is not None, f"no processes are left {ours()}")
    check("VibeDive" in notes(), f"the user was told: {notes().strip()!r}")
    check(vibedive("status") == "не запущен", "the status is right")
    t0 = time.monotonic()
    subprocess.run(["hyprctl", "eval", 'hl.dispatch(hl.dsp.no_op and hl.dsp.no_op() or nil)'], capture_output=True)
    vibedive("esc")
    check(time.monotonic() - t0 < 0.5, "Esc does not hang after a crash")
    n = len(log())
    vibedive("start")
    check(wait(lambda: "слух готов" in log()[n:], 15) is not None, "came up again")
    check(escapes() == 1, f"Esc is bound once ({escapes()})")


def polite():
    print("— a polite stop —")
    notes_before = notes()
    os.kill(pid(), signal.SIGTERM)
    check(wait(lambda: not ours(), 5) is not None, f"closed completely on SIGTERM {ours()}")
    check(escapes() == 0 and notes() == notes_before, "Esc is free, no notification")


def again():
    print("— restart —")
    config(60, 60)
    vibedive("start")
    n = len(log())
    wait(lambda: "слух готов" in log()[n:], 15)
    was, n = pid(), len(log())
    vibedive("restart")
    t = wait(lambda: "слух готов" in log()[n:], 15)
    check(t is not None and pid() != was, f"listens again in {t or 0:.1f} s")
    check(escapes() == 1, f"Esc is bound once ({escapes()})")
    vibedive("sleep")
    vibedive("restart")
    check(wait(lambda: not ours(), 6) is not None, f"the sleeping one closed and did not turn the microphone on {ours()}")
    check(not notes(), f"no needless notifications {notes()!r}")
    config(3, 2)


def language():
    """vibedive language en while the assistant is running, and back."""
    print("— changing the language —")
    config(60, 60)
    vibedive("start")
    n = len(log())
    wait(lambda: "слух готов" in log()[n:], 15)
    for lang, ready, words, done in (("en", "hearing is ready", "workspace two", "Workspace 2"), ("ru", "слух готов", "первый стол", "Стол 1")):
        was, n = pid(), len(log())
        said = vibedive("language", lang)
        t = wait(lambda: ready in log()[n:], 20)
        check(t is not None and pid() != was, f"{said!r}: listens in {t or 0:.1f} s")
        with open(f"{STATE}/config.toml", encoding="utf-8") as f:
            text = f.read()
        check(text.count("language") == 1 and f'language = "{lang}"' in text and "sleep_after = 60" in text, "one line changed in the settings")
        n = len(log())
        vibedive("text", words)
        check(wait(lambda: done in log()[n:], 5) is not None, f"understands “{words}”")
        panel = [p for p in ours() if "overlay" in p]
        with open(f"/proc/{panel[0].split()[0]}/environ", "rb") as f:
            check(f"VIBEDIVE_LANG={lang}".encode() in f.read().split(b"\0"), "the pill is in the same language")
    vibedive("quit")
    wait(lambda: not ours(), 6)
    config(3, 2)


def away():
    print("— the human locked the screen and left —")
    from vibedive.desk import Desk, DeskError, locked
    config(60, 60)
    vibedive("start")
    n = len(log())
    wait(lambda: "пилот готов" in log()[n:], 15)
    lock = subprocess.Popen(["qs", "-p", f"{HERE}/lock.qml", "--no-color"], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    check(wait(locked, 4) is not None, "the screen is locked")
    t = wait(lambda: "засыпаю: экран заблокирован" in log()[n:], 3)
    check(t is not None, f"the microphone went off in {t or 0:.1f} s")
    for what, fn in (("text", lambda h: h.type("abc")), ("a click", lambda h: h.click()), ("a key", lambda h: h.key(["Return"]))):
        try:
            fn(Desk().hands)
            check(False, f"{what} went to the lock screen")
        except DeskError as e:
            check("заблокирован" in str(e), f"{what} was not let through: {e}")
    t = wait(lambda: not ours(), 6)
    check(t is not None and "выгружаюсь" in log()[n:], f"unloaded in another {t or 0:.1f} s, the laptop may sleep")
    check(not notes(), f"no notifications {notes()!r}")
    lock.wait(12)
    check(not locked(), "the screen is unlocked")
    n = len(log())
    vibedive("start")
    check(wait(lambda: "слух готов" in log()[n:], 15) is not None, "the human is back: it listens again")
    vibedive("quit")
    wait(lambda: not ours(), 6)
    config(3, 2)


def fallen():
    print("— the pill crashed —")
    config(60, 60)
    vibedive("start")
    n = len(log())
    wait(lambda: "слух готов" in log()[n:], 15)
    panels = lambda: [int(p.split()[0]) for p in ours() if " qs -p" in p]  # noqa: E731
    was = panels()
    check(len(was) == 1, f"one pill {was}")
    os.kill(was[0], signal.SIGKILL)
    t = wait(lambda: panels() and panels() != was, 5)
    check(t is not None, f"the pill came back by itself in {t or 0:.1f} s")
    time.sleep(2)
    check(len(panels()) == 1 and not notes(), "one of them and no needless notifications")
    t0 = time.monotonic()
    while "засыпаю" not in log()[n:] and time.monotonic() - t0 < 25:
        for p in panels():
            os.kill(p, signal.SIGKILL)
        time.sleep(0.2)
    check("плашка не держится, засыпаю" in log()[n:], "it crashes again and again: no longer listening")
    check("Микрофон выключен" in notes(), f"the user was told: {notes().strip()!r}")
    vibedive("quit")
    check(wait(lambda: not ours(), 6) is not None, f"no processes are left {ours()}")
    config(3, 2)
    os.unlink(f"{STATE}/notes")


PARTS = {"panel": [fallen], "sleep": [sleeping], "talk": [talking], "again": [again], "language": [language], "away": [away], "crash": [crash, polite]}
for part in sys.argv[1:] or PARTS:
    for fn in PARTS[part]:
        fn()
print("result:", "all is well" if not bad else f"errors: {bad}")
raise SystemExit(bool(bad))
