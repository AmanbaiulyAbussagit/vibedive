"""A long story with pauses (about 40 s) in real time: how long the text takes after the last word and whether it is complete."""
import asyncio
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.ears import MS, Ears, Stt  # noqa: E402
from vibedive.ru import norm  # noqa: E402
from voice_file import synth  # noqa: E402

SAY = ["Клод, я хочу сделать нового бота для учёта расходов", "Он должен принимать сообщения, где я пишу сумму и на что потратил",
       "например, триста тенге на автобус или две тысячи на обед", "В конце недели пусть присылает сводку по категориям и сравнивает с прошлой неделей",
       "Ещё нужна кнопка, чтобы удалить последнюю запись", "Данные храни в облаке, чтобы работало без ноутбука", "Начни с плана, а код пока не пиши"]


async def main():
    parts = [np.fromfile(f, np.int16).astype(np.float32) / 32768 for f in synth(SAY, os.path.join(os.path.dirname(__file__), "wav"))]
    stt, loop, took, done = Stt(), asyncio.get_running_loop(), [], asyncio.Event()

    def timed(pcm):
        t = time.monotonic()
        r = stt(pcm)
        took.append((len(pcm) / 16000, time.monotonic() - t))
        return r

    class Cb:
        def __getattr__(self, n): return lambda *a: None
        def on_error(self, e): print("error", e)
        def on_settled(self, u, t): self.at = time.monotonic(); return 1500
        def on_final(self, u, t): self.text = t; done.set()
    cb = Cb()
    ears = Ears(timed, cb)
    gap = np.zeros(int(16000 * 0.75), np.float32)
    pcm = np.concatenate([x for p in parts for x in (p, gap)][:-1])
    pcm = np.pad(pcm, (0, -len(pcm) % 512))
    voice = np.concatenate([np.full(len(x), v) for p in parts for x, v in ((p, 1), (gap, 0))][:-1] + [np.zeros(600)])
    t0, n, last = loop.time(), len(pcm) // 512, 0
    for i in range(n + 300):
        b = pcm[i * 512:(i + 1) * 512] if i < n else np.zeros(512, np.float32)
        loud = i < n and voice[i * 512] > 0
        if i == n:
            last = time.monotonic()
        await asyncio.sleep(max(0, t0 + (i + 1) * MS / 1000 - loop.time()))
        ears.feed(b, loud, float(np.abs(b).max()), time.monotonic())
        if done.is_set():
            break
    await asyncio.wait_for(done.wait(), 10)
    a, b = norm(" ".join(SAY)).split(), norm(cb.text).split()
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (x != y)))
    big = max(took)
    print(f"speech {len(pcm) / 16000:.0f} s: text {(cb.at - last) * 1000:.0f} ms after the last word, wrong words {row[-1]} of {len(a)}; "
          f"recognitions {len(took)}, the longest {big[0]:.0f} s of sound in {big[1]:.2f} s\n{cb.text}")


asyncio.run(main())
