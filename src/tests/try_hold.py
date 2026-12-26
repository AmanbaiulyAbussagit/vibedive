"""Is the end of a word lost when the key is released before, at and after the end of the phrase (no screen)."""
import asyncio
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from voice_file import synth  # noqa: E402

from vibedive.ears import BLOCK, RATE, Ears, Stt, make_vad  # noqa: E402

PHRASES = ["Закрой вкладку.", "Открой телеграм.", "Поставь на паузу.", "Найди рецепт борща.", "Сделай потише."]


class Cb:
    def __init__(self): self.final, self.ev = asyncio.get_running_loop().create_future(), []
    def on_start(self, u): pass
    def on_partial(self, u, t): self.ev.append("~" + t)
    def on_settled(self, u, t): self.ev.append(f"pause[{t}] tail {u.tail} blocks {len(u.audio)}/{u.text_len}"); return 600
    def on_final(self, u, t): self.final.done() or self.final.set_result((time.monotonic(), t))
    def on_level(self, v): pass
    def on_loud(self, floor): pass
    def on_resume(self, u): self.ev.append("voice again")
    def on_error(self, e): print(e)


async def one(stt, vad, path, off, verbose):
    x = np.fromfile(path, np.int16)
    rng = np.random.default_rng(1)
    pad = lambda s: np.zeros(int(s * RATE), np.int16)  # noqa: E731
    a = np.concatenate([pad(0.25), x, pad(1.2)])
    a = (a + rng.normal(0, 25, len(a))).astype(np.int16)
    end = 0.25 + len(x) / RATE
    cb = Cb()
    e = Ears(stt, cb)
    e.hold()
    t0, rel = time.monotonic(), None
    for i in range(len(a) // BLOCK):
        await asyncio.sleep(max(0, t0 + (i + 1) * BLOCK / RATE - time.monotonic()))
        if rel is None and time.monotonic() - t0 >= end + off:
            rel = time.monotonic()
            e.release()
        b = a[i * BLOCK:(i + 1) * BLOCK].astype(np.float32) / 32768
        e.feed(b, vad.is_speech(b), float(np.sqrt(np.mean(b * b))))
        if cb.final.done():
            break
    at, text = await asyncio.wait_for(cb.final, 3)
    want = "".join(c for c in os.environ["W"].lower() if c.isalpha())
    ok = "".join(c for c in text.lower() if c.isalpha()) == want
    print(f"{'✓' if ok else '✗'} released {off:+.2f} s → “{text}” in {(at - rel) * 1000:.0f} ms")
    if verbose and not ok:
        print("     " + " | ".join(cb.ev[-5:]))


async def main():
    stt, vad = Stt(4), make_vad()
    for p, w in zip(PHRASES, synth(PHRASES, f"{HERE}/wav")):
        os.environ["W"] = p
        for off in (-0.12, 0.0, 0.15):
            await one(stt, vad, w, off, True)


asyncio.run(main())
