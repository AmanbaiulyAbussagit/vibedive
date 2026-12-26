"""Read phrases aloud with a Piper voice at 16 kHz (for tests without a microphone): voice_file.py folder “phrase”…"""
import hashlib
import os
import sys
from functools import lru_cache

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.ears import RATE  # noqa: E402
from vibedive.lang import RU  # noqa: E402
from vibedive.voice import voice_file  # noqa: E402

DEFAULT = "irina" if RU else "kristin"


@lru_cache
def _voice(name):
    import sherpa_onnx as so
    f = voice_file(name)
    d = os.path.dirname(f)
    return so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(vits=so.OfflineTtsVitsModelConfig(
        model=f, tokens=f"{d}/tokens.txt", data_dir=f"{d}/espeak-ng-data"), num_threads=2)))


def tts(phrase, voice=DEFAULT, speed=1.05):
    a = _voice(voice).generate(phrase, sid=0, speed=speed)
    x = np.array(a.samples, dtype=np.float32)
    n = int(len(x) * RATE / a.sample_rate)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    e = np.where(np.abs(y) > 0.004)[0]                     # without silence at the edges: the end of the speech is known exactly
    y = y[max(0, e[0] - 480): e[-1] + 1]
    return np.clip(y * 0.5 / np.abs(y).max(), -1, 1).astype(np.float32)


def synth(phrases, out_dir, voice=DEFAULT, speed=1.05):
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for p in phrases:
        path = os.path.join(out_dir, hashlib.md5(f"{voice}{speed}{p}".encode()).hexdigest()[:10] + ".pcm")
        paths.append(path)
        if not os.path.exists(path):
            (tts(p, voice, speed) * 32767).astype(np.int16).tofile(path)
    return paths


if __name__ == "__main__":
    print("\n".join(synth(sys.argv[2:], sys.argv[1])))
