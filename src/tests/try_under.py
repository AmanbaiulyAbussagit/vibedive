"""The pill is not in the way: clicks and scrolling under it reach the window, and the screen does not go dark during a conversation.

    eval "$(tests/nest.sh env)"; .venv/bin/python tests/try_under.py
"""
import asyncio
import os
import subprocess
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["VIBEDIVE_NAME"] = "vibedive-test"
import vibedive.daemon as daemon  # noqa: E402
from vibedive.config import RUN  # noqa: E402
from vibedive.desk import Desk, hj  # noqa: E402
from vibedive.panel import Panel  # noqa: E402

LONG = "Длинный ответ, чтобы карточка была большой. " * 14
IDLE = f"{RUN}/idle"
title = lambda: next((w["title"] for w in hj("clients") if "Brave" in w["title"]), "")  # noqa: E731
bad = 0


def check(ok, text):
    global bad
    bad += not ok
    print("✓" if ok else "✗", text, flush=True)


async def main():
    os.makedirs(RUN, exist_ok=True)
    loop, seen = asyncio.get_running_loop(), []
    p = Panel(lambda m: seen.append(m["t"]))
    await p.start()
    hands = Desk().hands
    run = lambda fn, *a: loop.run_in_executor(None, fn, *a)  # noqa: E731
    p.state(shown=True, phase="idle", line="Проверка плашки")
    await asyncio.sleep(1.2)

    async def click(x, y):
        """What it hit: the window, the pill or nothing."""
        was, n, t = title(), len(seen), time.monotonic()
        await run(hands.move, x, y)
        await asyncio.sleep(0.02)
        await run(hands.click)
        took = (time.monotonic() - t) * 1000
        for _ in range(30):
            await asyncio.sleep(0.02)
            if title() != was:
                return "window", took
            if len(seen) > n:
                return "pill", took
        return "nothing", took

    check((await click(640, 69))[0] == "pill", "without letting it through, a click goes to the pill (that is how a human clicks)")
    me = types.SimpleNamespace(panel=p, loop=loop, through_at=0.0)
    hands.uncover = lambda x, y: daemon.Daemon._uncover(me, x, y)
    got = []
    for _ in range(6):
        got.append(await click(640, 69))
        await asyncio.sleep(0.75)                          # the pill blocks the mouse again
    check(all(g == "window" for g, _ in got), "the assistant clicks through the pill: " + ", ".join(f"{g} {t:.0f} ms" for g, t in got))
    p.card(LONG)
    await asyncio.sleep(0.4)
    r = await click(640, 220)
    check(r[0] == "window", f"and through the card: {r[0]}")
    await asyncio.sleep(0.8)
    await run(lambda: hands.scroll(dy=1))
    await asyncio.sleep(0.3)
    check(title().startswith("Scrolled"), f"scrolling under the card: {title()[:20]}")
    await asyncio.sleep(0.8)
    r = await click(200, 300)
    check(r[0] == "window" and r[1] < 60, f"no delay away from the pill: {r[1]:.0f} ms")
    hands.uncover = lambda x, y: False
    p.card("")
    await asyncio.sleep(0.4)
    check((await click(640, 69))[0] == "pill", "after that the human can click the pill again")

    # the screen: a hypridle of our own with two seconds instead of five minutes
    conf = f"{RUN}/idle.conf"
    with open(conf, "w") as f:
        f.write(f"general {{\n ignore_dbus_inhibit = true\n ignore_systemd_inhibit = true\n inhibit_sleep = 0\n}}\nlistener {{\n timeout = 2\n on-timeout = date +%s.%N >> {IDLE}\n}}\n")
    if os.path.exists(IDLE):
        os.unlink(IDLE)
    p.hold(True)
    await asyncio.sleep(0.4)
    idle = subprocess.Popen(["hypridle", "-c", conf], stdin=subprocess.DEVNULL, stdout=open(f"{RUN}/idle.log", "w"), stderr=subprocess.STDOUT)
    await asyncio.sleep(3.5)
    check(idle.poll() is None and not os.path.exists(IDLE), "a conversation is on: the screen stays lit")
    p.hold(False)
    await asyncio.sleep(3.0)
    check(os.path.exists(IDLE), "the conversation is over: the screen goes dark as usual")
    idle.terminate()
    idle.wait(3)
    p.stop()


subprocess.run([f"{HERE}/browser.sh", "stop"])
subprocess.run([f"{HERE}/browser.sh", "start", f"file://{HERE}/click.html"])
try:
    asyncio.run(main())
finally:
    subprocess.run([f"{HERE}/browser.sh", "stop"])
print("result:", "all is well" if not bad else f"errors: {bad}")
raise SystemExit(bool(bad))
