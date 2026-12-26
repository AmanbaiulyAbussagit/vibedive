"""Do clicks by label hit: the page and the browser's own interface, and how fast the search is."""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.act import Actor  # noqa: E402
from vibedive.ax import Ax  # noqa: E402
from vibedive.desk import Desk  # noqa: E402
from vibedive.grammar import Grammar  # noqa: E402
from vibedive.names import Names  # noqa: E402


async def main():
    n = Names()
    g, d, ax = Grammar(n), Desk(browser=["/bin/true"]), Ax()
    await ax.connect()
    a, bad = Actor(d, ax, n), 0
    for s, want in [("нажми написать", "compose"), ("нажми на настройки", "settings"), ("открой письмо от Каспи", "open Каспи Банк"),
                    ("нажми рецепт борща", "open Мама"), ("открой Айгерим", "open Айгерим"), ("нажми удалить черновик", "discard"),
                    ("кликни по полю поиск в почте", ""), ("напечатай банк", "search=банк"), ("новая вкладка", "Новая вкладка"), ("закрой вкладку", "search=банк")]:
        c = g.parse(s).cmds[0]
        t = time.perf_counter()
        r = await a.run(c)
        dt = (time.perf_counter() - t) * 1000
        await asyncio.sleep(0.35)
        title = d.active()["title"]
        ok = r.ok and want in title
        bad += not ok
        print("✓" if ok else "✗", f"{s:32} {dt:4.0f} ms →  {title[:60]} {r.note}")
    sys.exit(bad)


asyncio.run(main())
