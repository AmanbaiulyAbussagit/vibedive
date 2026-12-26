"""A fake microphone: gives quiet noise in real time and “speaks” the files from the queue.

fake_mic.py PIPE, with lines in the pipe (FIFO): a path to a .pcm file (16 kHz, s16, mono). It logs when the speech ended.
"""
import os
import sys
import threading
import time

import numpy as np

N = 512
queue, lock, muted = [], threading.Lock(), [False]


def reader(path):
    while True:
        with open(path) as f:
            for line in f:
                if line.strip() in ("mute", "unmute"):      # the human muted the microphone with a button: sound flows, but it is silence
                    muted[0] = line.strip() == "mute"
                elif line.strip():
                    x = np.fromfile(line.strip(), np.int16)
                    with lock:
                        queue.append((line.strip(), x))


threading.Thread(target=reader, args=(sys.argv[1],), daemon=True).start()
rng = np.random.default_rng(0)
log = open(sys.argv[1] + ".log", "a", buffering=1)
cur, pos, name = None, 0, ""
t = time.monotonic()
while True:
    out = rng.normal(0, 25, N).astype(np.int16)
    if cur is None:
        with lock:
            if queue:
                name, cur = queue.pop(0)
                pos = 0
                log.write(f"start {time.monotonic():.3f} {name}\n")
    if cur is not None:
        part = cur[pos: pos + N]
        out[: len(part)] += part
        pos += N
    if muted[0]:
        out[:] = 0
    try:
        os.write(1, out.tobytes())
    except OSError:
        break
    if cur is not None and pos >= len(cur):
        log.write(f"end {time.monotonic():.3f} {name}\n")
        cur = None
    t += N / 16000
    time.sleep(max(0, t - time.monotonic()))
