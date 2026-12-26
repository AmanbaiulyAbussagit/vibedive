"""“Открой Клод Дев” and “Открой сессию …” with the real kitty and Claude Code; phrases as text, without a voice and a browser (about 400 MB).

    tests/nest.sh start; eval "$(tests/nest.sh env)"; .venv/bin/python tests/try_open.py; tests/nest.sh stop
Spends one short reply of the subscription. It removes the test conversation afterwards. Pictures go to the folder VIBEDIVE_SHOTS."""
import asyncio
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fakes import Fake  # noqa: E402

from vibedive import sessions  # noqa: E402
from vibedive.desk import Desk, hj  # noqa: E402

DEV = f"{sessions.ROOT}/dev"
assert os.environ.get("WAYLAND_DISPLAY") != "wayland-1", "only on the hidden desktop"


def shot(name: str) -> None:
    if d := os.environ.get("VIBEDIVE_SHOTS"):
        subprocess.run(["/usr/bin/grim", "-o", "TEST", f"{d}/{name}.png"])


def close() -> None:
    for w in hj("clients") or []:
        os.kill(w["pid"], signal.SIGTERM)


async def until(title: str, fn, limit: float) -> None:
    t = time.monotonic()
    while not (got := fn()) and time.monotonic() - t < limit:
        await asyncio.sleep(0.1)
    print("✓" if got else "✗", f"{time.monotonic() - t:4.1f} s  {title}", flush=True)


async def say(d: Fake, words: str) -> None:
    """Wait for the connection: the session itself then goes on working in the background."""
    d.voice.log.clear()
    t, d.speech_end = time.monotonic(), time.monotonic()
    d.phrase(words)
    await asyncio.sleep(0.1)
    while (d.job or d.queue) and time.monotonic() - t < 25:
        await asyncio.sleep(0.05)
    print(f"{time.monotonic() - t:6.1f} s  “{words}” → {d.said} | pill: {d.panel.state_now.get('mode')}", flush=True)


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Fake(pathlib.Path(tmp))
        d.desk = d.actor.desk = Desk()
        d.live.desk, d.panel.state = d.desk, lambda **kw: d.panel.state_now.update(kw)
        sid = ""
        try:
            await say(d, "Открой СлодДeв")
            shot("open-new")
            s = d.live.s
            assert s and d.dialog is d.live, "did not connect"
            print("✓" if s.cwd == DEV else "✗", "folder:", s.cwd)
            await d.to_claude("Ответь одним словом: арбуз")
            sid = s.id
            await until("the request arrived", lambda: (p := sessions.transcript(sid)) and "арбуз" in open(p, encoding="utf-8").read(), 15)
            await until("it answered", lambda: not d.live.turn and d.live.last_text, 40)
            await until("the name appeared", lambda: (x := sessions.by_id(sid)) and '"aiTitle"' in open(x.path, encoding="utf-8").read(), 15)
            title = sessions.by_id(sid).title
            d.claude_off()
            close()
            await until("the window is closed", lambda: not hj("clients") and not any(x.id == sid for x in sessions.opened()), 10)
            await say(d, f"Открой сессию {title}")
            await asyncio.sleep(1.5)
            shot("open-old")
            print("✓" if d.dialog is d.live and d.live.session == sid else "✗", "the same session:", title)
        finally:
            await d.live.close()
            close()
            await asyncio.sleep(1.5)
            if sid and (p := sessions.transcript(sid)):
                os.unlink(p)


asyncio.run(main())
