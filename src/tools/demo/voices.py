# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "sherpa-onnx"]
# ///
"""The human voice for the video: reads the phrases of render.py with the Kokoro model (Apache 2.0).

    uv run tools/demo/voices.py FOLDER MODEL michael     # FOLDER/voice-michael.npz
MODEL is the unpacked kokoro-multi-lang-v1_0: github.com/k2-fsa/sherpa-onnx, release tts-models. There is no need to film again.
"""
import ast
import os
import sys

import numpy as np

# name: its number in the model, whether to use the British dictionary
VOICES = {"michael": (16, 0), "fenrir": (14, 0), "puck": (18, 0), "george": (26, 1), "fable": (25, 1), "heart": (3, 0), "bella": (2, 0), "emma": (21, 1)}
SPEED = 1.1                                                # the model swallows “Alikhan” as one word, so it reads “Ali Khan”


def phrases():
    """Every human phrase of the script: say(…) that is not marked as spoken by VibeDive."""
    tree = ast.parse(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "render.py"), encoding="utf-8").read())
    return [n.args[2].value for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "say" and len(n.args) < 6]


def engine(model, british):
    import sherpa_onnx as so
    return so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=so.OfflineTtsKokoroModelConfig(
        model=f"{model}/model.onnx", voices=f"{model}/voices.bin", tokens=f"{model}/tokens.txt", data_dir=f"{model}/espeak-ng-data",
        dict_dir=f"{model}/dict", lexicon=f"{model}/lexicon-{'gb' if british else 'us'}-en.txt"), num_threads=3)))


def read(tts, sid, words):
    a = tts.generate(words.replace("’", "'").replace("Alikhan", "Ali Khan") + "." * (words[-1] not in ".?!"), sid=sid, speed=SPEED)
    x = np.array(a.samples, np.float32)
    loud = np.where(np.abs(x) > 0.006)[0]                  # without silence at the edges: the length of the phrase is known exactly
    x = x[max(0, loud[0] - 240):loud[-1] + 960]
    n = np.arange(len(x) * 48000 // a.sample_rate)
    return np.interp(n * a.sample_rate / 48000, np.arange(len(x)), x).astype(np.float32)


if __name__ == "__main__":
    folder, model, name = sys.argv[1:4]
    sid, british = VOICES[name]
    tts = engine(model, british)
    np.savez(f"{folder}/voice-{name}.npz", **{w: read(tts, sid, w) for w in phrases()})
