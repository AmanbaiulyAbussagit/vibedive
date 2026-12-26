"""The pilot on the test mail: accuracy and speed. try_pilot.py model [picture] [phrase numbers]"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.act import Actor  # noqa: E402
from vibedive.ax import Ax  # noqa: E402
from vibedive.desk import Desk  # noqa: E402
from vibedive.names import Names  # noqa: E402
from vibedive.pilot import Pilot  # noqa: E402
from vibedive.task import Task  # noqa: E402

CASES = [("открой письмо от Каспи", "open Каспи Банк"), ("найди письма от мамы", "search="), ("создай новое письмо", "compose"),
         ("напиши Диме, что я опоздаю на десять минут, тема встреча", "SENT to="), ("сколько тут писем от банков", "say"),
         ("открой настройки почты", "settings"), ("удали черновик", "")]


class Ui:
    def __init__(self, yes=True): self.log, self.yes = [], yes
    def status(self, t): self.log.append("· " + t)
    def say(self, t): self.log.append("🔊 " + t)
    async def confirm(self, q): self.log.append(f"❓ {q} → {'да' if self.yes else 'нет'}"); return self.yes
    async def ask(self, q, **kw): self.log.append("❔ " + q); return "по почте dima@example.com"


async def main():
    model, image = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "auto"
    pick = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else range(len(CASES))
    desk, ax = Desk(browser=["/bin/true"]), Ax()
    await ax.connect()
    act = Actor(desk, ax, Names())
    w = desk.active()
    if w and w["title"] == "Brave Origin":                    # the start screen of a new profile
        e, s = await act.locate("использовать Origin бесплатно на Linux")
        print("start screen:", e and e.name, s)
        if e:
            await act._tap(e.x, e.y)
        await asyncio.sleep(2.5)
    p = Pilot(model)
    t = time.monotonic()
    await p.start()
    print(f"{model}: started and warmed up in {time.monotonic() - t:.1f} s")
    for i in pick:
        phrase, want = CASES[i]
        ui = Ui()
        t = time.monotonic()
        o = await Task(act, p, ui, image).run(phrase)
        dt = time.monotonic() - t
        await asyncio.sleep(0.25)
        title = (desk.active() or {}).get("title", "")
        ok = (want in title) if want not in ("say", "") else bool(o.said) if want == "say" else True
        print(f"{'✓' if ok else '✗'} “{phrase}”: first action {o.first_ms:.0f} ms, {dt:.1f} s in all, pictures {o.looks}, context {p.ctx}\n    {' | '.join(o.steps)}\n    {' '.join(ui.log)}\n    → {title[:110]} {o.note}")
    await p.stop()


asyncio.run(main())
