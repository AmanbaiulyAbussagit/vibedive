"""The assistant's voice (Piper, on the laptop). The text can be given in pieces: a sentence is spoken
as soon as it is ready, and the next one is synthesized while the previous one is playing. stop() cuts it off at once."""

from __future__ import annotations

import glob
import os
import queue
import re
import subprocess
import threading
import time

import numpy as np

from .config import LANG
from .ears import MODELS
from .lang import norm, pack

_words = pack("speech")


def speakable(text: str) -> str:
    """Markup, links and other alphabets → what can be said aloud."""
    t = re.sub(r"```.*?(?:```|$)", " ", text, flags=re.S)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://(?:www\.)?([\w.-]+)\S*", lambda m: m[1].replace(".", _words.DOT), t)
    t = re.sub(r"[`*_#>|~]+", " ", t).replace(" · ", ", ")
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"(?:~|/)?(?:[\w.-]+/)+([\w.-]+)", r"\1", t)                   # a path → the name of the file
    t = re.sub(r"\b([\w-]+)\.(py|js|ts|md|json|toml|sh|qml|html|css|lua|txt|conf)\b", lambda m: f"{m[1]} {m[2]}", t)
    t = _words.readable(t)
    t = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def voice_file(name: str) -> str:
    """The file of the voice. A voice for another language left in the settings will not do: then it is the default one."""
    for n in (name, _words.VOICE):
        if n and (found := glob.glob(f"{MODELS}/{n}/{LANG}_*.onnx")):
            return found[0]
    raise FileNotFoundError(f"{MODELS}/{name or _words.VOICE}")


CUT = re.compile(r"(.+?[.!?…](?=\s|$)|.+?\n)", re.S)
FIRST = re.compile(r"(.{24,}?[,;:—–](?=\s))", re.S)               # the first phrase may begin after a comma: the sound comes sooner


class Voice:
    def __init__(self, cmd: list[str], voice: str = "", speed: float = 1.15, enabled: bool = True, on_state=None, on_piece=None):
        self.cmd, self.name, self.speed, self.enabled = cmd, voice, speed, enabled
        self.on_piece = on_piece or (lambda text: None)     # this piece of text has begun to sound
        self.on_state = on_state or (lambda speaking: None)
        self.tts = None
        self.lock = threading.Lock()
        self.gen = 0                                   # grows with stop(): old pieces are thrown away
        self.buf = ""
        self.texts: queue.Queue = queue.Queue()
        self.sound: queue.Queue = queue.Queue()
        self.pending = 0
        self.speaking = False
        self.recent: list[list] = []                   # what has sounded lately: [beginning, end, text], to filter out the echo
        self.last_answer = ""
        self.first_ms = 0.0
        self._asked = 0.0
        self.proc: subprocess.Popen | None = None
        threading.Thread(target=self._synth, daemon=True, name="tts").start()
        threading.Thread(target=self._play, daemon=True, name="speaker").start()

    def load(self) -> None:
        with self.lock:
            if self.tts is None:
                import sherpa_onnx as so
                f = voice_file(self.name)
                d = os.path.dirname(f)
                self.tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(vits=so.OfflineTtsVitsModelConfig(
                    model=f, tokens=f"{d}/tokens.txt", data_dir=f"{d}/espeak-ng-data"), num_threads=3)))

    # ── giving the text ────────────────────────────────────────────────────────
    def say(self, text: str) -> None:
        self.feed(text)
        self.flush()

    def feed(self, delta: str) -> None:
        """A piece of text from the stream. Finished sentences go straight to speech."""
        self.buf += delta
        if self.buf.count("```") % 2:                  # inside a block of code we wait for its end
            return
        while m := CUT.match(self.buf):
            piece = m.group()
            if len(piece.strip()) < 3 and len(self.buf) == len(piece):
                break
            self.buf = self.buf[len(piece):]
            self._put(piece)
        if not self.pending and (m := FIRST.match(self.buf)):
            self.buf = self.buf[len(m.group()):]
            self._put(m.group())
        if len(self.buf) > 160 and (i := max(self.buf.rfind(", ", 0, 160), self.buf.rfind(" — ", 0, 160))) > 40:
            self._put(self.buf[: i + 1])
            self.buf = self.buf[i + 1:]

    def flush(self) -> None:
        rest, self.buf = self.buf, ""
        self._put(rest)

    def _put(self, text: str) -> None:
        s = speakable(text)
        if not re.search(r"\w", s):
            return
        self.last_answer = text.strip()
        if not self.enabled:
            return
        if not self.pending:
            self._asked = time.monotonic()
        self.pending += 1
        self.texts.put((self.gen, s, text))

    def stop(self) -> bool:
        """Go silent at once. True: something was sounding."""
        was = self.speaking or self.pending > 0
        self.gen += 1
        self.buf = ""
        self.pending = 0
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.kill()
        return was

    def heard_self(self, text: str, since: float) -> bool:
        """Does what was heard sound like our own voice from the speakers. since: when the phrase began. What is said after our words is not an echo,
        even if the words are the same (“For “work mode” I will…” — “Work mode”)."""
        w = norm(text).split()
        if not w:
            return True
        said = " ".join(t for _, end, t in self.recent if end > since - 0.15)
        if not said:
            return False
        have = set(norm(said).split())
        return sum(x in have for x in w) / len(w) >= 0.7

    # ── threads ───────────────────────────────────────────────────────────────
    def _synth(self) -> None:
        while True:
            gen, text, raw = self.texts.get()
            if gen != self.gen:
                continue
            self.load()
            a = self.tts.generate(text, sid=0, speed=self.speed)
            x = np.array(a.samples, dtype=np.float32)
            if gen != self.gen or not len(x):
                continue
            x = np.concatenate([x * (0.85 / max(0.3, float(np.abs(x).max()))), np.zeros(int(a.sample_rate * (0.12 if text[-1:] in ".!?…" else 0.03)), np.float32)])
            self.sound.put((gen, text, raw, a.sample_rate, (np.clip(x, -1, 1) * 32767).astype(np.int16)))

    def _play(self) -> None:
        while True:
            try:
                gen, text, raw, rate, pcm = self.sound.get(timeout=0.25)
            except queue.Empty:
                self._close()
                continue
            if gen != self.gen:
                continue
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self.proc = subprocess.Popen([c.replace("{rate}", str(rate)) for c in self.cmd], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
                    self._due = time.monotonic()
                if not self.speaking:
                    self.speaking = True
                    self.first_ms = (time.monotonic() - self._asked) * 1000
                    self.on_state(True)
                self.on_piece(raw)
                now = time.monotonic()
                self.recent = [r for r in self.recent if now - r[0] < 60] + [[now, now + len(pcm) / rate, text]]
                step = rate // 50
                for i in range(0, len(pcm), step):                # we write 80 ms ahead, so that stop() is instant
                    if gen != self.gen:
                        self.recent[-1][1] = time.monotonic()
                        break
                    p = self.proc
                    if p is None:
                        break
                    p.stdin.write(pcm[i: i + step].tobytes())
                    p.stdin.flush()
                    self._due = max(self._due, time.monotonic() - 0.08) + step / rate
                    time.sleep(max(0.0, self._due - time.monotonic() - 0.08))
            except (OSError, ValueError):
                pass
            if gen == self.gen:
                self.pending = max(0, self.pending - 1)
            if self.pending == 0:
                self._close()

    def _close(self) -> None:
        if self.pending or not self.speaking:
            return
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.close()
                p.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()
        self.speaking = False
        if self.recent:
            self.recent[-1][1] = time.monotonic()
        self.on_state(False)
