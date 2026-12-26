"""Holding the key: a cold start through bin/vibedive, a phrase right after the press, the release, and a second time when it is warm.

hold.py key presses the real Alt+Space: keyboard → Hyprland → bin/vibedive, as it is for the user.
"""
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
from e2e import MIC, NAME, RUN, STATE, fresh_browser, state  # noqa: E402
from voice_file import synth  # noqa: E402

phrases = ["Новая вкладка.", "Закрой вкладку.", "Открой письмо от мамы."]
wav = synth(phrases, f"{HERE}/wav")
fresh_browser()
shutil.rmtree(STATE, ignore_errors=True)
os.makedirs(STATE, exist_ok=True)
for f in (MIC, MIC + ".log"):
    if os.path.exists(f):
        os.unlink(f)
os.mkfifo(MIC)
open(f"{STATE}/config.toml", "w").write("[listen]\necho_cancel = false\n[pilot]\nspeculate = true\n")
env = {**os.environ, "VIBEDIVE_NAME": NAME, "XDG_STATE_HOME": STATE, "VIBEDIVE_CONFIG": f"{STATE}/config.toml", "VIBEDIVE_DEBUG": "1",
       "VIBEDIVE_MIC_CMD": f"{sys.executable} {HERE}/fake_mic.py {MIC}", "VIBEDIVE_SPEAKER_CMD": f"{sys.executable} {HERE}/fake_speaker.py {STATE}/voice.pcm {{rate}}",
       "VIBEDIVE_BROWSER": f"{HERE}/browser-open.sh"}
vibedive = lambda *a: subprocess.run([f"{ROOT}/bin/vibedive", *a], env=env)  # noqa: E731
press, release = lambda: vibedive("press"), lambda: vibedive("release")  # noqa: E731
if "key" in sys.argv[1:]:
    from hotkey import ALT, SPACE, Hotkey  # noqa: E402
    with open(f"{STATE}/vibedive", "w") as f:  # Hyprland starts the command with its own environment: add only the test variables
        f.write("#!/bin/sh\n" + "".join(f"export {k}='{v}'\n" for k, v in env.items() if k.startswith("VIBEDIVE_") or k == "XDG_STATE_HOME") + f'exec {ROOT}/bin/vibedive "$@"\n')
    os.chmod(f"{STATE}/vibedive", 0o755)
    hk = Hotkey(f"{STATE}/vibedive")
    press = lambda: (hk.key(ALT, True), hk.key(SPACE, True))  # noqa: E731
    release = lambda: (hk.key(SPACE, False), hk.key(ALT, False))  # noqa: E731
logf = f"{STATE}/{NAME}/vibedive.log"
text = lambda: open(logf, encoding="utf-8").read() if os.path.exists(logf) else ""  # noqa: E731


def hold(i, cold=False):
    before, n = state(), len(text())
    t = time.monotonic()
    press()
    t1 = time.monotonic()
    with open(MIC, "w") as m:                  # start speaking as soon as the microphone is open
        m.write(wav[i] + "\n")
    t2 = time.monotonic()
    dur = os.path.getsize(wav[i]) / 32000
    time.sleep(dur + 0.12)
    release()
    t3 = time.monotonic()
    hit = None
    while time.monotonic() - t3 < 6:
        if state() != before:
            hit = time.monotonic()
            break
        time.sleep(0.004)
    print(f"{'✓' if hit else '✗'} “{phrases[i]}”: the vibedive command {1000 * (t1 - t):.0f} ms, microphone in {t2 - t:.2f} s,  "
          f"from the release to the result {(hit - t3) * 1000 if hit else -1:.0f} ms →  {state()[1][:40]}")
    time.sleep(0.6)
    return n


hold(0, True)
hold(1)
hold(2)
for _ in range(60):
    if re.search(r"пилот: |быстрая модель", text().split(phrases[2].rstrip("."))[-1]) or "нажала" in text():
        break
    time.sleep(0.1)
time.sleep(3.2)
print("the microphone is off after the phrase:", subprocess.run(["pgrep", "-f", MIC], capture_output=True).returncode == 1)
vibedive("status")
print("— Esc twice —")
press(); time.sleep(0.05); release(); time.sleep(0.4)          # a short press means: turn on and stay on
n = len(text()); vibedive("esc"); time.sleep(0.15); vibedive("esc"); time.sleep(0.6)
print("the microphone is off after Esc×2:", subprocess.run(["pgrep", "-f", MIC], capture_output=True).returncode == 1)
vibedive("quit"); time.sleep(1.5); vibedive("status")
if "key" in sys.argv[1:]:
    hk.close()
subprocess.run([f"{HERE}/browser.sh", "stop"])
print("\n".join(re.sub(r"^\S+ ", "", ln)[:170] for ln in text().splitlines()))
print("output:", open(f"{RUN}/out.log").read()[-800:] if os.path.exists(f"{RUN}/out.log") else "")
