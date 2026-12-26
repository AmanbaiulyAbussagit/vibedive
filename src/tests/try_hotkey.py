"""Alt+Space: the order of release, the focus in a browser field, an ordinary space and other shortcuts with a space."""
import asyncio
import os
import subprocess
import sys
import time

sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
from e2e import fresh_browser  # noqa: E402
from hotkey import A, ALT, B, CTRL, SPACE, Hotkey  # noqa: E402

from vibedive.ax import Ax  # noqa: E402
from vibedive.desk import Desk, hj  # noqa: E402

fresh_browser()
DIR = f"{os.environ['XDG_RUNTIME_DIR']}/vibedive-nest"
EV, SH = f"{DIR}/events", f"{DIR}/event.sh"
open(EV, "w").close()
with open(SH, "w") as f:
    f.write(f'#!/bin/sh\necho "$1" >> {EV}\n')
os.chmod(SH, 0o755)
h = Hotkey(SH, f'hl.bind("CTRL + SPACE", hl.dsp.exec_cmd("{SH} hex"))\nhl.bind("SUPER + SHIFT + SPACE", hl.dsp.exec_cmd("{SH} layout"))\n')


def case(title, want, *steps):
    n = len(open(EV).read().split())
    for s in steps:
        time.sleep(s) if isinstance(s, float) else h.key(abs(s), s > 0)
    time.sleep(0.3)
    got = open(EV).read().split()[n:]
    print("✓" if got == want else "✗", title, got)


async def field():
    d, ax = Desk(), Ax()
    await ax.connect()
    e = next(e for e in await ax.elements(d.active()) if e.name == "Поиск в почте")
    d.hands.move(e.x, e.y)
    d.hands.click()
    time.sleep(0.1)
    value = lambda: hj("activewindow")["title"].split("search=")[-1].split(" – ")[0]  # noqa: E731
    h.tap(A)
    time.sleep(0.2)
    old = value()[:-1]                       # what earlier tests left in the field
    for order in ((SPACE, ALT), (ALT, SPACE)):
        h.key(ALT, True), h.key(SPACE, True)
        time.sleep(0.2)
        for c in order:
            h.key(c, False)
        h.tap(B)
    h.tap(SPACE), h.tap(A), h.tap(SPACE), h.tap(B)
    time.sleep(0.3)
    t = value().removeprefix(old)
    print("✓" if t == "abb a b" else "✗", f"the field has “{t}”, expected “abb a b”: a space is typed, Alt+Space is not")

try:
    case("space released first", ["press", "release"], ALT, SPACE, 0.3, -SPACE, -ALT)
    case("Alt released first", ["press", "release"], ALT, SPACE, 0.3, -ALT, -SPACE)
    case("a short press", ["press", "release"], ALT, SPACE, -SPACE, -ALT)
    case("only Alt", [], ALT, 0.3, -ALT)
    case("only space", [], SPACE, -SPACE)
    case("Ctrl+Space (Hex) is not affected", ["hex"], CTRL, SPACE, -SPACE, -CTRL)
    asyncio.run(field())
finally:
    h.close()
    subprocess.run([f"{os.path.dirname(os.path.abspath(__file__))}/browser.sh", "stop"])
