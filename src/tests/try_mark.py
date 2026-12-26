"""Drawing from start to finish on the hidden desktop: right Ctrl → circle with a virtual mouse → a phrase → Claude acts with the screen.

    eval "$(tests/nest.sh env)"; .venv/bin/python tests/try_mark.py [FOLDER FOR PICTURES] [claude|live]
claude is a conversation with Claude instead of the pilot: does it see the picture; live is the same in a session open in a terminal. Each part takes about a minute, one at a time: there is one screen.
"""
import asyncio
import json
import os
import subprocess
import sys
import time

import hotkey
from e2e import Run, fresh_browser, heard, state, terminal
from hotkey import ALT, CTRL, SPACE, Hotkey
from try_common import around, find, line, until

from vibedive.desk import Desk, hj
from vibedive.sketch import SENT

RC, C, Z = 97, 46, 44
hotkey.MODS[RC] = 4
args = [a for a in sys.argv[1:] if a not in ("claude", "live")]
OUT, CLAUDE, LIVE, bad = args[0] if args else "", "claude" in sys.argv[1:], "live" in sys.argv[1:], 0


def check(ok, what):
    global bad
    bad += not ok
    print("✓" if ok else "✗", what, flush=True)
    return ok


def layers():
    """How many full-screen layers the pill has: that is the drawing."""
    return sum(x["namespace"] == "vibedive" and x["w"] >= 1280 for m in (hj("layers") or {}).values() for lv in m["levels"].values() for x in lv)


def shot(name):
    if OUT:
        os.makedirs(OUT, exist_ok=True)
        subprocess.run(["/usr/bin/grim", f"{OUT}/{name}.png"])


def phrase(r, text, pat, timeout=25):
    n, t = len(r.text()), time.monotonic()
    r.ctl("text " + text)
    m = r.wait(pat, timeout, n)
    print(f"  {time.monotonic() - t:.1f} s “{text}”")
    if not m:
        print("    " + "\n    ".join(r.text()[n:].splitlines()[-12:]))
    return m


sent = lambda: set(os.listdir(SENT)) if os.path.isdir(SENT) else set()  # noqa: E731
mine = sent()
fresh_browser()
hk = Hotkey("true")
r = Run()
hands = Desk(browser=["/bin/true"]).hands
try:
    assert r.wait("пилот готов", 25), r.text()[-800:]
    write, mama = asyncio.run(find("Написать", "Рецепт борща"))
    assert write and mama, "the browser did not give the buttons of the page"
    tap = lambda *c: hk.tap(*c)  # noqa: E731
    on = lambda: until(lambda: layers() == 1, 2)  # noqa: E731
    off = lambda: until(lambda: layers() == 0, 2)  # noqa: E731
    was = hj("activewindow")["address"]
    if LIVE:
        terminal()
        assert phrase(r, "продолжи эту сессию", "продолжаю сессию: открытую", 10)
        time.sleep(1.5)
        tap(RC); on()
        line(hands, [(200, 200), (500, 200), (500, 400), (200, 400), (200, 200)])
        m = phrase(r, "скажи одной фразой, каким цветом я обвёл", r"ответ Клода: .*|не вижу, чтобы|не получилось", 60)
        got = heard()
        check(any("Я обвёл" in x and "-clean.png" in x and "красный: обведено" in x for x in got), f"the session received: {got[-1][:300] if got else 'nothing'}")
        check(bool(m) and "расн" in m[0], m[0][:160] if m else "the session did not answer")
        shot("4-session")
    elif not CLAUDE:
        for name, keys in (("right Ctrl + C", (RC, C)), ("left Ctrl", (CTRL,)), ("left Ctrl + C", (CTRL, C))):
            tap(*keys)
            time.sleep(0.25)
            check(not layers(), f"{name} does not start drawing")
        hk.key(RC, True); time.sleep(0.5); hk.key(RC, False); time.sleep(0.25)
        check(not layers(), "a long hold does not start it")
        tap(RC); check(on(), "right Ctrl starts it")
        check((hj("activewindow") or {}).get("address") == was, "the active window is the same")
        tap(RC); check(off(), "the second press removes it")
        hk.key(ALT, True); hk.key(SPACE, True); tap(RC)
        check(on(), "also while Alt+Space is held")
        hk.key(SPACE, False); hk.key(ALT, False)
        tap(1); check(off(), "Escape removes it")
        check(r.p.poll() is None and "сплю" not in r.text(), "Escape did not put the assistant to sleep")

        tap(RC); on()
        line(hands, around(write))
        hk.tap(8)                                          # digit 7 is green
        hk.tap(4)                                          # 3 is an arrow
        line(hands, [(900, 600), (mama.x + mama.w / 2 + 6, mama.y)])
        time.sleep(0.2); shot("1-drawing")
        hk.key(CTRL, True); hk.tap(Z); hk.key(CTRL, False)
        time.sleep(0.2); shot("2-after-undo")
        check("compose" not in state()[1], "the mouse draws and does not click")
        r.say("Нажми сюда", "compose", 20)                 # by voice: the whole way from the microphone
        check(until(lambda: "compose" in state()[1]), f"pressed what was circled: {state()[1][:50]}")
        check(not layers(), "the drawing went away by itself")

        tap(RC); on()
        n = len(r.text())
        r.ctl("text что здесь написано")                   # first said it, then circled
        time.sleep(0.6); shot("3-waiting")
        line(hands, around(mama))
        m = r.wait(r"пилот: .*", 25, n)
        said = r.text()[n:]
        check("пометок: 1" in said, "waited for the mark")
        check(m is not None and r.wait("голос: начал", 5, n), "answered aloud")
    else:
        tap(RC); on()
        line(hands, around(mama))
        m = phrase(r, "Клод, скажи одной фразой, что я обвёл", r"ответ Клода: .*", 60)
        check(bool(m) and "орщ" in m[0], m[0][:160] if m else "Claude did not answer")
finally:
    r.ctl("quit") if r.p.poll() is None else None
    try:
        r.p.wait(6)
    except subprocess.TimeoutExpired:
        r.p.kill()
    hk.close()
    for f in sent() - mine:
        os.unlink(f"{SENT}/{f}")
    subprocess.run([f"{os.path.dirname(os.path.abspath(__file__))}/browser.sh", "stop"])
print("errors:", bad, json.dumps({"pictures": OUT}, ensure_ascii=False) if OUT else "")
sys.exit(bool(bad))
