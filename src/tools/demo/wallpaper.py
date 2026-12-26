"""Original VibeDive gradient for new demo recordings. No external image assets."""
import numpy as np
from PIL import Image


def make_wallpaper(path):
    width, height = 2560, 1440
    x = np.linspace(0, 1, width, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    blue = np.exp(-4 * (x - 0.12)**2 - 3 * (y - 0.08)**2)
    violet = np.exp(-5 * (x - 0.90)**2 - 3 * (y - 0.88)**2)
    rgb = np.empty((height, width, 3), dtype=np.uint8)
    for i, (base, a, b) in enumerate(((12, 17, 61), (13, 52, 20), (21, 79, 65))):
        rgb[:, :, i] = base + a * blue + b * violet
    Image.fromarray(rgb).save(path)
