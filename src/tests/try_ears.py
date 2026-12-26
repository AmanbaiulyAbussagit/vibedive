"""Measuring the hearing: from the end of speech to the finished text and to the decision “the phrase is over”."""
import asyncio
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.ears import Ears, Mic, Stt  # noqa: E402
from vibedive.grammar import Grammar, hanging  # noqa: E402
from vibedive.names import Names  # noqa: E402
from voice_file import synth  # noqa: E402

PHR = ["открой браузер", "громче", "закрой вкладку", "найди в ютубе музыку для работы", "открой калькулятор и сделай потише",
       "напиши привет, я скоро буду", "клод, давай сделаем нового бота"]


async def main():
    d = tempfile.mkdtemp()
    fifo = d + "/mic"
    os.mkfifo(fifo)
    files = synth(PHR, os.path.join(os.path.dirname(__file__), "wav"))
    g, stt = Grammar(Names()), Stt()
    loop, q, done = asyncio.get_running_loop(), asyncio.Queue(), asyncio.Event()

    class Cb:
        t_part = 0
        def on_start(self, u): self.parts = []
        def on_resume(self, u): self.parts.append("(again)")
        def on_partial(self, u, t): self.parts.append(t)
        def on_level(self, v): pass
        def on_loud(self, floor): pass
        def on_error(self, e): print("error", e)
        def on_settled(self, u, t):
            self.at = time.monotonic()
            p = g.parse(t)
            return 200 if p.closed else 1300 if hanging(t) else 600
        def on_final(self, u, t):
            self.fin, self.text = time.monotonic(), t
            done.set()
    cb = Cb()
    ears = Ears(stt, cb)
    mic = Mic([sys.executable, os.path.join(os.path.dirname(__file__), "fake_mic.py"), fifo], loop, q)
    mic.start()

    async def pump():
        while (it := await q.get()) is not None:
            ears.feed(*it)
    asyncio.create_task(pump())
    await asyncio.sleep(1.5)
    for p, f in zip(PHR, files):
        done.clear()
        await loop.run_in_executor(None, lambda: open(fifo, "w").write(f + "\n"))
        await asyncio.wait_for(done.wait(), 12)
        end = float(open(fifo + ".log").read().strip().split("\n")[-1].split()[1])
        print(f"{p!r:45} → {cb.text!r}\n    text {(cb.at - end) * 1000:4.0f} ms after the speech ended, decision in {(cb.fin - end) * 1000:4.0f} ms; on the way: {cb.parts[-3:]}")
        await asyncio.sleep(0.4)
    mic.stop()


asyncio.run(main())
