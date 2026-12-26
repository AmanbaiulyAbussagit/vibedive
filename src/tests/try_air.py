"""Real air: the laptop speakers say a phrase, the real microphone listens, VibeDive's hearing takes it apart.

    .venv/bin/python tests/try_air.py [--raw] [microphone level …]      # without a level: as the system has it now
The sound is not saved, and the original microphone level is restored. --raw turns echo cancellation off.
"""
import asyncio
import os
import re
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ.setdefault("VIBEDIVE_NAME", "vibedive-air")
from voice_file import synth  # noqa: E402

from vibedive.config import RUN  # noqa: E402
from vibedive.ears import Ears, Mic, Stt  # noqa: E402
from vibedive.echo import Echo  # noqa: E402
from vibedive.grammar import Grammar, hanging  # noqa: E402
from vibedive.names import Names  # noqa: E402

PHR = ["Открой браузер.", "Включи спокойную музыку.", "Создай новое письмо."]
sh = lambda *a: subprocess.run(a, capture_output=True, text=True).stdout.strip()  # noqa: E731
norm = lambda t: " ".join(re.findall(r"\w+", t.lower()))  # noqa: E731
SRC = "@DEFAULT_AUDIO_SOURCE@"


async def listen(stt, files, target, hold: bool) -> None:
    g, loop, q = Grammar(Names({})), asyncio.get_running_loop(), asyncio.Queue()

    class Cb:
        def __init__(self): self.new()
        def new(self): self.starts, self.parts, self.reads, self.fin, self.text = 0, [], 0, asyncio.Event(), None
        def on_start(self, u): self.starts += 1
        def on_resume(self, u): pass
        def on_partial(self, u, t): self.parts.append(t)
        def on_level(self, v): pass
        def on_error(self, e): print("error", e)
        def on_loud(self, floor): self.loud = getattr(self, "loud", 0) + 1
        def on_settled(self, u, t):
            self.reads += 1
            return 200 if g.parse(t).closed else 1300 if hanging(t) else 700
        def on_final(self, u, t): self.text, self.at = t, time.monotonic(); self.fin.set()
    cb = Cb()
    ears = Ears(stt, cb)
    stat = []
    mic = Mic(["pw-record", *(["--target", target] if target else []), "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--latency", "20ms",
               "-P", '{ node.name = "vibedive-air" }', "-"], loop, q)
    mic.start()

    async def pump():
        while (it := await q.get()) is not None:
            v = ears.u.voiced if ears.u else -1
            ears.feed(*it)
            stat.append((it[1], it[2], bool(ears.u and ears.u.voiced > v >= 0)))
    task = asyncio.create_task(pump())
    await asyncio.sleep(1.2)
    for p, f in zip(PHR, files):
        cb.new()
        stat.clear()
        if hold:
            ears.hold()
        pl = await asyncio.create_subprocess_exec("pw-play", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", f)
        await pl.wait()
        end = time.monotonic()
        if hold:
            ears.release()
        try:
            await asyncio.wait_for(cb.fin.wait(), 2.5)
            how = f"{'✓' if norm(cb.text or '') == norm(p) else '✗'} finished in {(cb.at - end) * 1000:4.0f} ms →  {cb.text!r}"
        except asyncio.TimeoutError:
            how = f"✗ the phrase did NOT end; starts {cb.starts}, on the screen {cb.parts[-1:] or 'nothing'}, read again {cb.reads} times"
        sp = [r for s, r, _ in stat if s]
        print(f"   {p!r:28} {how}   (speech blocks {len(sp)}/{len(stat)}, loudness {np.median(sp) if sp else 0:.3f}, noise {np.percentile([r for _, r, _ in stat], 10):.4f})")
        if "NOT" in how or "✗" in how or cb.at - end > 1.0:      # ▮ speech, ▯ the detector holds on, · silence; loudness in thousandths
            print("      " + " ".join(f"{'▮' if v else '▯' if s else '·'}{r * 1000:.0f}" for s, r, v in stat))
        ears.drop(); ears.held, ears.release_at = False, 0.0
        await asyncio.sleep(0.5)
    mic.stop()
    task.cancel()


async def main() -> None:
    raw, hold = "--raw" in sys.argv, "--hold" in sys.argv
    was = float(sh("wpctl", "get-volume", SRC).split()[1])
    files, stt, mod, echo = synth(PHR, f"{HERE}/wav"), Stt(), "", None
    os.makedirs(RUN, exist_ok=True)
    try:
        if not raw:                                        # the echo is subtracted from empty “speakers”: otherwise the phrase itself would be subtracted
            mod = sh("pactl", "load-module", "module-null-sink", "sink_name=vibedive_air_none", "rate=48000", "channels=1", "sink_properties=priority.session=1")
            echo = Echo("vibedive-air-mic", sink="vibedive_air_none")
            if not echo.start(3):
                raise SystemExit("echo cancellation did not start")
        for v in [float(a) for a in sys.argv[1:] if not a.startswith("--")] or [was]:
            subprocess.run(["wpctl", "set-volume", SRC, f"{v:.2f}"])
            await asyncio.sleep(0.4)
            print(f"microphone {v:.0%}, {'without echo cancellation' if raw else 'with echo cancellation'}{', holding the key' if hold else ''}")
            await listen(stt, files, "" if raw else "vibedive-air-mic", hold)
    finally:
        subprocess.run(["wpctl", "set-volume", SRC, f"{was:.2f}"])
        if echo:
            echo.stop()
        if re.fullmatch(r"\d+", mod):
            subprocess.run(["pactl", "unload-module", mod])
        print("the level is restored:", sh("wpctl", "get-volume", SRC))


asyncio.run(main())
