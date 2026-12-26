"""The music of the video: calm, all of it synthesized here, no recordings by others. 111 beats per minute."""
import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
BEAT = 0.54
BAR = 4 * BEAT
CHORDS = ((53, 57, 60, 64, 67), (55, 59, 62, 64, 69), (52, 55, 59, 62, 67), (57, 60, 64, 67, 71))      # Fmaj9 G6 Em7 Am9
ROOTS = (41, 43, 40, 45)
rng = np.random.default_rng(7)


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def axis(sec):
    return np.arange(int(sec * SR)) / SR


def band(x, lo=None, hi=None, order=2):
    kind, f = ("bandpass", (lo, hi)) if lo and hi else ("highpass", lo) if lo else ("lowpass", hi)
    return sosfilt(butter(order, f, kind, fs=SR, output="sos"), x, axis=0)


class Track:
    def __init__(self, total):
        self.n = int(total * SR)
        self.x = np.zeros((self.n, 2), np.float32)

    def add(self, at, y, gain=1.0, pan=0.0):
        i = int(at * SR)
        y = y[:max(0, self.n - i)]
        if y.ndim == 1:
            y = np.stack([y * min(1, 1 - pan), y * min(1, 1 + pan)], 1)
        self.x[i:i + len(y)] += (y * gain).astype(np.float32)


def kick():
    t = axis(0.3)
    f = 48 + 70 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 11) * np.minimum(1, t / 0.003)


def tick():
    t = axis(0.05)
    return band(rng.uniform(-1, 1, len(t)), 6500) * np.exp(-t * 85)


def bell(note):
    """A soft note, like an electric piano."""
    t, f = axis(1.5), hz(note)
    return (np.sin(2 * np.pi * f * t + 1.1 * np.exp(-t * 7) * np.sin(2 * np.pi * f * 2 * t)) + 0.25 * np.sin(4 * np.pi * f * t) * np.exp(-t * 5)) * np.exp(-t * 3.4) * np.minimum(1, t / 0.006) * np.clip((1.5 - t) / 0.2, 0, 1)


def pad(chord, sec):
    t = axis(sec)
    out = np.zeros((len(t), 2))
    for j, n in enumerate(chord):
        for side, det in ((0, 0.9975), (1, 1.0025)):
            for h, g in ((1, 1.0), (2, 0.35), (3, 0.16)):
                out[:, side] += g * np.sin(2 * np.pi * hz(n) * det * h * t + j * 1.3 + h)
    return out * (np.minimum(1, t / 0.7) * np.clip((sec - t) / 0.9, 0, 1))[:, None] / len(chord)


def song(total, drums, words=()):
    """drums: (from, to), when the soft rhythm plays; words: the starts of phrases, because a hit at that moment turns “Make” into “Bake”."""
    x = Track(total)
    k, h, notes = kick(), tick(), {}
    for bar in range(int(total // BAR) + 1):
        t, chord, root = bar * BAR, CHORDS[bar % 4], ROOTS[bar % 4]
        x.add(t, pad(chord, BAR + 0.9), 0.16)
        s = axis(BAR)
        x.add(t, np.sin(2 * np.pi * hz(root) * s) * np.minimum(1, s / 0.05) * np.clip((BAR - s) / 0.15, 0, 1), 0.13)
        for i, step in enumerate((0, 2, 4, 1, 3, 2, 4, 3)):
            n = chord[step] + 12
            notes.setdefault(n, bell(n))
            for j, g in enumerate((0.085, 0.03, 0.013)):
                x.add(t + i * BEAT / 2 + j * BEAT * 0.75, notes[n], g * (1.15 if i == 0 else 1), (-0.45, 0.5, -0.6)[(i + j) % 3])
        for q in range(8):
            at = t + q * BEAT / 2
            if drums[0] <= at < drums[1] and not any(-0.25 < at - w < 0.2 for w in words):
                if q in (0, 4):
                    x.add(at, k, 0.3)
                if q % 2:
                    x.add(at, h, 0.05, 0.2)
    at = np.arange(x.n) / SR
    return x.x * (np.minimum(1, at / 1.2) * np.clip((total - at) / 3.0, 0, 1))[:, None].astype(np.float32)
