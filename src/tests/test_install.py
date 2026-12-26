"""Installing and uninstalling in a fake home folder: the real settings are not touched."""
import hashlib
import importlib.util
import json
import os
import struct
import sys
import tarfile
import tomllib

import pytest

from vibedive import level as real
from vibedive.lang import tr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUA = 'hl.config({ general = { gaps_in = 0 } })\nhl.bind("CTRL + SPACE", hl.dsp.global("x:y"))\n'
FLAGS = "--password-store=gnome-libsecret\n--profile-directory=Default\n"


@pytest.fixture
def s(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    os.makedirs(tmp_path / ".config/hypr")
    (tmp_path / ".config/hypr/hyprland.lua").write_text(LUA)
    os.chmod(tmp_path / ".config/hypr/hyprland.lua", 0o600)
    (tmp_path / ".config/brave-origin-flags.conf").write_text(FLAGS)
    spec = importlib.util.spec_from_file_location("setup_vibedive", f"{ROOT}/install/setup.py")
    m = importlib.util.module_from_spec(spec)
    from unittest.mock import patch
    with patch("shutil.which", side_effect=lambda app: "/bin/brave-origin" if app == "brave-origin" else None):
        spec.loader.exec_module(m)
    m.fake = {"a11y": False, "errors": [], "binds": [], "calls": []}

    def out(*a):
        m.fake["calls"].append(a)
        if a[0] == "busctl":
            if a[2] == "set-property":
                m.fake["a11y"] = a[-1] == "true"
            return "b " + str(m.fake["a11y"]).lower()
        if a[:3] == ("hyprctl", "-j", "binds"):
            return json.dumps(m.fake["binds"])
        if a[:3] == ("hyprctl", "-j", "configerrors"):
            return json.dumps(m.fake["errors"] if m.BEGIN in m.read(m.HYPR) else [""])
        return ""
    monkeypatch.setattr(m, "out", out)
    monkeypatch.setattr(m, "venv_ok", lambda: True)
    monkeypatch.setattr(m, "brave_ready", lambda: None)
    monkeypatch.setattr(m, "PROGRAMS", {})
    monkeypatch.setattr(m, "FILES", {k: {} for k in m.FILES})      # otherwise in a folder without models the test would download them
    monkeypatch.setattr(m, "PACKS", {k: {} for k in m.PACKS})
    monkeypatch.setattr(m, "level", FakeMic(str(tmp_path / "mic.json")))
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    return m


class FakeMic:
    """A microphone at 100% with a background of 0.1. The real one is not touched in tests."""
    LOUD = real.LOUD

    def __init__(self, note):
        self.v, self.note, self.muted = 1.0, note, False

    def volume(self): return self.v, self.muted
    def measure(self): return 0.1 * self.v ** 3

    def lower(self, floor):
        was, self.v = self.v, real.fit(self.v, floor)
        self.was = was
        return was, self.v

    def restore(self):
        self.v, was = getattr(self, "was", self.v), getattr(self, "was", None)
        return was


def test_overloaded_mic_is_lowered_and_put_back(s, capsys):
    s.install()
    assert 0.3 < s.level.v < 0.45 and "100% → " in capsys.readouterr().out
    v = s.level.v
    s.install()
    assert s.level.v == v                                  # the second time it is fine already
    s.uninstall()
    assert s.level.v == 1.0


def test_muted_or_silent_mic_is_reported(s, capsys):
    s.level.muted = True
    assert s.mic() is False and tr("выключен", "is off") in capsys.readouterr().out
    s.level.muted, s.level.measure = False, lambda: 0.0
    assert s.mic(fix=True) is False and tr("молчит", "silent") in capsys.readouterr().out and s.level.v == 1.0


def test_how_much_to_lower():
    assert real.fit(1.0, 0.1) == 0.37 and real.fit(1.0, 0.23) == 0.28
    assert real.fit(0.35, 0.005) == 0.35 and real.fit(0.3, 0.3) == 0.25 and real.fit(0.1, 0.3) == 0.1 and real.fit(0.5, 0) == 0.5


def test_install_twice_then_undo(s):
    assert s.install() == 0
    text = s.read(s.HYPR)
    assert text.startswith(LUA) and text.count(s.BEGIN) == 1 and text.count("ALT + SPACE") == 2
    assert s.read(s.FLAGS) == FLAGS + s.FLAG + "\n" and s.fake["a11y"] and os.path.realpath(s.LINK) == f"{ROOT}/bin/vibedive"
    assert s.read(json.loads(s.read(s.STATE))["hypr_backup"]) == LUA
    assert s.install() == 0 and s.read(s.HYPR) == text and s.read(s.FLAGS).count(s.FLAG) == 1      # the second time nothing is added
    assert s.uninstall() == 0
    assert s.read(s.HYPR) == LUA and s.read(s.FLAGS) == FLAGS and s.fake["a11y"] is False
    assert not os.path.lexists(s.LINK) and not os.path.exists(s.STATE) and os.stat(s.HYPR).st_mode & 0o777 == 0o600


def test_undo_keeps_later_edits(s):
    s.install()
    with open(s.HYPR, "a") as f:
        f.write("-- my edit\n")
    s.uninstall()
    assert s.read(s.HYPR) == LUA + "-- my edit\n"


def test_update_replaces_block_in_place(s):
    s.install()
    text = s.read(s.HYPR)
    s.replace(s.HYPR, text.replace("vibedive press", "vibedive previous") + "-- my edit\n")
    assert s.install() == 0
    new = s.read(s.HYPR)
    assert new.count(s.BEGIN) == 1 and "vibedive previous" not in new and "-- my edit\n" in new and new.startswith(LUA)


def test_hyprland_complains(s):
    s.fake["errors"] = ["line 5: oops"]
    assert s.install() == 1 and s.read(s.HYPR) == LUA


def test_bad_block_never_written(s, monkeypatch):
    monkeypatch.setattr(s, "config_ok", lambda text: s.BEGIN not in text)
    assert s.install() == 1 and s.read(s.HYPR) == LUA and ("hyprctl", "reload") not in s.fake["calls"]


def test_key_taken(s):
    s.fake["binds"] = [{"modmask": 8, "key": "Space"}]
    assert s.install() == 1 and s.read(s.HYPR) == LUA


def test_foreign_vibedive_command(s):
    os.makedirs(os.path.dirname(s.LINK))
    with open(s.LINK, "w") as f:
        f.write("not ours")
    assert s.install() == 1 and s.read(s.LINK) == "not ours" and s.read(s.HYPR) == LUA


def test_another_copy_gives_way(s, tmp_path):
    """Two copies of VibeDive in different folders: the one installed last works."""
    for f in ("bin/vibedive", "install/setup.py"):
        (tmp_path / "other" / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "other" / f).write_text("")
    os.makedirs(os.path.dirname(s.LINK))
    os.symlink(tmp_path / "other/bin/vibedive", s.LINK)
    assert s.install() == 0 and os.path.realpath(s.LINK) == f"{ROOT}/bin/vibedive" and (s.LINK, "quit") in s.fake["calls"]
    assert (tmp_path / "other/bin/vibedive").exists() and s.read(s.HYPR).count(s.BEGIN) == 1


def test_link_to_a_deleted_copy(s, tmp_path):
    os.makedirs(os.path.dirname(s.LINK))
    os.symlink(tmp_path / "deleted/bin/vibedive", s.LINK)
    assert s.install() == 0 and os.path.realpath(s.LINK) == f"{ROOT}/bin/vibedive"


def test_accessibility_was_on(s):
    s.fake["a11y"] = True
    s.install()
    s.uninstall()
    assert s.fake["a11y"] is True


def test_no_final_newline(s):
    s.replace(s.HYPR, LUA.rstrip("\n"))
    s.replace(s.FLAGS, FLAGS.rstrip("\n"))
    s.install()
    assert "\n" + s.BEGIN in s.read(s.HYPR) and s.FLAG in s.read(s.FLAGS).splitlines()
    s.uninstall()
    assert s.read(s.HYPR).rstrip("\n") == LUA.rstrip("\n") and s.read(s.FLAGS).rstrip("\n") == FLAGS.rstrip("\n")


def test_check_runs(s):
    s.install()
    assert s.check() in (0, 1)


@pytest.mark.parametrize("args, mine", [
    ("/opt/brave-origin-bin/brave --ozone-platform-hint=auto", True),
    ("/opt/brave-origin-bin/brave --type=renderer --lang=ru", False),
    ("/opt/brave-origin-bin/brave --headless --user-data-dir=/tmp/x", False),
    ("/opt/brave-origin-bin/chrome_crashpad_handler --monitor-self", False),
    ("/bin/bash /opt/brave-origin-bin/brave-origin", False),
])
def test_only_the_users_browser_counts(s, args, mine):
    assert s.main_brave(args) is mine


# ── the language ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["", "[voice]\nspeed = 1.2\n", "# заметка\nbrowser = \"firefox\"\n\n[names]\nlanguage = \"так назвала сайт\"\n", "language = 'ru'   # мой язык\n[voice]\nenabled = false\n",
                                  "log_phrases = true"])
def test_language_changes_one_line(s, text):
    new = s.with_language(text, "en")
    was, now = tomllib.loads(text), tomllib.loads(new)
    assert now == {**was, "language": "en"} and s.with_language(new, "en") == new
    assert tomllib.loads(s.with_language(new, "ru")) == {**was, "language": "ru"} and all(x in new for x in text.splitlines() if "language = 'ru'" not in x)


def test_switch_downloads_first(s, monkeypatch, capsys):
    os.makedirs(os.path.dirname(s.CONFIG), exist_ok=True)
    with open(s.CONFIG, "w") as f:
        f.write("[voice]\nspeed = 1.3\n")
    order = []
    monkeypatch.delenv("VIBEDIVE_LANG", raising=False)
    monkeypatch.setattr(s, "missing_models", lambda lang: ["x"])
    monkeypatch.setattr(s, "get_models", lambda lang: order.append((lang, "language" in s.read(s.CONFIG))))
    monkeypatch.setattr(sys, "argv", ["setup.py", "language", "English"])
    assert s.language() == 0 and order == [("en", False)] and tomllib.loads(s.read(s.CONFIG)) == {"language": "en", "voice": {"speed": 1.3}}
    assert (f"{ROOT}/bin/vibedive", "restart") in s.fake["calls"] and "answers in English" in capsys.readouterr().out
    monkeypatch.setattr(s, "get_models", lambda lang: (_ for _ in ()).throw(OSError("нет сети")))
    monkeypatch.setattr(sys, "argv", ["setup.py", "language", "ru"])
    with pytest.raises(OSError):
        s.language()
    assert tomllib.loads(s.read(s.CONFIG))["language"] == "en"      # the models did not download: the language stays as it was
    monkeypatch.setattr(sys, "argv", ["setup.py", "language", "fr"])
    assert s.language() == 2


def test_switch_keeps_broken_settings(s, monkeypatch, capsys):
    os.makedirs(os.path.dirname(s.CONFIG), exist_ok=True)
    with open(s.CONFIG, "w") as f:
        f.write("[voice\nspeed = 1.3\n")
    assert s.set_language("en") is False and s.read(s.CONFIG) == "[voice\nspeed = 1.3\n" and "ошибка" in capsys.readouterr().out


def test_fresh_settings_name_the_language(s):
    s.install()
    assert tomllib.loads(s.read(s.CONFIG)) == {"language": "ru", **{k: {} for k in ("listen", "voice", "gemini", "claude", "learn", "names")}}
    os.remove(s.CONFIG)
    assert s.set_language("en") and "VibeDive settings" in s.read(s.CONFIG)


def choose(s, monkeypatch, *argv):
    """vibedive install as a person runs it: what it started again with, or the exit code."""
    monkeypatch.delenv("VIBEDIVE_LANG", raising=False)
    monkeypatch.setattr(sys, "argv", ["setup.py", "install", *argv])

    def execve(path, args, env):
        raise SystemExit(f"{args[-1]} {env['VIBEDIVE_LANG']}")
    monkeypatch.setattr(os, "execve", execve)
    try:
        return s.install_language()
    except SystemExit as e:
        return e.code


def test_default_english_and_explicit_russian(s, monkeypatch):
    monkeypatch.setattr(s, "LANG", "en")                    # an English system
    assert choose(s, monkeypatch) == 0 and choose(s, monkeypatch, "ru") == "ru ru"
    monkeypatch.setattr(s, "LANG", "ru")
    os.makedirs(os.path.dirname(s.CONFIG), exist_ok=True)
    with open(s.CONFIG, "w") as f:
        f.write("[voice]\nspeed = 1.3\n")                   # settings left by the English edition
    assert choose(s, monkeypatch, "en") == "en en" and choose(s, monkeypatch, "fr") == 2
    assert choose(s, monkeypatch) == 0 and "language" not in s.read(s.CONFIG)
    assert choose(s, monkeypatch, "ru") == 0
    assert tomllib.loads(s.read(s.CONFIG)) == {"language": "ru", "voice": {"speed": 1.3}} and (f"{ROOT}/bin/vibedive", "restart") in s.fake["calls"]


@pytest.mark.parametrize("said, runs", [("\n", "install en"), ("1\n", "install en"), ("2\n", "install ru"), ("en", "install en"), ("ru", "install ru"), ("fr", ""), (None, "install en")])
def test_common_installer(tmp_path, said, runs):
    """../install.sh starts the edition that was chosen. Enter is English."""
    import pty
    import shutil
    import subprocess
    shutil.copy(f"{ROOT}/../install.sh", tmp_path)
    launcher = tmp_path / "src/bin/vibedive"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(f'#!/bin/sh\necho "$*" > "{tmp_path}/ran"\n')
    launcher.chmod(0o755)
    typed = bool(said and said.endswith("\n"))
    us, them = pty.openpty()
    if typed:
        os.write(us, said.encode())
    p = subprocess.run([str(tmp_path / "install.sh"), *([said] if said and not typed else [])], stdin=them if typed else subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    os.close(us), os.close(them)
    ran = tmp_path / "ran"
    assert (ran.read_text().strip() if ran.exists() else "") == runs and p.returncode == (0 if runs else 2) and ("Choose" in p.stdout) is typed


def test_archive_is_checked(s, tmp_path, monkeypatch):
    """A wrong or damaged archive does not take the place of a model."""
    src = tmp_path / "make/pack"
    os.makedirs(src / "test_wavs")
    (src / "a.onnx").write_bytes(b"model")
    (src / "tokens.txt").write_text("a 1")
    (src / "test_wavs/0.wav").write_bytes(b"x")
    with tarfile.open(tmp_path / "pack.tar.bz2", "w:bz2") as t:
        t.add(src, "pack")
    good = hashlib.sha256(b"model").hexdigest()
    root = tmp_path / "root"
    monkeypatch.setattr(s, "ROOT", str(root))
    monkeypatch.setattr(s, "FILES", {"": {}, "en": {}})
    monkeypatch.setattr(s, "fetch", lambda url, dst, want="": __import__("shutil").copy(url, dst))
    monkeypatch.setattr(s, "PACKS", {"en": {"voice": (str(tmp_path / "pack.tar.bz2"), {"a.onnx": "0" * 64}, ["tokens.txt"])}})
    with pytest.raises(SystemExit):
        s.get_models("en")
    assert s.missing_models("en") == ["voice/a.onnx", "voice/tokens.txt"] and os.listdir(root / "models") == []
    monkeypatch.setattr(s, "PACKS", {"en": {"voice": (str(tmp_path / "pack.tar.bz2"), {"a.onnx": good}, ["tokens.txt"])}})
    s.get_models("en")
    assert not s.missing_models("en") and sorted(os.listdir(root / "models/voice")) == ["a.onnx", "tokens.txt"]


def test_russian_letters_are_switched_off(s, tmp_path):
    """In the last layer of the two-language model only the numbers of the Russian pieces change."""
    (tmp_path / "tokens.txt").write_text("<unk> 0\n▁th 1\n▁при 2\ner 3\nЁ 4\n<blk> 1024\n", encoding="utf-8")
    mark, was = b"\x42\x10joint_net.1.bias\x4a\x84\x20", [i / 8 for i in range(1025)]
    (tmp_path / "joiner.onnx").write_bytes(b"start" + mark + struct.pack("<1025f", *was) + b"end")
    s.latin_only(str(tmp_path))
    data = (tmp_path / "joiner.onnx").read_bytes()
    assert data.startswith(b"start" + mark) and data.endswith(b"end") and len(data) == 5 + len(mark) + 4100 + 3
    now = struct.unpack("<1025f", data[5 + len(mark):-3])
    assert [i for i in range(1025) if now[i] != was[i]] == [2, 4] and now[2] == now[4] == -10000


@pytest.mark.parametrize('issue', ['conflict', 'missing', 'reload', 'invalid'])
def test_failed_install_keeps_desktop(s, issue):
    if issue == 'conflict':
        s.fake['binds'] = [{'modmask': 8, 'key': 'space'}]
    elif issue == 'missing':
        os.remove(s.HYPR)
    elif issue == 'reload':
        s.fake['errors'] = ['bad config']
    else:
        os.makedirs(os.path.dirname(s.CONFIG))
        s.replace(s.CONFIG, '[oops')
    old = s.read(s.CONFIG)
    assert s.install() == 1
    assert s.read(s.CONFIG) == old and s.read(s.FLAGS) == FLAGS
    assert not os.path.lexists(s.LINK) and not os.path.exists(s.STATE)
    assert not s.fake['a11y'] and s.level.v == 1.0
    assert s.read(s.HYPR) == ('' if issue == 'missing' else LUA)


def test_failure_after_mic_rolls_back(s, monkeypatch):
    original = s.mic
    def fail(fix):
        original(fix)
        assert s.fake['a11y'] and s.FLAG in s.read(s.FLAGS) and s.level.v < 1
        raise OSError('late failure')
    monkeypatch.setattr(s, 'mic', fail)
    with pytest.raises(OSError, match='late failure'):
        s.install()
    assert not s.fake['a11y'] and s.level.v == 1
    assert s.read(s.HYPR) == LUA and s.read(s.FLAGS) == FLAGS
    assert not any(os.path.lexists(path) for path in (s.LINK, s.STATE, s.CONFIG))


def test_custom_shortcut(s, tmp_path, monkeypatch):
    template = s.template
    custom = tmp_path / 'shortcut.lua'
    custom.write_text(s.read(template('hyprland.lua')).replace('ALT + SPACE', 'CTRL + F12'))
    monkeypatch.setattr(s, 'template', lambda name: str(custom) if name == 'hyprland.lua' else template(name))
    s.fake['binds'] = [{'modmask': 4, 'key': 'f12'}]
    assert s.install() == 1
    s.fake['binds'] = [{'modmask': 8, 'key': 'Space'}]
    assert s.install() == 0
    assert 'hl.bind("F12", vibediveRelease' in s.read(s.HYPR)


@pytest.mark.parametrize('again', [False, True])
def test_changed_browser(s, tmp_path, again):
    assert s.install() == 0
    first = s.FLAGS
    s.FLAGS = str(tmp_path / '.config/chromium-flags.conf')
    original = '--another\n' + ('' if again else s.FLAG + '\n')
    s.replace(s.FLAGS, original)
    if again:
        assert s.install() == 0 and s.FLAG in s.read(s.FLAGS)
    assert s.uninstall() == 0
    assert s.read(first) == FLAGS and s.read(s.FLAGS) == original


def test_legacy_state_does_not_guess_browser(s):
    s.save({'flag_added': True})
    s.replace(s.FLAGS, FLAGS + s.FLAG + '\n')
    s.uninstall()
    assert s.FLAG in s.read(s.FLAGS)
