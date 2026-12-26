"""“Listen without acting” on the hidden desktop: the real right Alt, a voice with long pauses.

    eval "$(tests/nest.sh env)"; PYTHONPATH=. .venv/bin/python tests/try_listen.py [FOLDER FOR PICTURES]
"""
import os
import subprocess
import sys
import time

import hotkey
from e2e import HERE, MIC, Run, fresh_browser, state
from hotkey import ALT, SPACE, Hotkey
from voice_file import synth

RA, SHIFT, TAB = 100, 42, 15
hotkey.MODS.update({RA: 8, SHIFT: 1})
OUT, bad = sys.argv[1] if len(sys.argv) > 1 else "", 0


def check(ok, what):
    global bad
    bad += not ok
    print("✓" if ok else "✗", what, flush=True)


def shot(name):
    if OUT:
        subprocess.run(["/usr/bin/grim", "-g", "240,0 800x120", f"{OUT}/{name}.png"])


def mic(s):
    with open(MIC, "w") as f:
        f.write(s + "\n")


SAY = ["Открой новую вкладку.", "И перейди на второй рабочий стол."]      # the microphone is turned off between them
wav = synth(SAY, f"{HERE}/wav")
fresh_browser()
hk = Hotkey("true")
r = Run()
try:
    assert r.wait("пилот готов", 25), r.text()[-800:]
    for name, keys in (("right Alt + Tab", (RA, TAB)), ("right Alt + Shift", (RA, SHIFT)), ("left Alt", (ALT,)), ("right Alt + Space", (RA, SPACE))):
        hk.tap(*keys)
        time.sleep(0.25)
        check("слушаю, не выполняя" not in r.text(), f"{name} does not turn the mode on")
    before = state()
    hk.tap(RA)
    check(r.wait("слушаю, не выполняя", 2), "right Alt turns it on")
    time.sleep(0.3); shot("5-listening")
    for i, p in enumerate(wav):
        r._feed(SAY[i], p)
        if not i:
            time.sleep(1.2)
            mic("mute"); time.sleep(4); mic("unmute")
        time.sleep(2.0)                                    # an ordinary phrase would have been carried out long ago
    shot("6-collected")
    n = r.text().count("запомнила: ")
    check(n == 2, f"phrases collected: {n}, the microphone was off between them")
    check(state() == before, "nothing was carried out")
    t = time.monotonic()
    hk.tap(RA)
    while time.monotonic() - t < 8 and state()[5] != 2:
        time.sleep(0.01)
    took = time.monotonic() - t
    done = r.text()
    check(state()[5] == 2, f"carried out {took:.1f} s after the second press")
    check("фраза: " in done, [x.split(" I ")[-1] for x in done.splitlines() if "фраза: " in x])
    print("\n".join("    " + x for x in done.splitlines()[-8:]))
finally:
    if r.p.poll() is None:
        r.ctl("quit")
    try:
        r.p.wait(6)
    except subprocess.TimeoutExpired:
        r.p.kill()
    hk.close()
    subprocess.run([f"{os.path.dirname(os.path.abspath(__file__))}/browser.sh", "stop"])
print("errors:", bad)
sys.exit(bool(bad))
