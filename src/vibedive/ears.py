"""Hearing: microphone → speech → text. Everything happens on this laptop, the sound is not sent anywhere.

One model produces both the live text while you talk and the final one. The end of a phrase is found
in two steps: when the volume drops (~100 ms), recognition starts at once, and whether to wait for
more is decided by `need()` from the meaning: a complete command ends quickly, an unfinished one takes longer.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from .config import tied
from .lang import pack, tr
from .level import LOUD

RATE, BLOCK = 16000, 512            # 32 ms
MS = BLOCK * 1000 // RATE
LONG = 6000                         # ms: longer speech is recognized in parts, otherwise the answer to a long story would take seconds
log = logging.getLogger("vibedive")
KEEP = os.environ.get("VIBEDIVE_KEEP_AUDIO", "")  # only for debugging: a folder for what was heard
MODELS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")


class Stt:
    def __init__(self, threads: int = 4):
        words = pack("speech")                                   # the hearing model is described in speech.py
        self.rec, self.clean = words.recognizer(os.path.join(MODELS, words.EARS), threads), words.clean
        self.pad = np.zeros(RATE // 10, np.float32)

    def __call__(self, pcm: np.ndarray) -> str:
        peak = float(np.abs(pcm).max()) if len(pcm) else 0.0
        if peak < 1e-4:
            return ""
        x = np.concatenate([self.pad, pcm * min(0.6 / peak, 30.0), self.pad]).astype(np.float32)
        st = self.rec.create_stream()
        st.accept_waveform(RATE, x)
        self.rec.decode_stream(st)
        return " ".join(self.clean(st.result.text).split())


def make_vad(threshold: float = 0.5):
    import sherpa_onnx
    c = sherpa_onnx.VadModelConfig()
    c.sample_rate, c.num_threads = RATE, 1
    c.silero_vad.model = os.path.join(MODELS, "silero_vad.onnx")
    c.silero_vad.threshold = threshold
    c.silero_vad.min_silence_duration, c.silero_vad.min_speech_duration = 0.05, 0.06
    c.silero_vad.window_size = BLOCK
    return sherpa_onnx.VadModel.create(c)


class HighPass:
    """Removes the rumble below 100 Hz (a fan, the desk, the mains): it is louder than speech and makes it hard to tell from silence.
    A 4th-order Butterworth filter computed for a whole block at once: no delay and no loop over the samples."""

    def __init__(self, n: int = BLOCK, hz: float = 100.0):
        A, B, C, D = np.zeros((0, 0)), np.zeros(0), np.zeros(0), 1.0
        w = 2 * np.pi * hz / RATE
        for q in (0.5412, 1.3066):
            al = np.sin(w) / (2 * q)
            b0, b1 = (1 + np.cos(w)) / 2 / (1 + al), -(1 + np.cos(w)) / (1 + al)
            a1, a2 = -2 * np.cos(w) / (1 + al), (1 - al) / (1 + al)
            b = np.array([b1 - a1 * b0, b0 - a2 * b0])
            A = np.block([[A, np.zeros((len(A), 2))], [np.outer(b, C), np.array([[-a1, 1], [-a2, 0]])]])
            B, C, D = np.concatenate([B, b * D]), np.concatenate([b0 * C, [1.0, 0.0]]), D * b0
        pw = [np.eye(len(A))]
        for _ in range(n):
            pw.append(A @ pw[-1])
        h = np.array([D] + [C @ p @ B for p in pw[: n - 1]])
        at = np.arange(n)[:, None] - np.arange(n)[None, :]
        self.T = np.where(at >= 0, h[np.maximum(at, 0)], 0).astype(np.float32)
        self.O = np.array([C @ p for p in pw[:n]])
        self.K = np.array([p @ B for p in pw[n - 1::-1]]).T
        self.An, self.s = pw[n], np.zeros(len(A))

    def __call__(self, x: np.ndarray) -> np.ndarray:
        y = self.T @ x + self.O @ self.s
        self.s = self.An @ self.s + self.K @ x
        return y.astype(np.float32)


class Mic(threading.Thread):
    """Reads the sound in blocks of 32 ms, marks them “speech / not speech” at once and passes them to asyncio."""

    def __init__(self, cmd: list[str], loop: asyncio.AbstractEventLoop, q: asyncio.Queue, vad_threshold: float = 0.5, early=None):
        """early: (file, process number) of a recording that is already running: bin/vibedive began it while the program was starting."""
        super().__init__(daemon=True, name="mic")
        self.cmd, self.loop, self.q, self.thr, self.early = cmd, loop, q, vad_threshold, early
        self.proc = None
        self.stop_flag = False
        self.error = ""

    def run(self) -> None:
        import subprocess
        vad, clean = None, HighPass()
        early: list[bytes] = []
        recent: deque[float] = deque(maxlen=60)
        try:
            if not self.early:
                self.proc = subprocess.Popen(tied(self.cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
            src = self.early[0] if self.early else self.proc.stdout
        except OSError as e:
            self.error = str(e)
            self._put(None)
            return
        got = threading.Event()

        def load():
            nonlocal vad
            vad = make_vad(self.thr)
            got.set()
        threading.Thread(target=load, daemon=True).start()      # the sound piles up while the model is loading
        n = BLOCK * 2
        while not self.stop_flag:
            b = b""
            while len(b) < n:
                c = src.read(n - len(b))
                if not c:
                    self.error = self.error or (self.proc.stderr.read(400) if self.proc else b"" or b"").decode(errors="replace").strip()
                    self._put(None)
                    return
                b += c
            early.append(b)
            if not got.is_set():
                continue
            now = time.monotonic()
            for i, raw in enumerate(early):
                x = clean(np.frombuffer(raw, np.int16).astype(np.float32) / 32768)
                rms = float(np.sqrt(np.mean(x * x)))
                recent.append(rms)
                k = min(4.0, max(0.25, 0.008 / max(float(np.percentile(recent, 10)), 1e-5)))      # the detector is most reliable when the background is about 0.008
                self._put((x, vad.is_speech(np.clip(x * k, -1, 1)), rms, now - (len(early) - 1 - i) * MS / 1000))
            early = []

    def _put(self, item) -> None:
        try:
            self.loop.call_soon_threadsafe(self.q.put_nowait, item)
        except RuntimeError:
            pass

    def stop(self) -> None:
        self.stop_flag = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        if self.early:                                           # not our child: close it by its number after making sure it is the recording
            try:
                with open(f"/proc/{self.early[1]}/comm") as f:
                    if f.read().strip() == "pw-record":
                        os.kill(self.early[1], signal.SIGKILL)
            except OSError:
                pass


@dataclass
class Utterance:
    id: int
    t0: float                              # when it began (monotonic)
    audio: list[np.ndarray] = field(default_factory=list)
    peak: float = 0.0
    voiced: int = 0                        # blocks with a voice
    last_voice: float = 0.0                # when the voice was last heard
    quiet: int = 0                         # quiet blocks in a row
    text: str = ""                         # the last recognized text
    text_len: int = 0                      # how many blocks it covers
    settled: bool = False                  # the text was recognized after a pause, and there has been no voice since
    need_ms: int = 0
    t_settled: float = 0.0
    tail: int = 0                          # quiet but speech-like blocks after the recognized part
    run: int = 0                           # loud blocks in a row: the click of a key is shorter than any word
    head: str = ""                         # the beginning of a long speech that has been read already: we do not recognize it again
    cut: int = 0                           # the block where the rest begins
    pause: int = 0                         # how many blocks of silence there were before the person spoke again (0: still silent)
    clean: bool = False                    # the last reading began in silence and not on the first sounds of a new word
    again: int = 0                         # how many times it was read again for the sake of the tail: in noise the tail “goes on” forever

    @property
    def pcm(self) -> np.ndarray:
        return np.concatenate(self.audio) if self.audio else np.zeros(0, np.float32)

    def freeze(self) -> None:
        """The person paused and spoke again: what was said before that will not change any more. A short silence also happens inside a word."""
        if self.clean and self.pause >= 11 and (self.text_len - self.cut) * MS >= LONG and self.text:
            self.head, self.cut = self.text, max(self.cut, self.text_len - 2)

    def whole(self, text: str) -> str:
        """The beginning of the speech together with a new part. Remove the full stop that a pause in the middle of a sentence has caused."""
        if not self.head or not text:
            return self.head or text
        return (self.head.rstrip(" .") if text[0].islower() else self.head) + " " + text


class Ears:
    """Events (calls in the asyncio thread):
    on_start(u) · on_partial(u, text) · on_settled(u, text) → ms of silence before the end · on_final(u, text) · on_level(v)
    · on_loud(background): the microphone is overloaded, time to turn it down
    """

    def __init__(self, stt: Stt, cb, partial_ms: int = 240, spec_ms: int = 96):
        self.stt, self.cb = stt, cb
        self.pool = ThreadPoolExecutor(1, "stt")
        self.partial_ms, self.spec_blocks = partial_ms, max(2, round(spec_ms / MS))
        self.ring: deque[np.ndarray] = deque(maxlen=20)          # 0.6 s before speech begins: the detector notices the first syllable late
        self.u: Utterance | None = None
        self.noise = 0.001
        self.seq = 0
        self.busy = False
        self.next_partial = 0.0
        self.held = False            # the key is held: the phrase ends when it is released
        self.release_at = 0.0
        self.on_blocks = 0
        self.dead_until = 0.0
        self.kept: deque[np.ndarray] = deque(maxlen=1900)        # everything that was heard while the key was down, up to a minute
        self.levels: deque[float] = deque(maxlen=40)             # the volume of the last 1.3 s without speech
        self.all: deque[float] = deque(maxlen=60)                # and of the last 2 s in general: until there has been a pause
        self.stale = (0, 0.0, 1.0)                               # after a change of level: how long to wait for old blocks, their background, the factor
        self.heard = [0, 0, 0.0]                                 # for the log: blocks, how many of them with speech, the volume of the speech

    # ── holding the key ────────────────────────────────────────────────────
    def hold(self) -> None:
        self.held, self.release_at = True, 0.0
        self.kept = deque(self.ring, maxlen=1900)

    def release(self, at: float = 0.0) -> None:
        self.held = False
        self.release_at = at or time.monotonic()

    def drop(self) -> None:
        """Forget the current phrase (stop, echo)."""
        self.u = None

    def rescale(self, k: float) -> None:
        """The microphone level was changed on the go: bring what was already heard to the new volume, so that the phrase does not break."""
        self.stale = (4, float(np.percentile(self.levels, 20)) if self.levels else self.noise, k)
        self.levels.clear()
        self.all.clear()
        self.noise *= k
        self.ring = deque((x * k for x in self.ring), maxlen=self.ring.maxlen)
        self.kept = deque((x * k for x in self.kept), maxlen=1900)
        if self.u:
            self.u.audio = [x * k for x in self.u.audio]
            self.u.peak *= k

    def report(self) -> str:
        """What has been heard since the last time, in one line for the log."""
        (n, sp, loud), self.heard = self.heard, [0, 0, 0.0]
        a, b, c = n * MS / 1000, sp * MS / 1000, loud / max(sp, 1)
        return tr(f"слушала {a:.0f} с, речи {b:.1f} с, громкость речи {c:.3f}, фон {self.noise:.4f}", f"listened {a:.0f} s, speech {b:.1f} s, speech level {c:.3f}, noise {self.noise:.4f}") if n else ""

    # ── the stream of blocks ─────────────────────────────────────────────────────────
    def feed(self, x: np.ndarray, speech: bool, rms: float, at: float = 0.0, more: bool = False) -> None:
        """at: when the block sounded; more: there are more in the queue, too early to read (they piled up during loading)."""
        now = at or time.monotonic()
        u = self.u
        left, was, k = self.stale
        if left:                                                 # these blocks were recorded at the old level
            old = rms > was * 0.4
            self.stale = (left - 1 if old else 0, was, k)
            if old:
                x, rms = x * k, rms * k
        self.heard = [self.heard[0] + 1, self.heard[1] + speech, self.heard[2] + rms * speech]
        self._learn_noise(rms, speech)
        if self.heard[0] % 10 == 0 and len(self.levels) >= 20 and (floor := float(np.percentile(self.levels, 20))) > LOUD:
            self.cb.on_loud(floor)
        if u is None:
            self.ring.append(x)
            if self.held or self.release_at:
                self.kept.append(x)
            if not speech:
                self.on_blocks = 0
                if self.release_at and now - self.release_at > 0.25:
                    if len(self.kept) >= 16:
                        self._read_kept(now)
                        return
                    self.release_at = 0.0
                    self.cb.on_final(None, "")
                return
            self.on_blocks += 1
            if self.on_blocks < 2 or now < self.dead_until:
                return
            self.seq += 1
            u = self.u = Utterance(self.seq, now, self._from_press() if self.kept else list(self.ring), last_voice=now, voiced=self.on_blocks, peak=rms)
            self.ring.clear()
            self.kept.clear()
            self.on_blocks = 0
            self.next_partial = time.monotonic() + 0.2
            self.cb.on_start(u)
            return
        u.audio.append(x)
        u.peak = max(u.peak * 0.995, rms)
        loud = rms > max(min(self.noise * 2.0, u.peak * 0.35), u.peak * 0.07)      # the detector keeps saying “speech” for half a second after it ends
        u.run = u.run + 1 if speech and loud else 0
        if u.run and (u.quiet < 3 or u.run >= 4):               # after a pause there must be at least 0.13 s of sound: clicks are not speech
            u.voiced += 1
            u.pause = u.pause or (u.quiet if u.quiet >= self.spec_blocks else 0)
            u.last_voice, u.quiet, u.tail, u.again = now, 0, 0, 0
            if u.settled:
                u.settled = False
                u.freeze()
                self.cb.on_resume(u)
        else:
            u.quiet += 1
            if rms > max(self.noise * 1.5, u.peak * 0.02) and u.quiet <= 12:      # the quiet end of a word: “ta…bs”
                u.tail += 1
        self.cb.on_level(min(1.0, rms / max(u.peak, 0.02)) if loud else 0.0)
        # the key is usually released on the last syllable: listen until silence, but no longer than half a second
        after = now - self.release_at if self.release_at else 0.0
        released = after > 0.1 and u.quiet >= 4 or after > 0.55
        if not self.busy and not more:
            if (u.quiet >= self.spec_blocks or released) and not u.settled:
                self._decode(u, final=True)
            elif u.quiet < 2 and time.monotonic() >= self.next_partial and len(u.audio) - u.text_len >= 3:
                self._decode(u, final=False)
        if u.settled and not self.held:
            silence = (now - u.last_voice) * 1000
            if released or silence >= u.need_ms and not u.run:   # something is sounding: first find out whether it is a word or a click
                if u.tail >= (1 if released else 2) and u.again < 2 and len(u.audio) - u.text_len >= 2 and not self.busy:
                    u.tail, u.again = 0, u.again + 1
                    self._decode(u, final=True)                  # the tail has been heard: read again
                elif not self.busy:
                    self._finish(u)

    def _learn_noise(self, rms: float, speech: bool) -> None:
        """The background of the room: the quiet fifth of the last pauses. It goes down fast and up slowly, so the beginning of speech will not pass for noise."""
        self.all.append(rms)
        if not speech:                                           # loud speech is not an overload
            self.levels.append(rms)
        enough = len(self.levels) >= 8
        if enough or len(self.all) >= 5:
            self.noise = min(max(float(np.percentile(self.levels if enough else self.all, 20 if enough else 10)), 0.0003), 0.3)

    def _from_press(self) -> list[np.ndarray]:
        """What was said since the key was pressed, without the silence at the beginning."""
        loud = [i for i, x in enumerate(self.kept) if float(np.sqrt(np.mean(x * x))) > self.noise * 1.6]
        return list(self.kept)[max(0, loud[0] - 10) if loud else 0:]

    def _read_kept(self, now: float) -> None:
        """The key was held, but there seemed to be no voice: the person was surely saying something, so read everything."""
        self.seq += 1
        u = self.u = Utterance(self.seq, now, self._from_press(), last_voice=self.release_at, peak=max(self.levels, default=0.0), again=2)
        self.kept.clear()
        log.debug(tr("слух: речи не заметила, читаю всё удержание, блоков %d", "ears: no speech noticed, reading everything while the key was held, blocks %d"), len(u.audio))
        self.cb.on_start(u)
        self._decode(u, final=True)

    def _finish(self, u: Utterance) -> None:
        self.u, self.release_at = None, 0.0
        log.debug(tr("слух: конец, блоков %d, прочитано %d, хвост %d, тишина %d, шум %.4f, пик %.3f", "ears: end, blocks %d, read %d, tail %d, silence %d, noise %.4f, peak %.3f"), len(u.audio), u.text_len, u.tail, u.quiet, self.noise, u.peak)
        if KEEP:
            (u.pcm * 32767).astype(np.int16).tofile(os.path.join(KEEP, f"{time.strftime('%H%M%S')}-{u.id}.pcm"))
        self.cb.on_final(u, u.text)

    def _decode(self, u: Utterance, final: bool) -> None:
        self.busy = True
        n, cut = len(u.audio), u.cut
        if final:
            u.pause, u.clean = 0, not u.run
        # long speech: the live text is taken from the last 12 s, so as not to slow down
        a = np.concatenate(u.audio[u.cut:] if final else u.audio[max(u.cut, n - 375):])
        voiced_at, tail = u.last_voice, u.tail                   # the time when the blocks sounded, not when they were read
        loop = asyncio.get_running_loop()
        t = time.monotonic()
        fut = loop.run_in_executor(self.pool, self.stt, a)

        def done(f):
            self.busy = False
            took = time.monotonic() - t
            self.next_partial = time.monotonic() + max(self.partial_ms / 1000 - took, took * 0.6)
            log.debug(tr("слух: %s %d бл. за %.0f мс → %s", "ears: %s %d blocks in %.0f ms → %s"), tr("итог", "final") if final else tr("живой", "live"), n, took * 1000, f.exception() or f.result())
            if self.u is not u:
                return
            try:
                text = f.result()
            except Exception as e:
                self.cb.on_error(tr("распознавание", "speech recognition") + f": {e}")
                return
            text = "… " + text if not final and n - cut > 375 else u.whole(text)
            if final and u.last_voice != voiced_at:      # the person spoke again while we were counting
                if u.clean and u.pause:                  # what was read before the pause will be useful if the speech is long
                    was, u.text, u.text_len = (u.text, u.text_len), text, n
                    u.freeze()
                    if u.head != text:
                        u.text, u.text_len = was
                self.cb.on_partial(u, text)
                return
            u.text, u.text_len = text, n
            if final:
                u.tail = max(0, u.tail - tail)           # the tail that arrived during recognition has not been read yet
            if not final:
                self.cb.on_partial(u, text)
                return
            u.settled, u.t_settled = True, time.monotonic()
            if not text:
                if u.voiced < 12 and not self.held:       # a click, a cough, noise
                    self.u, self.release_at = None, 0.0
                    self.cb.on_final(u, "")
                    return
            u.need_ms = self.cb.on_settled(u, text)
        fut.add_done_callback(done)
