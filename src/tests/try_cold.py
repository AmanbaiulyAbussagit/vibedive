"""A cold start with Alt+Space: is the first word lost when you speak at once. The real thing: speakers and a microphone.

    eval "$(tests/nest.sh env)"; .venv/bin/python tests/try_cold.py [pause between the press and the speech, s …]
"""
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
from voice_file import synth  # noqa: E402

NAME, STATE = "vibedive-test", "/tmp/claude-1000/vibedive-test-state"
PH = ["Открой калькулятор.", "Создай новое письмо."]
norm = lambda t: " ".join(re.findall(r"\w+", t.lower()))  # noqa: E731
files = synth(PH, f"{HERE}/wav")
shutil.rmtree(STATE, ignore_errors=True)
os.makedirs(f"{STATE}/{NAME}")
with open(f"{STATE}/config.toml", "w") as f:
    f.write("[listen]\necho_cancel = false\n[gemini]\nenabled = false\n")
env = {**os.environ, "VIBEDIVE_NAME": NAME, "XDG_STATE_HOME": STATE, "VIBEDIVE_CONFIG": f"{STATE}/config.toml", "VIBEDIVE_DEBUG": "1", "VIBEDIVE_BROWSER": f"{HERE}/browser-open.sh",
       "VIBEDIVE_SPEAKER_CMD": f"{sys.executable} {HERE}/fake_speaker.py {STATE}/voice.pcm {{rate}}"}
vibedive = lambda *a: subprocess.run([f"{ROOT}/bin/vibedive", *a], env=env, capture_output=True, text=True).stdout.strip()  # noqa: E731
log = f"{STATE}/{NAME}/vibedive.log"
text = lambda: open(log, encoding="utf-8").read() if os.path.exists(log) else ""  # noqa: E731
good = total = 0
for gap in [float(a) for a in sys.argv[1:]] or [0.0, 0.15, 0.3]:
    for p, f in zip(PH, files):
        n = len(text())
        t = time.monotonic()
        vibedive("press")
        time.sleep(max(0, gap - (time.monotonic() - t)))
        subprocess.run(["pw-play", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", f])
        end = time.monotonic()
        vibedive("release")
        while not (m := re.search(r"фраза: (.*)|не расслышала", text()[n:])) and time.monotonic() - end < 6:
            time.sleep(0.01)
        took, got = time.monotonic() - end, (m and (m[1] or "не расслышала")) or "nothing"
        on = re.search(r"микрофон включён через ([\d.]+)", text()[n:])
        ok = norm(got) == norm(p)
        good, total = good + ok, total + 1
        print(f"{'✓' if ok else '✗'} speech {gap:.2f} s after the press: {p!r} → {got!r}, in {took * 1000:.0f} ms; microphone from {on and on[1]} s", flush=True)
        time.sleep(0.4)
        vibedive("quit")
        for _ in range(60):
            if vibedive("status") == "не запущен":
                break
            time.sleep(0.1)
print(f"right: {good} of {total}")
