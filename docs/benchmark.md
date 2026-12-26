# Offline English command comparison

32 short phrases, each synthesized by Piper John and Kristin, on one Ryzen 5 40 laptop. Each recognizer ran in a fresh process with two CPU threads, using the same saved 16 kHz audio. These are application-level comparisons, not model rankings: VibeDive's English cleanup applies to all, and GigaAM uses its normal command hints.

| Recognizer | Matching actions / 64 | Controls / 16 | Median | p95 | Peak RSS |
|---|---:|---:|---:|---:|---:|
| GigaAM v4 int8 | 52 | 16 | 144 ms | 278 ms | 431 MiB |
| Parakeet TDT 0.6B v2 int8 | 53 | 16 | 186 ms | 339 ms | 783 MiB |
| Parakeet TDT Redux int4 | 53 | 16 | 292 ms | 498 ms | 806 MiB |
| Parakeet Unified 0.6B int8, offline | 53 | 13 | 168 ms | 320 ms | 786 MiB |

An action matches when parsing the transcript produces the same operation and arguments as parsing the reference text. Controls are the subset of yes/no and stop phrases, not an authorization safety test. Timing covers decoding and cleanup of a complete clip, not model loading, waiting for silence or executing commands. RSS includes the Python process. Synthetic speech does not measure real accents, background noise or everyday reliability. A one-command difference is too small to justify switching away from GigaAM on this hardware. Streaming models were not tested.

## Repeat

Start from an English installation. Get `vits-piper-en_US-john-medium.tar.bz2` from [sherpa-onnx voices](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models). Extract its contents under `src/models/john/` with the ONNX file directly inside. Kristin is installed with English. For each comparison, extract one of the following [sherpa-onnx ASR packages](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) outside the repository. Verify the archive against the release checksum before extracting it.

- `sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2`
- `sherpa-onnx-nemo-parakeet-tdt-0.6b-redux-int4.tar.bz2`
- `sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming.tar.bz2`

```bash
cd src
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
clips=$(mktemp -d)
.venv/bin/python tools/benchmark.py "$clips" --generate john kristin
.venv/bin/python tools/benchmark.py "$clips"
.venv/bin/python tools/benchmark.py "$clips" --parakeet /path/to/extracted/model
```

Use the same clips for every run. Only load trusted model files. No microphone, API key or running assistant is required.

## Live beta checklist

Use a separate Arch/Hyprland account with no personal windows open. Test the English install first, then Russian. Check `vibedive check` and restart the browser after installation. Use a blank editor for typing and a disposable draft for cancellation; never use real payments or messages.

- Try a native browser and a Flatpak-only browser. Check the app that actually opens, not just the transcript.
- Record the expected and actual actions for each speaker, with their consent. Include different accents, short commands, dictation, and names like GitHub and Hyprland.
- Check that “No”, “Stop”, and “Yes, but wait” do not approve a pending action. Report unintended actions separately from transcription errors.
- Verify the hotkey and microphone after a restart, then uninstall and check the desktop settings. Report the OS, Hyprland version and app packaging without posting personal recordings, screenshots or logs.
