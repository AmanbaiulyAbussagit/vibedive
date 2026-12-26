"""Shared by the tests with a mouse on the hidden desktop."""
import asyncio
import math
import time

from vibedive.act import Actor
from vibedive.ax import Ax
from vibedive.desk import Desk
from vibedive.names import Names


def until(fn, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if got := fn():
            return got
        time.sleep(0.02)
    return None


def line(hands, pts, step=0.008):
    hands.move(*pts[0])
    time.sleep(0.05)
    hands.button("left", True)
    for p in pts[1:]:
        hands.move(*p)
        time.sleep(step)
    hands.button("left", False)


def around(e, k=1.0):
    a, b = e.w / 2 + 8 * k, e.h / 2 + 8 * k
    return [(e.x + a * math.cos(t / 12 * math.pi), e.y + b * math.sin(t / 12 * math.pi)) for t in range(25)]


async def find(*labels):
    """The browser does not give its buttons right after the start."""
    ax = Ax()
    await ax.connect()
    a, end = Actor(Desk(browser=["/bin/true"]), ax, Names()), time.monotonic() + 10
    while None in (got := [(await a.locate(x))[0] for x in labels]) and time.monotonic() < end:
        await asyncio.sleep(0.3)
    return got
