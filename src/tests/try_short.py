"""The main short words: different voices, speed, loudness and noise. Every one of them must be understood correctly."""
import os
import sys
import time
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from voice_file import tts  # noqa: E402

from vibedive.ears import Stt  # noqa: E402
from vibedive.grammar import Grammar, is_stop, yesno  # noqa: E402
from vibedive.names import Names  # noqa: E402
from vibedive.ru import norm  # noqa: E402

g, stt, rng = Grammar(Names({})), Stt(4), np.random.default_rng(1)


def does(text):
    p = g.parse(text)
    return p.cmds[0].a.get("do") if p.cmds and p.cmds[0].op == "ctl" and not p.rest else None


stops = lambda t: is_stop(t, busy=True)  # noqa: E731     the assistant is speaking or working at that time
WANT = {"Стоп": stops, "Хватит": stops, "Стой": stops, "Остановись": stops, "Замолчи": stops, "Всё, стоп": stops, "Отмена": lambda t: does(t) == "stop" and yesno(t) is False,
        "Да": lambda t: yesno(t) is True, "Нет": lambda t: yesno(t) is False, "Не надо": lambda t: yesno(t) is False, "Не слушай": lambda t: does(t) == "sleep"}
t0, total, wrong = time.monotonic(), 0, 0
for word, ok in WANT.items():
    bad = Counter()
    for voice in ("irina", "dmitri"):
        for speed in (0.9, 1.05, 1.25):
            pcm = tts(word + ".", voice, speed)
            for gain, noise in ((1.0, 0.0008), (0.25, 0.0008), (0.6, 0.006)):
                x = np.concatenate([np.zeros(4800, np.float32), pcm * gain, np.zeros(4800, np.float32)])
                text = stt(x + rng.normal(0, noise, len(x)).astype(np.float32))
                total += 1
                if not ok(text):
                    bad[f"{text!r}→{norm(text)!r}"] += 1
    wrong += sum(bad.values())
    print("✓" if not bad else "✗", word, dict(bad) if bad else "", flush=True)
print(f"right: {total - wrong} of {total}, {time.monotonic() - t0:.0f} s")
