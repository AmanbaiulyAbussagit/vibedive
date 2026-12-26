"""Typing and shortcuts in the real Brave: did everything reach the page."""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.ax import Ax  # noqa: E402
from vibedive.desk import Desk  # noqa: E402


async def main():
    d, ax = Desk(), Ax()
    h = d.hands
    await ax.connect()
    e, _ = await ax.find("поле", d.active())
    h.move(e.x, e.y)
    h.click()
    time.sleep(0.2)
    bad = 0

    def title():
        time.sleep(0.2)
        t = d.active()["title"].rsplit(" – Brave", 1)[0]
        return (t.split("|") + ["", ""])[1:] if t.count("|") < 3 else [t.split("|", 1)[1].rsplit("|", 1)[0], t.rsplit("|", 1)[1]]
    for s in ("Мама", "Привет, Дима! Я опоздаю на 10 минут — ок? «Ёлка» №5 жүр", "Hello World_{}[]<>:;\"'\\@#$%^&*()",
              "The quick brown fox JUMPS 0123456789, съешь ещё этих мягких французских булок, да выпей чаю. ЭЮЯ"):
        h.key(["ctrl", "a"])
        h.key(["BackSpace"])
        t = time.perf_counter()
        h.type(s)
        dt = (time.perf_counter() - t) * 1000
        got = title()[0]
        bad += got != s
        print("✓" if got == s else "✗", f"{dt:.0f} ms", repr(s), "" if got == s else f"→ {got!r}")
    h.key(["ctrl", "a"])
    h.type("раз два")
    for keys in (["ctrl", "a"], ["ctrl", "c"], ["End"], ["ctrl", "v"], ["shift", "Return"], ["ctrl", "BackSpace"], ["Left"], ["alt", "x"]):
        h.key(keys)
        r = title()
        print("  ", "+".join(keys), "→", repr(r[0]), "|", r[1])
    h.key(["BackSpace"], 5)
    print("   5×BackSpace →", repr(title()[0]))
    sys.exit(bad)


asyncio.run(main())
