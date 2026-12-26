# VibeDive

[![Tests](https://github.com/AmanbaiulyAbussagit/vibedive/actions/workflows/tests.yml/badge.svg)](https://github.com/AmanbaiulyAbussagit/vibedive/actions/workflows/tests.yml)

**A voice assistant for Hyprland that sees your screen and clicks for you.**

![Circling a widget row and saying “hide this when there’s nothing new”: Claude edits the widget and the row disappears](docs/demo.gif)

<sub>[Full video with sound, 1:29](docs/demo.mp4): widgets, a photo editor, chats, a lesson built from files by Claude Code, email, Evolution mode. Real screen recordings on a test desktop with synthetic voices, edited for pace: waiting time is cut, so it is not real speed. Simple commands really take under half a second, tasks where Claude looks at the screen take 2 to 14 seconds.</sub>

Hold <kbd>Alt</kbd>+<kbd>Space</kbd> to talk, then release. A short tap leaves the microphone on until you tap again or it times out. VibeDive switches workspaces, opens apps and sites, presses buttons, types text, and handles multi-step tasks by looking at the screen. Say “Claude, …” to talk to Claude Code out loud.

## What it can do

| You say | What happens |
|---|---|
| “Open the browser”, “workspace two”, “close the window” | Done at once, on your machine, no network |
| “Click compose” | Presses a button or link on the screen |
| “Show numbers”, then “click number five” | Numbers everything clickable |
| “Type I'll be there in an hour” | Types into the current field |
| “Write to Mom that I'll be late” | Works through the steps itself and asks before sending |
| “What does this say?” | Looks at the screen and answers |
| “Claude, fix the tests” | Starts a spoken conversation with Claude Code |

- **Point at things.** While VibeDive is listening, tap right <kbd>Ctrl</kbd>, circle something and say “click here”, “what is this?” or “move the red one to where the blue arrow points”.
- **Take your time.** Tap right <kbd>Alt</kbd> and VibeDive only listens, however long you pause. Tap again and it runs everything you said as one request.
- **Teach it.** “When I say *work mode*, open Telegram and YouTube” adds a command. In Evolution mode Claude writes and tests new commands for you.
- **Talk to a session that is already open.** “Continue this session” connects your voice to the Claude Code window on the screen.
- **Stop it.** Press <kbd>Esc</kbd> twice or say “stop”.

VibeDive asks for voice confirmation when it detects actions such as sending, deleting, paying or running terminal commands. Detection relies on app and button labels and can miss actions. Supervise sensitive tasks.

More things to say, and how to teach it new ones: the [guide](docs/guide.md).

## Supported languages

- English
- Русский (Russian): [README на русском](docs/README.ru.md)

You choose the language when you install.

## How it works

1. **Simple commands** are parsed on your machine. From the end of the phrase to the window changing: about 0.2–0.5 s.
2. **Free-form phrases** go to a fast Gemini model, if you add a key: about 0.5–1 s.
3. **Multi-step tasks** go to Claude, which sees the screen: about 2–3 s to the first action.
4. **“Claude, …”** opens a conversation with Claude Code.

Speech recognition ([GigaAM](https://github.com/salute-developers/GigaAM)) and the voice ([Piper](https://github.com/rhasspy/piper)) run locally. Timings were measured with a synthetic voice on one budget laptop.

## Install

You need:

- **Arch Linux** and **Hyprland with a Lua config** (`~/.config/hypr/hyprland.lua`). Developed on Hyprland 0.57 and Quickshell 0.3.
- **[Claude Code](https://code.claude.com/docs/en/setup)**, installed and signed in. VibeDive runs your own copy, so its usage counts towards your plan or API key.
- About 1 GB of free memory while it runs.

```bash
sudo pacman -S --needed git uv quickshell grim slurp wl-clipboard pipewire-audio wireplumber gtk3 libnotify kitty xdg-utils playerctl brightnessctl
git clone https://github.com/AmanbaiulyAbussagit/vibedive.git ~/vibedive
~/vibedive/install.sh               # asks for the language, downloads its speech models
vibedive check                      # is everything in place?
```

`xdg-utils` opens links and folders. `playerctl` (media controls) and `brightnessctl` (screen brightness) are optional. The installer checks for required programs before downloading speech models. Apps are discovered in XDG application directories and standard user and system Flatpak exports.

If `vibedive` is not found, add `~/.local/bin` to your `PATH`.

The installer adds a marked block to `hyprland.lua` (with a backup), turns on desktop accessibility so that apps expose their buttons, adds an accessibility flag to Brave, Chromium or Chrome, and lowers the microphone level if it is overloaded. Restart the browser once afterwards.

### Uninstall

Run `vibedive uninstall` to remove the command and hotkeys and restore the desktop settings changed by the installer. Your checkout, downloaded models, configuration, learned commands and logs stay on disk.

### Configuration

**Optional: faster free-form phrases.** Get a key at [Google AI Studio](https://aistudio.google.com/apikey) and put it in `~/vibedive/src/.env`:

```
GEMINI_API_KEY=your-key
```

Without it Claude handles those phrases, only more slowly.

Settings are in `~/.config/vibedive/config.toml`. Run `vibedive help` for other commands and `vibedive log` to see what it heard.

**Language.** The installer asks which one you want, press Enter for English. The speech models take about 235 MB for English and 280 MB for Russian, and only the chosen language is downloaded. `~/vibedive/install.sh en` or `~/vibedive/install.sh ru` skips the question and also switches later.

## Privacy

- **Audio never leaves your computer.**
- **Google** receives free-form phrases if Gemini is configured. By default this includes short button labels and the names and descriptions of learned commands. In the `[gemini]` section, `screen = "off"` sends only the phrase without either kind of context. `enabled = false` disables Gemini, not Claude. If the microphone stays on, this applies to everything it hears; while you hold the key, only to what you say then.
- **Claude** gets the phrase, a screenshot and button names when a task needs more than one command.
- **Unknown site names** are opened through a DuckDuckGo search.
- **Recognised phrases** are logged locally by default. Set `log_phrases = false` and restart to hide phrase text in the log and disable the diary. Existing files are not deleted.

VibeDive controls your mouse and keyboard, and commands written in Evolution mode run with your user's rights. Read them before relying on them.

## Limitations

- One language at a time.
- [Compare four offline recognizers](docs/benchmark.md) on the same 64 synthetic clips. This small, reproducible test is separate from the earlier experiments below.
- English recognition has not been tried in everyday use yet. On 223 recordings of real people from the [SLURP](https://github.com/pswietojanski/slurp) dataset (volume, music, time), 96% led to the same command as the exact transcript, and in 73% the details matched too: song and artist names are often misheard. With synthetic voices, 82% of 480 phrases gave exactly the right action: about 90% for clear American voices, 71% for non-native speakers. Some corrections were tuned on those synthetic phrases.
- Hyprland only. Voice sessions in a terminal window need kitty.
- Tested on one laptop with one monitor and Brave. Chromium and Chrome are supported but untested.
- Attaching to open Claude Code sessions relies on its internal files, so an update can break it.

Bug reports are welcome. Please include the output of `vibedive check`, and remove anything private from `vibedive log` first.

## Development

Edit `src/vibedive/` directly. There is one shared engine, with English commands, prompts and speech in `en/` and a separate Russian language pack in `ru/`. English is the default installation. No code generation or second checkout is needed.

From the repository root, with [uv](https://docs.astral.sh/uv/) installed:

```bash
cd src
uv venv --allow-existing -p 3.12 .venv
uv pip install -p .venv/bin/python -r requirements.txt
tests/run.sh en     # English
tests/run.sh        # both suites, sequentially
```

GitHub Actions runs both suites on every push and pull request. No live microphone or API key is needed for unit tests. For voice tests on a hidden Hyprland desktop, see [Testing](docs/guide.md#testing).

## Credits and license

[MIT](LICENSE). Input goes through the Wayland client from [hypruse](https://github.com/IlyasKhallouki/hypruse) (MIT, included in `src/vibedive/vendor`).

Models are downloaded separately under their own terms:

- **English.** Recognition: [GigaAM v4](https://github.com/salute-developers/GigaAM), MIT, converted to int8 ONNX by the [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) project. It also knows Russian; the installer switches its Russian letters off. Voice: Piper “kristin”, public domain.
- **Russian.** Recognition: GigaAM v3, MIT. Voice: Piper “irina”, trained on [RHVoice](https://github.com/RHVoice/RHVoice) data; its model card lists the dataset license as unknown.

VibeDive is an independent project, not affiliated with Anthropic, Google or Hyprland.
