"""Offline English command benchmark. Never execute actions, use a mic or contact a model API."""
import argparse
import os
import resource
import sys
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
os.environ['VIBEDIVE_LANG'] = 'en'
from vibedive.ears import Stt  # noqa: E402
from vibedive.grammar import Grammar, is_stop, yesno  # noqa: E402
from vibedive.lang import norm  # noqa: E402
from vibedive.names import Names  # noqa: E402

PHRASES = ('Yes', 'No', 'Stop', 'Yes please', 'Cancel', 'No thanks', 'Stop please', 'Wait',
           'Open the browser', 'Open Firefox', 'Open Chrome', 'Open YouTube', 'Go to GitHub',
           'Open Spotify', 'Open Discord', 'Workspace two', 'Go to workspace five', 'Close the window',
           'Show numbers', 'Click number five', 'Click compose', 'Press enter', 'Scroll down',
           'Turn up the volume', 'Mute the microphone', 'Pause the music', 'Set a timer for five minutes',
           'Claude, fix the tests', 'Claude, explain how Hyprland works', 'Type hello world',
           'Type I will be there in an hour', 'Open the browser and go to workspace two')


def actions(grammar, text):
    if is_stop(text):
        return 'stop'
    if yesno(text) is not None:
        return 'yes' if yesno(text) else 'no'
    p = grammar.parse(text)
    if not p.cmds or p.rest:
        return None
    return [(c.op, {k: norm(v) if isinstance(v, str) else v for k, v in c.a.items()}) for c in p.cmds]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder', type=Path)
    ap.add_argument('--generate', nargs='+', metavar='VOICE')
    ap.add_argument('--parakeet', type=Path, help='Extracted offline NeMo transducer directory')
    args = ap.parse_args()
    base = args.folder
    if args.generate:
        from voice_file import tts
        from vibedive.voice import voice_file
        base.mkdir(parents=True, exist_ok=True)
        for voice in args.generate:
            if Path(voice_file(voice)).parent.name != voice:
                raise SystemExit(f'Missing voice: {voice}')
            for i, phrase in enumerate(PHRASES):
                np.save(base / f'{voice}-{i}.npy', tts(phrase, voice))
        return
    files = sorted(base.glob('*.npy'))
    if not files:
        ap.error('No samples found; run --generate kristin first')
    # Fixed app inventory, independent of the test machine.
    with patch('vibedive.names.glob.glob', return_value=[]):
        grammar = Grammar(Names({'Firefox': 'firefox', 'browser': 'firefox', 'Chrome': 'google-chrome',
                                 'Spotify': 'spotify', 'Discord': 'discord'}, browser='firefox'))
    start = time.perf_counter()
    if args.parakeet:
        import sherpa_onnx as so
        d = args.parakeet
        files_by_role = {role: str(next(d.glob(role + '*.onnx'))) for role in ('encoder', 'decoder', 'joiner')}
        def load(_, threads):
            return so.OfflineRecognizer.from_transducer(**files_by_role, tokens=str(d / 'tokens.txt'), num_threads=threads, model_type='nemo_transducer')
        with patch('vibedive.en.speech.recognizer', load):
            hear = Stt(2)
    else:
        hear = Stt(2)
    cold = time.perf_counter() - start
    latency, exact, correct, controls = [], 0, 0, 0
    for path in files:
        i = int(path.stem.rsplit('-', 1)[1])
        phrase = PHRASES[i]
        audio = np.load(path, allow_pickle=False)
        start = time.perf_counter()
        text = hear(audio)
        latency.append((time.perf_counter() - start) * 1000)
        exact += norm(phrase) == norm(text)
        expected = actions(grammar, phrase)
        if expected is None:
            raise SystemExit(f'Unsupported reference: {phrase}')
        if expected == actions(grammar, text):
            correct += 1
            controls += i < 8
        else:
            print(f'{path.stem}: {phrase!r} -> {text!r}')
    print(f'n={len(files)} transcript={exact} actions={correct} controls={controls} load={cold:.2f}s '
          f'median={np.median(latency):.0f}ms p95={np.percentile(latency, 95):.0f}ms '
          f'peak={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f}MiB')


if __name__ == '__main__':
    main()
