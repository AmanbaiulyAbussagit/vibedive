# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow", "scipy", "opencv-python-headless"]
# ///
"""The README video, part 2: the final cut of what record.py filmed.

    uv run tools/demo/render.py FOLDER              # demo.mp4 (1920×1080, with sound) and demo.gif
    uv run tools/demo/render.py FOLDER at 9.5 21    # single frames: at-009.50.png …
    uv run tools/demo/render.py FOLDER plan         # the schedule: what is shown and when
The human voice is FOLDER/voice-NAME.npz made by voices.py; the name is VOICE below or the variable DEMO_VOICE. Drawn in 2560×1440, encoded in 1080p.
The look is calm: the screen stands straight in a frame, with smooth zooms inside it and captions under it.
This is not a one-to-one recording: the waiting is cut out. The whole script is in SCENES, and the timing works itself out.
"""
import glob
import hashlib
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS, SW, SH, SR = 2560, 1440, 60, 2560, 1440, 48000
CW, CH, CX, CY = 2080, 1170, 240, 64                       # the frame with the screen
TEMPO = 1.12                                               # VibeDive's voice is a little livelier, at the same pitch
VOICE = os.environ.get("DEMO_VOICE", "fenrir")
TALK = dict(np.load(f"{os.path.abspath(sys.argv[1])}/voice-{VOICE}.npz"))
PACE, LEAD, TAIL = 0.72, 0.12, 0.16                       # how long things are shown, the pause before and after a phrase
INTRO, OUTRO, TITLE, FADE, MOVE = 2.6, 4.2, 1.6, 0.3, 0.8  # intro, ending, scene title, fade in, camera move
WHITE, SOFT, DIM = (245, 245, 247), (196, 189, 255), (160, 160, 166)      # human, VibeDive, small text
cv2.setNumThreads(2)


# ── the script ───────────────────────────────────────────────────────────────
def show(a, b, long, cam=None):
    """Show the footage from a to b in long seconds; cam is the center and the zoom (the screen is 1280×720)."""
    return {"src": (a, b), "long": long * PACE, "cam": cam}


def say(a, b, words, src, cam=None, who=0):
    """A phrase: a, b is where it is in the recorded sound, src is what is on the screen meanwhile. who: 0 is the human, 1 is VibeDive."""
    talk = (b - a) / TEMPO if who else len(TALK[words]) / SR
    return {"src": src, "long": LEAD + talk + TAIL, "cam": cam, "voice": (a, b), "words": words, "who": who, "talk": talk}


BLUE, ROSE, AMBER, TEAL, VIOLET = (0.16, 0.24, 0.50), (0.42, 0.17, 0.27), (0.46, 0.26, 0.12), (0.10, 0.32, 0.37), (0.30, 0.20, 0.52)
ALL = (640, 360, 1.0)
SCENES = [
    ("panel", "Point at it.", "Circle something and say what to change.", ROSE, [
        show(1.4, 3.6, 2.0, (900, 226, 1.6)),
        say(3.74, 6.18, "Claude, hide this when there’s nothing new", (3.6, 6.5)),
        show(10.0, 10.9, 0.9),
        show(12.7, 14.4, 1.8)]),
    ("menus", "", "", ROSE, [
        show(1.5, 5.05, 2.5, (640, 335, 1.45)),
        say(5.14, 7.32, "Claude, delete everything I marked", (5.05, 7.6)),
        show(12.4, 13.3, 0.9),
        show(15.2, 17.0, 1.9)]),
    ("photo", "Create with it.", "It works in the apps you already use.", AMBER, [
        say(1.30, 2.62, "Open PhotoCraft", (0.9, 1.7), ALL),
        show(3.72, 5.2, 1.4),
        say(5.48, 7.18, "Create a new project", (5.3, 7.2)),
        show(8.2, 9.0, 0.8),
        show(9.04, 10.4, 1.2),
        show(11.93, 12.5, 0.7),
        say(12.68, 14.04, "Now put a rectangle there", (12.5, 14.2), (530, 386, 1.22)),
        show(19.45, 20.8, 1.7),
        say(23.18, 24.30, "Make it orange", (22.9, 24.6)),
        show(29.5, 30.6, 1.0),
        show(33.5, 34.4, 0.8),
        show(37.78, 39.4, 2.0, (500, 385, 1.45))]),
    ("chain", "Say which one.", "It sees the screen, so “that one” is enough.", TEAL, [
        say(1.40, 3.28, "Find my chat with Alikhan", (0.7, 3.0), (458, 258, 1.4)),
        show(6.32, 7.1, 1.2),
        say(7.14, 9.14, "That one, the first that came up", (7.1, 9.4)),
        show(12.1, 13.6, 1.6),
        say(13.84, 15.48, "Download both files", (13.6, 15.7)),
        show(18.15, 19.4, 1.8)]),
    ("chain", "Hand over the big jobs.", "Claude Code does the work. You just talk.", VIOLET, [
        say(26.94, 29.88, "Turn these files into an interactive lesson", (26.9, 30.4), (442, 262, 1.45)),
        show(32.0, 33.0, 0.9),
        show(35.2, 36.3, 1.0),
        show(56.78, 58.4, 1.3),
        say(58.94, 60.04, "The lesson is ready.", (58.75, 60.2), None, 1),
        show(67.35, 69.1, 2.2, ALL),
        say(69.18, 70.06, "Press Jupiter", (69.1, 70.5), (950, 390, 1.3)),
        show(71.0, 73.2, 2.1, (1010, 480, 1.45))]),
    ("mail", "Give it a task.", "Nothing is sent until you say yes.", BLUE, [
        say(3.48, 5.92, "Tell Alikhan the meeting moved to five o’clock", (1.0, 3.4), ALL),
        show(8.3, 9.2, 0.9),
        show(10.5, 11.3, 0.9),
        show(13.0, 13.36, 0.8),
        say(13.86, 16.58, "Send to Alikhan: “Hi, the meeting moved to five o’clock”?", (13.6, 16.8), None, 1),
        say(17.32, 17.80, "Yes", (17.2, 18.1)),
        show(18.25, 20.0, 1.7)]),
    ("mail", "Everyday things, too.", "Buttons, apps, windows and workspaces.", TEAL, [
        say(20.74, 21.66, "Show numbers", (21.05, 22.1), (475, 267, 1.35)),
        show(22.32, 23.4, 1.2),
        say(23.60, 25.08, "Press number 14", (23.5, 25.4)),
        show(25.75, 26.8, 1.2),
        say(27.04, 28.28, "Open the calculator", (26.8, 27.5), ALL),
        show(29.7, 30.6, 1.3),
        say(30.72, 32.16, "Go to workspace two", (30.6, 31.0)),
        show(32.56, 34.0, 1.6)]),
    ("evo", "Teach it something new.", "Evolution mode writes the command for you.", VIOLET, [
        say(5.88, 8.58, "Learn to tell me how much free space I have", (5.9, 7.5), (640, 212, 1.7)),
        show(10.1, 11.0, 0.8),
        show(12.4, 13.4, 0.9),
        show(16.6, 17.8, 1.1),
        show(20.2, 21.2, 1.0),
        say(26.30, 27.34, "Done. Try it.", (26.3, 27.8), None, 1),
        say(28.10, 30.06, "How much free space do I have?", (28.0, 30.5)),
        say(31.02, 33.80, "52 gigabytes free out of 118.", (30.86, 34.2), None, 1),
        show(34.2, 35.0, 0.6)]),
]

# the time of every scene: title → frame with the footage
PLAN, clock = [], INTRO
for sc, title, sub, glow, steps in SCENES:
    s = {"scene": sc, "title": title, "sub": sub, "glow": glow, "t0": clock, "card": clock + (TITLE if title else 0.0), "steps": []}
    clock, cam = s["card"], ALL
    for n, st in enumerate(steps):
        st = {**st, "t": clock, "from": cam if n else st["cam"] if n == 0 and len(st["cam"] or ()) and st["cam"] == ALL else ALL}
        st["cam"] = st["cam"] or cam
        cam = st["cam"]
        clock += st["long"]
        s["steps"].append(st)
    s["end"] = clock = round(clock * FPS) / FPS
    PLAN.append(s)
FINAL = clock
TOTAL = FINAL + OUTRO
SAID = [(st, s) for s in PLAN for st in s["steps"] if "words" in st]


# ── drawing ──────────────────────────────────────────────────────────────────
def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * x * (x * (6 * x - 15) + 10)


@lru_cache(None)
def font(size, weight):
    f = ImageFont.truetype("/usr/share/fonts/inter/InterVariable.ttf", size)
    f.set_variation_by_name(weight)
    return f


@lru_cache(None)
def text(s, size, weight="SemiBold", color=WHITE):
    """A piece of text: the opacity of the line and its color."""
    f = font(size, weight)
    im = Image.new("L", (math.ceil(f.getlength(s)) + 20, size * 3 // 2))
    ImageDraw.Draw(im).text((10, size // 8), s, font=f, fill=255)
    return np.asarray(im).astype(np.float32)[..., None] / 255, np.float32(color[::-1]), f.getlength(s)


def put(im, lay, x, y, a=1.0):
    """Text with its top left corner at a point; no fractions are needed, the text does not move."""
    if a <= 0.004:
        return
    m, color, _ = lay
    x, y = round(x) - 10, round(y)
    roi = im[y:y + m.shape[0], x:x + m.shape[1]]
    roi += (color - roi) * (m[:roi.shape[0], :roi.shape[1]] * a)


def centred(im, s, size, y, a, weight="SemiBold", color=WHITE):
    lay = text(s, size, weight, color)
    put(im, lay, (W - lay[2]) / 2, y, a)


@lru_cache(None)
def ground(glow):
    """A dark background with two soft spots. The fine noise keeps smooth gradients free of bands."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = x / W, y / H * 0.5625
    im = np.empty((H, W, 3), np.float32)
    im[:] = (17, 14, 14)
    r, g, b = glow
    for cx, cy, rad, k in ((0.16, 0.05, 0.62, 1.0), (0.90, 0.56, 0.66, 0.75)):
        d = np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (rad * rad) * 3.4)[..., None]
        im += d * np.float32([b, g, r]) * 150 * k
    return im + np.random.default_rng(1).uniform(-0.75, 0.75, (H, W, 1)).astype(np.float32)


@lru_cache(None)
def frame_mask():
    """The rounded frame, its thin rim and the shadow under it."""
    k = 4
    big = Image.new("L", (CW * k // 2, CH * k // 2))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), 30 * k // 2, fill=255)
    m = np.asarray(big.resize((CW, CH), Image.Resampling.LANCZOS)).astype(np.float32)[..., None] / 255
    inner = Image.new("L", (CW * 2, CH * 2))
    ImageDraw.Draw(inner).rounded_rectangle((1, 1, CW * 2 - 2, CH * 2 - 2), 59, outline=255, width=3)
    rim = np.asarray(inner.resize((CW, CH), Image.Resampling.LANCZOS)).astype(np.float32)[..., None] / 255 * 0.16
    sh = Image.new("L", (W // 4, H // 4))
    ImageDraw.Draw(sh).rounded_rectangle((CX // 4, CY // 4 + 8, (CX + CW) // 4, (CY + CH) // 4 + 8), 9, fill=165)
    shade = cv2.resize(np.asarray(sh.filter(ImageFilter.GaussianBlur(13))).astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)[..., None] / 255
    return m, rim, 1 - shade


@lru_cache(None)
def stage(glow):
    return ground(glow) * frame_mask()[2]


def camera(s, t):
    """Smooth, without stops in the middle: speed up, move, slow down."""
    st = next(x for x in reversed(s["steps"]) if t >= x["t"] - 1e-6 or x is s["steps"][0])
    k = ease((t - st["t"]) / MOVE)
    if st is s["steps"][0]:
        k = ease((t - st["t"] - 0.2) / MOVE)
    (x0, y0, z0), (x1, y1, z1) = st["from"], st["cam"]
    z = z0 * (z1 / z0) ** k
    q = (1 / z - 1 / z0) / (1 / z1 - 1 / z0) if abs(z1 - z0) > 1e-6 else k      # the zoom and the shift are one movement
    x, y = x0 + (x1 - x0) * q, y0 + (y1 - y0) * q
    return min(max(x, 640 / z), 1280 - 640 / z), min(max(y, 360 / z), 720 - 360 / z), z


def inside(raw, cam):
    """What is visible in the frame."""
    x, y, z = cam
    k = CW / 1280 * z / 2                                  # frame pixels per footage pixel
    m = np.float32([[k, 0, CW / 2 - 2 * x * k], [0, k, CH / 2 - 2 * y * k]])
    im = cv2.warpAffine(raw, m, (CW, CH), flags=cv2.INTER_AREA if k < 0.6 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    if k > 1:                                              # give the enlarged text its sharpness back
        im = cv2.addWeighted(im, 1.35, cv2.GaussianBlur(im, (0, 0), 1.3), -0.35, 0)
    return np.clip(im, 0, 255)


class Reel:
    """The frames of the footage in order: every piece is read by one ffmpeg stream."""

    def __init__(self, folder):
        self.folder, self.key, self.pipe, self.last, self.count, self.old = folder, None, None, None, 0, None

    def get(self, s, st, t):
        a, b = st["src"]
        if self.key != (s["scene"], a):
            self.close()
            self.old, self.key, self.count, self.speed = self.last, (s["scene"], a), 0, (b - a) / st["long"]
            self.pipe = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "2", "-ss", f"{a:.3f}", "-t", f"{b - a + 0.4:.3f}", "-i", f"{self.folder}/{s['scene']}/raw.mp4",
                                          "-vf", f"fps=30,{RANGE}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        need = int(max(0.0, t - st["t"]) * self.speed * 30 + 1e-6) + 1
        while self.count < need:
            buf = bytearray()
            while len(buf) < SW * SH * 3 and (x := self.pipe.stdout.read(SW * SH * 3 - len(buf))):
                buf += x
            if len(buf) == SW * SH * 3:
                self.last = np.frombuffer(buf, np.uint8).reshape(SH, SW, 3)
            self.count += 1
        return self.last

    def close(self):
        if self.pipe:
            self.pipe.kill()
            self.pipe.wait()


def caption(im, s, t, a):
    """The phrase under the frame: words appear together with the voice and stay until the next phrase."""
    said = [st for st in s["steps"] if "words" in st]
    for i, st in enumerate(said):
        end = said[i + 1]["t"] + 0.1 if i + 1 < len(said) else s["end"] + 1
        if not st["t"] <= t < end:
            continue
        a *= 1 - ease((t - end + 0.22) / 0.22)
        words, size = st["words"].split(), 78
        while font(size, "SemiBold").getlength(st["words"]) > 2200:
            size -= 2
        f, start, long = font(size, "SemiBold"), st["t"] + LEAD, st["talk"]
        x, y, whole, spent = (W - f.getlength(st["words"])) / 2, 1334 - size * 0.75, sum(len(w) + 1.5 for w in words), 0.0
        for w in words:
            k = ease((t - start - long * spent / whole + 0.06) / 0.26)
            put(im, text(w, size, "SemiBold", SOFT if st["who"] else WHITE), x, y, k * a)
            x += f.getlength(w + " ")
            spent += len(w) + 1.5


def bars(im, y, a, k=1.0):
    """The sign: five voice bars, not moving."""
    for i, h in enumerate((26, 62, 96, 62, 26)):
        cx, r, h = W / 2 + (i - 2) * 40 * k, 10 * k, h * k
        lay = np.zeros((int(h + 2 * r) + 4, int(2 * r) + 4), np.uint8)
        c = lay.shape[1] // 2
        cv2.line(lay, (c, int(r) + 1), (c, lay.shape[0] - int(r) - 2), 255, int(2 * r) - 1, cv2.LINE_AA)
        x0, y0 = int(cx - c), int(y - lay.shape[0] / 2)
        roi = im[y0:y0 + lay.shape[0], x0:x0 + lay.shape[1]]
        roi += (np.float32(WHITE[::-1]) - roi) * (lay[..., None].astype(np.float32) / 255 * a)


def logo(im, s, rows):
    bars(im, 430, ease(s / 0.6), 1.3)
    centred(im, "VibeDive", 260, 530, ease((s - 0.15) / 0.7), "Bold")
    for i, (row, size, y, color) in enumerate(rows):
        centred(im, row, size, y, ease((s - 0.5 - 0.25 * i) / 0.7), "Medium", color)


def light(t):
    """The background: every scene has its own tint, and the change is smooth."""
    marks = [(0.0, VIOLET), *((s["t0"], s["glow"]) for s in PLAN), (FINAL, VIOLET)]
    n = max(i for i, m in enumerate(marks) if t >= m[0] - 1e-6)
    k = ease((t - marks[n][0]) / 0.7) if n else 1.0
    return marks[max(0, n - 1)][1], marks[n][1], k


def still(t):
    """Everything a frame depends on except the footage: do not draw the same frame again."""
    if t < INTRO:
        return ("intro", min(t, 2.2), max(0.0, t - INTRO + FADE))
    if t >= FINAL:
        return ("outro", min(t - FINAL, 2.6), max(0.0, t - TOTAL + 0.8))
    return None


def frame(reel, t, memo={}):  # noqa: B006
    key = still(t)
    if key and memo.get("key") == key:
        return memo["im"]
    a, b, k = light(t)
    if t < INTRO:
        im = ground(b).copy()
        logo(im, t - 0.1, (("Your voice drives the desktop.", 66, 880, WHITE),))
        im += (ground(b) - im) * ease((t - INTRO + FADE) / FADE)
        im *= ease(t / 0.5)
    elif t >= FINAL:
        im = ground(b) * k + ground(a) * (1 - k)
        logo(im, t - FINAL - 0.2, (("Voice assistant for Hyprland. Free and open source.", 62, 880, WHITE), ("github.com/AmanbaiulyAbussagit/vibedive", 54, 990, SOFT), ("Real screen recordings, waiting time cut.", 34, 1110, DIM)))
        im *= 1 - ease((t - TOTAL + 0.8) / 0.8)
    else:
        s = next(x for x in reversed(PLAN) if t >= x["t0"] - 1e-6)
        n = PLAN.index(s)
        solo = bool(s["title"])                            # a scene without a title continues the previous one: the frame does not fade
        stay = n + 1 < len(PLAN) and not PLAN[n + 1]["title"]
        if t < s["card"]:
            im = ground(b) * k + ground(a) * (1 - k)
            v = t - s["t0"]
            alpha = ease((v - 0.05) / 0.35) * (1 - ease((v - TITLE + 0.28) / 0.25))
            centred(im, s["title"], 168, 560, alpha, "Bold")
            centred(im, s["sub"], 62, 800, ease((v - 0.15) / 0.35) * (1 - ease((v - TITLE + 0.28) / 0.25)), "Medium", (205, 205, 210))
        else:
            v = t - s["card"]
            here = (ease(v / FADE) if solo else 1.0) * (1.0 if stay else 1 - ease((t - s["end"] + 0.35) / 0.35))
            st = next(x for x in reversed(s["steps"]) if t >= x["t"] - 1e-6 or x is s["steps"][0])
            raw, cam = reel.get(s, st, t), camera(s, t)
            mixed = min(1.0, (t - st["t"]) / 0.22) if reel.old is not None and (st is not s["steps"][0] or not solo) else 1.0
            now = (id(raw), cam, here, mixed, n)
            words = [(ease((t - x["t"] - LEAD) / 3) if t < x["t"] + x["long"] + 0.1 else 1, t >= x["t"]) for x in s["steps"] if "words" in x]
            key = (now, tuple(words), any(0 <= x["t"] + 0.1 - t < 0.24 for x in s["steps"] if "words" in x))
            if memo.get("key") == key and not key[2]:
                return memo["im"]
            if memo.get("now") == now:
                im = memo["card"].copy()
            else:
                mask, rim, _ = frame_mask()
                pic = inside(raw, cam)
                if mixed < 1:                              # the waiting that was cut out is a soft transition, not a jump
                    k2 = ease(mixed)
                    pic = pic * k2 + inside(reel.old, cam) * (1 - k2)
                pic += (255 - pic) * rim
                im = ground(b) * (1 - here) + stage(b) * here if here < 1 else stage(b).copy()
                roi = im[CY:CY + CH, CX:CX + CW]
                roi += (pic - roi) * (mask * here)
                memo["now"], memo["card"] = now, im.copy()
            caption(im, s, t, here if not stay else 1 - ease((t - s["end"] + 0.3) / 0.3))
            memo["key"] = key
            memo["im"] = cv2.convertScaleAbs(np.maximum(im, 0))
            return memo["im"]
    memo["key"], memo["im"] = key, cv2.convertScaleAbs(np.maximum(im, 0))
    return memo["im"]


# ── sound ────────────────────────────────────────────────────────────────────
def sound(folder):
    import music
    talk = np.zeros(int(TOTAL * SR), np.float32)
    for st, s in SAID:
        a, b = st["voice"]
        if st["who"]:
            x, tempo = np.load(f"{folder}/{s['scene']}/sound.npy", mmap_mode="r")[int((a - 0.03) * SR):int((b + 0.08) * SR), 1].astype(np.float32), TEMPO
        else:
            x, tempo = TALK[st["words"]], 1.0
        y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", f"atempo={tempo},highpass=f=80,acompressor=threshold=0.12:ratio=2.5:attack=5:release=90",
                                          "-f", "f32le", "-"], input=x.tobytes(), capture_output=True, check=True).stdout, np.float32)
        i = int((st["t"] + LEAD - 0.03 * st["who"]) * SR)
        talk[i:i + len(y)] += y * (0.16 / np.sqrt(np.mean(y[np.abs(y) > 0.01] ** 2)))
    song = music.song(TOTAL, (INTRO, FINAL), [st["t"] + LEAD for st, _ in SAID])
    loud = np.convolve(np.abs(talk[::480]) > 0.02, np.hanning(91) / np.hanning(91).sum(), "same")      # the music gently steps back under the voice
    duck = 1 - 0.62 * np.minimum(1, np.interp(np.arange(len(talk)), np.arange(len(loud)) * 480, loud) * 2.2)[:, None]
    mix = song / np.abs(song).max() * 0.30 * duck + talk[:, None] * 1.15
    mix = np.tanh(mix * 1.1) / 1.1
    (mix / max(1.0, np.abs(mix).max() / 0.95) * 32767).astype(np.int16).tofile(f"{folder}/mix.pcm")


# ── putting it together ──────────────────────────────────────────────────────
def cuts():
    """The pieces for working in parallel, from title to title."""
    return [0.0, *(s["t0"] for s in PLAN if s["title"]), FINAL, TOTAL]


def name(folder, k):
    a, b = cuts()[k:k + 2]
    used = [(s, os.stat(f"{folder}/{s['scene']}/raw.mp4").st_mtime_ns) for s in PLAN if s["t0"] < b and s["end"] > a]
    code = open(__file__).read().split("# ── drawing", 1)[1]
    code = code.split("# ── sound", 1)[0] + code.split("\ndef piece", 1)[1].split("\ndef main", 1)[0]      # the sound can change without redrawing; after a fix in one scene the others are reused, unless they moved
    return f"{folder}/part-{k}-{hashlib.sha1(repr((a, b, used, light(a), code)).encode()).hexdigest()[:10]}.mp4"


def piece(folder, k):
    a, b = cuts()[k:k + 2]
    done = name(folder, k)
    dst = subprocess.Popen([*FF, "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-vf", "scale=1920:1080:flags=lanczos:out_color_matrix=bt709:out_range=tv",
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-preset", "medium", "-threads", "3", "-crf", "11", "-x264-params", "aq-mode=3:rc-lookahead=30",
                            "-g", "240", "-pix_fmt", "yuv420p", done + ".tmp.mp4"], stdin=subprocess.PIPE)
    reel = Reel(folder)
    for n in range(round(a * FPS), round(b * FPS)):
        dst.stdin.write(frame(reel, n / FPS).data)
    reel.close()
    dst.stdin.close()
    assert dst.wait() == 0
    os.replace(done + ".tmp.mp4", done)


def main(folder):
    todo = [k for k in range(len(cuts()) - 1) if not os.path.exists(name(folder, k))]
    keep = {name(folder, k) for k in range(len(cuts()) - 1)}
    for old in glob.glob(f"{folder}/part-*"):
        if old not in keep:
            os.remove(old)
    todo.sort(key=lambda k: cuts()[k] - cuts()[k + 1])      # the long ones first
    with ThreadPoolExecutor(2) as two:                      # more than two at once do not fit in memory
        for r in [two.submit(subprocess.run, [sys.executable, __file__, folder, "piece", str(k)]) for k in todo]:
            assert r.result().returncode == 0
    sound(folder)
    with open(f"{folder}/cuts.txt", "w") as f:
        f.writelines(f"file '{name(folder, k)}'\n" for k in range(len(cuts()) - 1))
    # the pieces are already in their final encoding: the video is copied, so quality is not lost twice
    subprocess.run([*FF, "-f", "concat", "-safe", "0", "-i", f"{folder}/cuts.txt", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", f"{folder}/mix.pcm",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", f"{folder}/demo.mp4"], check=True)
    a, b = PLAN[0]["card"] + 0.3, PLAN[0]["end"] - 0.35      # the GIF is the first scene
    subprocess.run([*FF, "-ss", f"{a}", "-t", f"{b - a}", "-i", f"{folder}/demo.mp4", "-filter_complex",
                    "fps=15,scale=1000:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle", f"{folder}/demo.gif"], check=True)
    print(f"{TOTAL:.1f} s, pieces made: {len(todo)};", *(f"{f} {os.path.getsize(f'{folder}/{f}') / 1e6:.1f} MB" for f in ("demo.mp4", "demo.gif")))


RANGE = "format=rgb24,lutrgb=" + ":".join(f"{c}='clip((val-16)*255/219,0,255)'" for c in "rgb")      # wf-recorder labels the recording as full range but writes limited range
FF = ["ffmpeg", "-y", "-v", "error"]

if __name__ == "__main__":
    sys.path.insert(0, HERE)
    here = os.path.abspath(sys.argv[1])
    if sys.argv[2:3] == ["piece"]:
        piece(here, int(sys.argv[3]))
    elif sys.argv[2:3] == ["plan"]:
        for s in PLAN:
            print(f"{s['t0']:6.1f}  {s['title'] or '—'}")
            for st in s["steps"]:
                print(f"{st['t']:12.2f}  {st['long']:.2f} s  {st.get('words', '')}")
        print(f"{FINAL:6.1f}  the ending, {TOTAL:.1f} s in all")
    elif sys.argv[2:3] == ["at"]:
        for v in sys.argv[3:]:
            r = Reel(here)
            cv2.imwrite(f"{here}/at-{float(v):06.2f}.png", frame(r, float(v), {}))
            r.close()
    else:
        main(here)
