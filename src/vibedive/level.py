"""The microphone level.

By default the system sets 100%, and that is up to +60 dB of gain: the background roars, speech hits the ceiling
and cannot be told from silence. Here the background is measured and an ordinary level is found.
Only the standard library: the installer uses this module too.
"""

from __future__ import annotations

import array
import json
import math
import os
import subprocess

SRC = "@DEFAULT_AUDIO_SOURCE@"
LOUD, GOOD = 0.02, 0.005            # the background without the rumble: overloaded / ordinary
LOW = 0.25                          # do not turn it down below this: a noisy room is no reason to go deaf
NOTE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "vibedive", "mic.json")


def _wpctl(*argv: str) -> str:
    try:
        return subprocess.run(["wpctl", *argv], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def volume() -> tuple[float, bool]:
    """The level (0…1) and whether the microphone is muted. Level -1: could not find out."""
    w = _wpctl("get-volume", SRC).split()
    try:
        return float(w[1]), "[MUTED]" in w
    except (IndexError, ValueError):
        return -1.0, False


def playing() -> bool:
    """Are the speakers playing: then the loud background is music and not an overload."""
    try:
        return "RUNNING" in subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def fit(v: float, floor: float) -> float:
    """What the level should be for the background to become ordinary. The gain grows as the cube of the level."""
    return round(min(v, max(LOW, v * (GOOD / floor) ** (1 / 3))), 2) if floor > 0 else v


def lower(floor: float) -> tuple[float, float]:
    """Turn the microphone down to suit the measured background. Returns the level before and after; the original one is remembered for vibedive uninstall."""
    v, _ = volume()
    new = fit(v, floor)
    if v < 0 or v - new < 0.03 or v <= 0.5 and (floor < 2 * LOUD or playing()):      # the level is ordinary, the room itself is noisy
        return v, v
    _wpctl("set-volume", SRC, f"{new:.2f}")
    try:
        was = json.load(open(NOTE)).get("was", v)
    except (OSError, ValueError):
        was = v
    try:
        os.makedirs(os.path.dirname(NOTE), exist_ok=True)
        with open(NOTE, "w") as f:
            json.dump({"was": was, "set": new}, f)
    except OSError:
        pass
    return v, new


def restore() -> float | None:
    """Bring back the original level if nobody has changed it since VibeDive did."""
    try:
        n = json.load(open(NOTE))
        os.unlink(NOTE)
    except (OSError, ValueError):
        return None
    if abs(volume()[0] - n["set"]) > 0.02:
        return None
    _wpctl("set-volume", SRC, f"{n['was']:.2f}")
    return n["was"]


def measure(sec: float = 0.8) -> float | None:
    """The background of the microphone now: listen for less than a second and forget it at once. None: there is no sound."""
    n = int(16000 * sec) * 2
    p = None
    try:
        p = subprocess.Popen(["pw-record", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "-P", '{ node.name = "vibedive-check" }', "-"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        raw = b""
        while len(raw) < n and (c := p.stdout.read(n - len(raw))):
            raw += c
    except OSError:
        return None
    finally:
        if p:
            p.kill()
            p.wait()
    x = array.array("h", raw[: len(raw) // 2 * 2])[1600:]
    if len(x) < 3200:
        return None
    k, s, y = 80, sum(x[:80]), []                          # minus a moving average over 5 ms: the rumble below ~100 Hz does not count
    for i in range(k, len(x)):
        s += x[i] - x[i - k]
        y.append(x[i - k // 2] - s / k)
    b = sorted(math.sqrt(sum(v * v for v in y[i:i + 512]) / 512) for i in range(0, len(y) - 512, 512))
    return b[len(b) // 5] / 32768
