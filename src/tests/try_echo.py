"""Echo cancellation without sound: virtual “speakers” and a “room”. How much quieter the assistant's voice gets
and whether the human is heard when both are speaking."""
import os
import re
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ.setdefault("VIBEDIVE_NAME", "vibedive-test")
from voice_file import synth  # noqa: E402

from vibedive.config import RUN  # noqa: E402
from vibedive.ears import Stt  # noqa: E402
from vibedive.echo import Echo  # noqa: E402

os.makedirs(RUN, exist_ok=True)
sh = lambda *a: subprocess.run(a, capture_output=True, text=True).stdout.strip()  # noqa: E731
default = lambda: (sh("pactl", "get-default-sink"), sh("pactl", "get-default-source"))  # noqa: E731
before, mods, procs = default(), [], []
try:
    for n in ("vibedive_t_spk", "vibedive_t_room"):
        mods.append(sh("pactl", "load-module", "module-null-sink", f"sink_name={n}", "rate=48000", "channels=1", "sink_properties=priority.session=1"))
    procs.append(subprocess.Popen(["pw-loopback", "--delay", "0.03", "-C", "vibedive_t_spk", "-P", "vibedive_t_room",
                                   "--capture-props", "stream.capture.sink=true node.name=vibedive_t_air", "--playback-props", "node.name=vibedive_t_air_out"]))
    time.sleep(0.5)
    e = Echo("vibedive-t-mic", source="vibedive_t_room", sink="vibedive_t_spk")
    e.capture_sink = True
    t = time.monotonic()
    print("echo module:", "works" if e.start(3) else "did NOT start", f"{time.monotonic() - t:.2f} s")
    if not e.alive:
        print(open(f"{RUN}/echo.log").read()[-1500:])
        raise SystemExit
    time.sleep(0.5)
    me = synth(["Расскажу подробно, как устроен вулкан. Глубоко под землёй порода плавится и превращается в магму, она поднимается вверх и собирается в очаге."], f"{HERE}/wav", "irina")[0]
    man = synth(["Открой телеграм и сделай потише."], f"{HERE}/wav", "dmitri")[0]
    rec = {}
    for name, target, extra in (("raw", "vibedive_t_room", ["-P", "stream.capture.sink=true"]), ("clean", "vibedive-t-mic", [])):
        f = open(f"/tmp/claude-1000/{name}.pcm", "wb")
        rec[name] = f.name
        procs.append(subprocess.Popen(["pw-record", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--target", target, *extra, "-"], stdout=f))
    time.sleep(0.4)
    t0 = time.monotonic()
    play = lambda f, to: subprocess.Popen(["pw-play", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--target", to, f])  # noqa: E731
    procs.append(play(me, "vibedive_t_spk"))
    time.sleep(5.0)
    procs.append(play(man, "vibedive_t_room"))         # the human speaks over the assistant
    time.sleep(4.2)
    for p in procs[1:]:
        p.terminate()
    time.sleep(0.2)
    x = {k: np.fromfile(v, np.int16).astype(np.float32) / 32768 for k, v in rec.items()}
    print("recorded, s:", {k: round(len(v) / 16000, 1) for k, v in x.items()})
    lev = lambda a: 20 * np.log10(np.sqrt(np.mean(a * a)) + 1e-7)  # noqa: E731
    for a, b in ((0.6, 1.6), (1.6, 3.0), (3.0, 5.2)):
        r, c = lev(x["raw"][int(a * 16000):int(b * 16000)]), lev(x["clean"][int(a * 16000):int(b * 16000)])
        print(f"  only the assistant, {a}–{b} s: {r:.0f} dB before, {c:.0f} dB after, quieter by {r - c:.0f} dB")
    stt = Stt(4)
    print("  the assistant alone, not cleaned:", repr(stt(x["raw"][16000:int(5.2 * 16000)])[:90]))
    print("  the assistant alone, cleaned:    ", repr(stt(x["clean"][16000:int(5.2 * 16000)])[:90]))
    print("  both speaking, not cleaned:      ", repr(stt(x["raw"][int(5.2 * 16000):])[:90]))
    print("  both speaking, cleaned:          ", repr(stt(x["clean"][int(5.2 * 16000):])[:90]))
finally:
    for p in procs:
        p.poll() is None and p.terminate()
    if "e" in dir():
        e.stop()
    for m in reversed(mods):
        if re.fullmatch(r"\d+", m):
            subprocess.run(["pactl", "unload-module", m])
    print("the default devices did not change:", default() == before)
