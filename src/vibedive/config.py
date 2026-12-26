"""Settings: ~/.config/vibedive/config.toml over the default values."""

from __future__ import annotations

import os
import re
import shlex
import tomllib

HOME = os.path.expanduser("~")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = f"{HOME}/.config/vibedive/config.toml"
RUN = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), os.environ.get("VIBEDIVE_NAME", "vibedive"))
STATE = os.path.join(os.environ.get("XDG_STATE_HOME", f"{HOME}/.local/state"), os.environ.get("VIBEDIVE_NAME", "vibedive"))

DEFAULT = {
    "language": "",                  # ru | en: commands, voice and texts; empty: as in the system
    "listen": {
        "sleep_after": 120,          # seconds of silence before the microphone turns off
        "sleep_after_claude": 420,   # the same in a conversation with Claude
        "exit_after": 300,           # after going to sleep: unload from memory (starting again takes about a third of a second)
        "pause_command": 180,        # ms of silence after a complete command
        "pause_phrase": 700,         # ms of silence after an ordinary phrase
        "pause_claude": 1000,        # ms of silence in a conversation with Claude: there is time to think
        "threads": 4,
        "echo_cancel": True,         # subtract the sound of the speakers, so that you can interrupt by voice
    },
    "voice": {"enabled": True, "name": "", "speed": 1.15},      # an empty name means the default voice (VOICE in vibedive/en/speech.py)
    "pilot": {"model": "sonnet", "effort": "low", "image": "auto", "web": True, "speculate": True},
    # an empty model and effort mean the same as in the settings of Claude Code; folder is where a conversation starts
    # api_key: take ANTHROPIC_API_KEY from the environment; otherwise Claude Code works the way you signed in to it
    # read: how many characters of an answer to read aloud when talking to a session in a terminal, the rest is on the screen
    "claude": {"model": "", "mode": "auto", "effort": "", "folder": "", "read": 350, "api_key": False},
    # screen: buttons: the quick model only sees the short names of buttons; all: links and lists as well; off: nothing
    "gemini": {"enabled": True, "screen": "buttons", "keys": [f"{ROOT}/.env"]},
    "learn": {"habits": True},       # notice repetitions: remember them by itself or offer to
    "browser": "",
    "projects": "",                  # the folder with projects; empty: find it (find_projects)
    "names": {},                     # your own words: "work" = "https://…" or the name of an app
    "log_phrases": True,
}


def xdg(name: str, default: str) -> str:
    """A folder of the user: the system may have given it a name in another language."""
    try:
        with open(os.path.join(os.environ.get("XDG_CONFIG_HOME") or f"{HOME}/.config", "user-dirs.dirs"), encoding="utf-8") as f:
            m = re.search(rf'^XDG_{name}_DIR="(.+)"', f.read(), re.M)
    except OSError:
        m = None
    return m[1].replace("$HOME", HOME).rstrip("/") if m else f"{HOME}/{default}"


def find_language(chosen: str = "") -> str:
    """The language of the assistant: VIBEDIVE_LANG, the language setting, otherwise the language of the system. Anything but Russian is English."""
    for v in (os.environ.get("VIBEDIVE_LANG"), chosen, *(os.environ.get(k) for k in ("LC_ALL", "LC_MESSAGES", "LANG"))):
        if v:
            return "ru" if v.lower().startswith("ru") else "en"
    return "en"


def find_projects(chosen: str = "") -> str:
    """Where the projects are: from the settings, otherwise the first of the usual folders that exists."""
    if chosen:
        return os.path.expanduser(chosen).rstrip("/")
    known = [xdg("PROJECTS", "Проекты"), *(f"{HOME}/{d}" for d in ("Проекты", "Projects", "projects", "dev", "code", "src"))]
    return next((d for d in known if d != HOME and os.path.isdir(d)), f"{HOME}/Projects")


def tied(cmd: list[str]) -> list[str]:
    """The child process will close together with the assistant, even if the assistant is killed."""
    return ["setpriv", "--pdeathsig", "TERM", "--", *cmd]


def load() -> dict:
    cfg = {k: dict(v) if isinstance(v, dict) else v for k, v in DEFAULT.items()}
    try:
        with open(os.environ.get("VIBEDIVE_CONFIG", PATH), "rb") as f:
            user = tomllib.load(f)
    except FileNotFoundError:
        user = {}
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    cfg["mic_cmd"] = shlex.split(os.environ["VIBEDIVE_MIC_CMD"]) if os.environ.get("VIBEDIVE_MIC_CMD") else None
    cfg["speaker_cmd"] = shlex.split(os.environ["VIBEDIVE_SPEAKER_CMD"]) if os.environ.get("VIBEDIVE_SPEAKER_CMD") else None
    cfg["language"] = find_language(str(cfg["language"]))
    cfg["skills"] = os.path.join(os.path.dirname(os.environ.get("VIBEDIVE_CONFIG", PATH)), "skills" if cfg["language"] == "ru" else "skills-" + cfg["language"])
    if os.environ.get("VIBEDIVE_BROWSER"):
        cfg["browser"] = os.environ["VIBEDIVE_BROWSER"]
    return cfg


try:
    _cfg = load()
    LANG, PROJECTS = _cfg["language"], find_projects(_cfg["projects"])
except (OSError, ValueError):                              # the start will show the error in the settings
    LANG, PROJECTS = find_language(), find_projects()
