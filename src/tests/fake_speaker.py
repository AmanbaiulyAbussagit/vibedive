"""A fake speaker: takes sound in real time and writes it to a file (in silence, at night)."""
import sys
import time

out, rate, t = open(sys.argv[1], "ab"), int(sys.argv[2]), None
while b := sys.stdin.buffer.read1(4096):
    t = t or time.monotonic()
    out.write(b)
    out.flush()
    t += len(b) / 2 / rate
    time.sleep(max(0, t - time.monotonic()))
