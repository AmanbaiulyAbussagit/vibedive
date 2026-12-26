# VibeDive: notes for developers

## Files
- `vibedive/daemon.py`: everything together: the queue of phrases, questions, sleep, Claude mode. Controlled by lines in the FIFO `$XDG_RUNTIME_DIR/vibedive/ctl`.
- `ears.py`, `level.py`, `echo.py`, `voice.py`: recognition, microphone level, echo cancellation, speech.
- `grammar.py`, `names.py`: commands without a neural network. `decide.py`: the fast Gemini model. `pilot.py` + `task.py`: Claude with the screen. `dialog.py`: a conversation with Claude Code.
- `sessions.py`, `live.py`: open and saved Claude Code sessions, and talking to one in a terminal.
- `learn.py`, `teach.py`: learned commands, the diary of phrases, lessons, Evolution mode.
- `desk.py`, `keys.py`, `act.py`, `ax.py`: windows, input, actions, buttons through AT-SPI. `safety.py`: what to ask about.
- `panel.py`, `sketch.py` + `overlay/`: the Quickshell pill and drawing. `config.py`: settings.
- `bin/vibedive`: the launcher. `install/setup.py`: install, uninstall, check. `../install.sh`: selects an edition.

## Languages
- Short labels stand as a pair in the code: `tr("Готово", "Done")`. Everything big is in `vibedive/ru` and `vibedive/en`, in files of the same names; `pack("grammar")` fetches them.
- A new phrase or label goes in both languages at once; `tests/test_lang.py` checks this.
- `lang.py`, `text.py`, `config.py` and the `__init__` of the languages use only the standard library: the installer reads them before `.venv` exists.

## Things that are easy to break
- Never open a session that is already running in a terminal in a second process, and never type `/model` or `/effort` into it: they change the user's settings.
- Session files in `~/.claude/sessions` are internal to Claude Code: look there first when an update breaks attaching.
- Nothing is typed or clicked on a locked screen, otherwise the text goes into the password field.
- Only a clear “yes” is consent (`Daemon.confirm`). Labels of elements are read from the screen, not taken from the model.
- The program starts in a third of a second and recognition in 1.5 s, so `bin/vibedive` starts recording first and passes the sound on.
- The pill lies on top of windows: `Hands.uncover` lets a click through it.
- An overloaded microphone looks like endless speech; `level.py` lowers it. Check hearing aloud with `AIR=1 tests/e2e.py`, synthetic sound does not show this.

## Tests
- `tests/run.sh`: unit tests in both languages. `tests/test_daemon.py` covers the whole way of a phrase with a fake screen, voice and models: test new behavior there first.
- End-to-end groups run only on the hidden desktop (`tests/nest.sh`), one at a time, about 1.5 GB each. See `../docs/guide.md`, Testing.
- The video: `tools/demo/record.py` films, `tools/demo/render.py` cuts.
