#!/usr/bin/env python3
"""Setting up VibeDive and undoing it: vibedive install [ru | en] | vibedive uninstall | vibedive check.

What is changed, and put back by uninstall:
  ~/.local/bin/vibedive                a link to the launcher
  ~/.config/hypr/hyprland.lua          the “vibedive” block at the end: Alt+Space
  ~/.config/brave-origin-flags.conf    the flag with which the browser exposes the buttons of pages (or brave-, chromium-, chrome-flags.conf)
  org.a11y.Status IsEnabled            the common accessibility switch: without it apps do not expose their buttons
  the microphone level                 only if it is overloaded: the background is louder than speech
"""

from __future__ import annotations

from contextlib import ExitStack
import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, ROOT)
from vibedive import level  # noqa: E402
from vibedive.lang import LANG, tr  # noqa: E402

HOME = os.path.expanduser("~")
LINK = f"{HOME}/.local/bin/vibedive"
HYPR = f"{HOME}/.config/hypr/hyprland.lua"
BROWSERS = [("brave-origin", "brave-origin", "brave"), ("brave", "brave", "brave"), ("chromium", "chromium", "chromium"),
            ("google-chrome-stable", "chrome", "chrome")]      # the command, the beginning of the name of the flags file, the name of the process
BROWSER, _flags, BROWSER_PROC = next((b for b in BROWSERS if shutil.which(b[0])), BROWSERS[0])
FLAGS = f"{HOME}/.config/{_flags}-flags.conf"
CONFIG = f"{HOME}/.config/vibedive/config.toml"
STATE = f"{os.environ.get('XDG_STATE_HOME') or HOME + '/.local/state'}/vibedive/install.json"
FLAG = "--force-renderer-accessibility=basic"
BEGIN, END = "-- >>> vibedive", "-- <<< vibedive"
A11Y = ("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status", "IsEnabled")

HF = "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-ctc-punct-giga-am-v3-russian-2025-12-16/resolve/main"
GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
FILES = {   # a file in models/: where it comes from, sha256
    "": {"silero_vad.onnx": (f"{GH}/asr-models/silero_vad.onnx", "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6")},
    "ru": {
        "giga-am-v3/model.int8.onnx": (f"{HF}/model.int8.onnx", "d5fea8df94263c285e54b21e5774b707c707192d3bdbeffd7b1eb07fb6743b35"),
        "giga-am-v3/tokens.txt": (f"{HF}/tokens.txt", "142de7570b3de5b3035ce111a89c228e80e6085273731d944093ddf24fa539cd"),
        "giga-am-v3/LICENSE": (f"{HF}/LICENSE", "f00de6715714c7a63d08639cdbfaa40224eefc407302614bd19f1a8b98c875aa")},
    "en": {},
}
PACKS = {   # a folder in models/: the archive, the sha256 of the main files, what else is needed from it
    "ru": {"irina": (f"{GH}/tts-models/vits-piper-ru_RU-irina-medium.tar.bz2", {
        "ru_RU-irina-medium.onnx": "44c31fdb9de753d25380b558effb84f250d98acb2cc0971fea78ec40eda98cdd"}, ["tokens.txt", "espeak-ng-data"])},
    "en": {"giga-am-v4": (f"{GH}/asr-models/sherpa-onnx-nemo-transducer-punct-giga-am-v4-ru-en-2026-11-28.tar.bz2", {
        "encoder.int8.onnx": "fb46dc31e87e4984dae9a2505dceb2cb9bf7b45dc12992dd09425dc0a773ce9d",
        "decoder.onnx": "af4b2b18119edd8886f7f1707e425fdf6d33b04fecee10694946c097b75073d2",
        "joiner.onnx": "5dd00da87105cefba92ee239a04d6e1fdb8b22c3e8240223aa435da732828aee",
        "tokens.txt": "4af4f59269ff664ea6a55838b12fa0cb5e07bd5e019202b4d38b3fbc9275e923"}, []),
           "kristin": (f"{GH}/tts-models/vits-piper-en_US-kristin-medium.tar.bz2", {
        "en_US-kristin-medium.onnx": "f9a5c375c70ddc33ccdb3969c76a4d7cc5255ac08119a312b0034a1d07041be6"}, ["tokens.txt", "espeak-ng-data"])},
}
SIZE = {"ru": 280, "en": 235}                              # how much to download, MB
LANGUAGES = {"ru": "ru", "russian": "ru", "русский": "ru", "по-русски": "ru", "en": "en", "english": "en", "английский": "en", "по-английски": "en"}
PROGRAMS = {"xdg-open": "xdg-utils", "xdg-settings": "xdg-utils", "hyprctl": "hyprland", "qs": "quickshell", "grim": "grim", "pw-record": "pipewire-audio", "pw-play": "pipewire-audio", "wpctl": "wireplumber", "gtk-launch": "gtk3", "notify-send": "libnotify", "claude": "Claude Code"}


def line(ok: bool | None, text: str, fix: str = "") -> bool:
    print({True: "✓", False: "✗", None: "•"}[ok], text + (f"\n    {fix}" if fix and not ok else ""))
    return bool(ok)


def out(*argv: str) -> str:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=15).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def replace(path: str, text: str) -> None:
    """Replace the whole file: a reader sees either the old one or the new one."""
    path = os.path.realpath(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".vibedive-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def backup(path: str) -> str:
    base = os.path.dirname(STATE) + "/backup"
    d = f"{base}/vibedive-{dt.date.today():%Y%m%d}"
    os.makedirs(d, exist_ok=True)
    dst, n = f"{d}/{os.path.basename(path)}", 2
    while os.path.exists(dst):
        dst, n = f"{d}/{os.path.basename(path)}.{n}", n + 1
    shutil.copy2(path, dst)
    return dst


def load() -> dict:
    return json.loads(read(STATE) or "{}")


def save(st: dict) -> None:
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    replace(STATE, json.dumps(st, ensure_ascii=False, indent=1))


# ── models and the environment ───────────────────────────────────────────────────────
def sha(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url: str, dst: str, want: str = "") -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = dst + ".part"
    with urllib.request.urlopen(url, timeout=30) as r, open(part, "wb") as f:
        size, got = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            got += len(chunk)
            if size > 5 << 20 and sys.stdout.isatty():
                print(f"\r  {os.path.basename(dst)}: {got * 100 // size} %", end="", flush=True)
    if size > 5 << 20 and sys.stdout.isatty():
        print()
    if want and sha(part) != want:
        os.remove(part)
        raise SystemExit(tr(f"✗ Файл {os.path.basename(dst)} скачался другим, чем ожидалось. Установка остановлена.", f"✗ The file {os.path.basename(dst)} is not what was expected. Installation stopped."))
    os.replace(part, dst)


def missing_models(lang: str = LANG) -> list[str]:
    need = [*FILES[""], *FILES[lang], *(f"{d}/{f}" for d, (_, main, more) in PACKS[lang].items() for f in (*main, *more))]
    return [f for f in need if not os.path.exists(f"{ROOT}/models/{f}")]


def get_models(lang: str = LANG) -> None:
    lost = missing_models(lang)
    for f, (url, want) in (FILES[""] | FILES[lang]).items():
        if f in lost:
            fetch(url, f"{ROOT}/models/{f}", want)
    for d, (url, main, _) in PACKS[lang].items():
        if not any(f.startswith(d + "/") for f in lost):
            continue
        os.makedirs(f"{ROOT}/models", exist_ok=True)
        with tempfile.TemporaryDirectory(dir=f"{ROOT}/models") as tmp:
            fetch(url, f"{tmp}/{d}.tar.bz2")
            with tarfile.open(f"{tmp}/{d}.tar.bz2") as t:
                t.extractall(f"{tmp}/x", filter="data")
            src = os.path.dirname(next(iter(glob.glob(f"{tmp}/x/*/{next(iter(main))}")), ""))
            if not src or any(sha(f"{src}/{f}") != want for f, want in main.items()):
                raise SystemExit(tr(f"✗ Архив {d} скачался другим, чем ожидалось. Установка остановлена.", f"✗ The archive {d} is not what was expected. Installation stopped."))
            shutil.rmtree(f"{src}/test_wavs", ignore_errors=True)
            for f in glob.glob(f"{src}/*.py") + glob.glob(f"{src}/*.sh"):
                os.remove(f)
            if d == "giga-am-v4":
                latin_only(src)
            if os.path.isdir(f"{ROOT}/models/{d}"):
                shutil.rmtree(f"{ROOT}/models/{d}")
            shutil.move(src, f"{ROOT}/models/{d}")


def latin_only(d: str) -> None:
    """GigaAM v4 knows two languages and sometimes writes English with an accent in Russian letters. We make those letters impossible:
    in the last layer of the model every piece of a word has a number for how likely it is by itself."""
    mark = b"\x42\x10joint_net.1.bias\x4a\x84\x20"         # the name of the layer and the length, with 1025 numbers right after them
    with open(f"{d}/joiner.onnx", "rb") as f:
        head, _, tail = f.read().partition(mark)
    bias = bytearray(tail)
    for ln in read(f"{d}/tokens.txt").splitlines():
        if re.search(r"[\u0400-\u04ff]", ln):
            struct.pack_into("<f", bias, 4 * int(ln.rsplit(" ", 1)[1]), -1e4)
    with open(f"{d}/joiner.onnx", "wb") as f:
        f.write(head + mark + bias)


def venv_ok() -> bool:
    try:
        return subprocess.run([f"{ROOT}/.venv/bin/python", "-c", "import sherpa_onnx, claude_agent_sdk, dbus_fast, httpx, numpy, PIL"],
                              capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def get_venv() -> None:
    uv = shutil.which("uv") or f"{HOME}/.local/bin/uv"
    if not os.path.exists(uv):
        raise SystemExit(tr("✗ Нужна программа uv: sudo pacman -S uv", "✗ The program uv is needed: sudo pacman -S uv"))
    if not os.path.exists(f"{ROOT}/.venv/bin/python"):
        subprocess.run([uv, "venv", "-q", "-p", "3.12", f"{ROOT}/.venv"], check=True)
    subprocess.run([uv, "pip", "install", "-q", "-p", f"{ROOT}/.venv/bin/python", "-r", f"{ROOT}/requirements.txt"], check=True)


# ── the key ──────────────────────────────────────────────────────────────────
def without_block(text: str) -> str:
    a = text.find(BEGIN)
    b = text.find(END, a)
    if a < 0 or b < 0:
        return text
    b = text.find("\n", b)
    head, tail = text[:a], text[b + 1:] if b >= 0 else ""
    return (head[:-1] if head.endswith("\n\n") else head) + tail     # we had added the empty line before the block


def config_ok(text: str) -> bool:
    """Checking on the side: a copy of the config and of the files next to it, the live desktop is not touched."""
    if not shutil.which("Hyprland"):
        return True
    with tempfile.TemporaryDirectory() as tmp:
        for f in glob.glob(os.path.dirname(os.path.realpath(HYPR)) + "/*.lua"):
            shutil.copy(f, tmp)
        with open(f"{tmp}/hyprland.lua", "w", encoding="utf-8") as f:
            f.write(text)
        try:
            return subprocess.run(["Hyprland", "--verify-config", "-c", f"{tmp}/hyprland.lua"], capture_output=True, timeout=15).returncode == 0
        except subprocess.TimeoutExpired:
            return False


def config_errors() -> list[str]:
    try:
        return [e for e in json.loads(out("hyprctl", "-j", "configerrors") or "[]") if e.strip()]
    except json.JSONDecodeError:
        return []


def shortcut(block: str) -> tuple[int, str]:
    bindings = re.findall(r'''(?m)^\s*hl\.bind\(\s*["']([^"']+)''', block)
    parts = [x.strip().upper() for x in bindings[0].split('+')] if bindings else []
    masks = {'SHIFT': 1, 'CTRL': 4, 'CONTROL': 4, 'ALT': 8, 'MOD1': 8, 'SUPER': 64, 'WIN': 64, 'MOD4': 64}
    if len(bindings) != 3 or bindings[0] != bindings[1] or not parts[-1] or any(x not in masks for x in parts[:-1]):
        raise ValueError('Invalid shortcut')
    mask = 0
    for mod in parts[:-1]:
        mask |= masks[mod]
    return mask, parts[-1]


def busy_key(combo: tuple[int, str], old: str) -> bool:
    if BEGIN in old:
        try:
            if shortcut(old.split(BEGIN, 1)[1].split(END, 1)[0]) == combo:
                return False
        except ValueError:
            pass
    try:
        binds = json.loads(out('hyprctl', '-j', 'binds') or '[]')
    except json.JSONDecodeError:
        return False
    return any((b.get('modmask'), str(b.get('key', '')).upper()) == combo for b in binds)


def key_plan() -> tuple[str, str] | None:
    old = read(HYPR)
    if not old:
        line(False, tr('Не найден ~/.config/hypr/hyprland.lua', '~/.config/hypr/hyprland.lua not found'))
        return None
    block = read(template('hyprland.lua'))
    try:
        combo = shortcut(block)
    except ValueError:
        line(False, tr('Проверь сочетание клавиш', 'Check the shortcut'), template('hyprland.lua'))
        return None
    if busy_key(combo, old):
        line(False, tr('Сочетание занято в Hyprland', 'Shortcut already in use in Hyprland'),
             tr('Измени первые два hl.bind в ', 'Edit the first two hl.bind entries in ') + template('hyprland.lua'))
        return None
    # Release even when the modifiers were let go first.
    block = re.sub(r'''(?m)^hl\.bind\(["'][^"']+["'](?=, vibediveRelease, .*non_consuming)''', lambda _: f'hl.bind("{combo[1]}"', block)
    clean = without_block(old)
    new = clean + ('' if clean.endswith('\n') else '\n') + '\n' + block
    if new != old and not config_ok(new):
        line(False, tr('Ошибка проверки Hyprland', 'Hyprland config validation failed'))
        return None
    return old, new


def key_on(st: dict, old: str, new: str) -> bool:
    if read(HYPR) != old:
        return line(False, tr('Конфиг изменился, повтори установку', 'Configuration changed; retry installation'))
    if new == old:
        return True
    before = config_errors()
    st["hypr_backup"] = saved = backup(HYPR)
    save(st)
    replace(HYPR, new)
    out("hyprctl", "reload")
    if bad := [e for e in config_errors() if e not in before]:
        replace(HYPR, old)
        out("hyprctl", "reload")
        return line(False, tr("Hyprland пожаловался на новый блок, вернула как было", "Hyprland complained about the new block, everything is back as it was"), bad[0][:200])
    return line(True, tr(f"Клавиша настроена (копия конфига: {saved})", f"Shortcut set up (a copy of the config: {saved})"))


def key_off() -> bool:
    old = read(HYPR)
    new = without_block(old)
    if new == old:
        return line(True, tr("Клавиши в hyprland.lua уже нет", "The key is already gone from hyprland.lua"))
    backup(HYPR)
    replace(HYPR, new)
    out("hyprctl", "reload")
    return line(True, tr("Клавиша убрана из hyprland.lua", "The key is removed from hyprland.lua"))


# ── buttons in apps ──────────────────────────────────────────────────────
def a11y(value: bool | None = None) -> bool | None:
    if value is not None:
        out("busctl", "--user", "set-property", *A11Y, "b", "true" if value else "false")
    r = out("busctl", "--user", "get-property", *A11Y)
    return r.endswith("true") if r else None


def buttons_on(st: dict) -> None:
    if "a11y_before" not in st:
        st["a11y_before"] = a11y()
    save(st)
    a11y(True)
    if not shutil.which(BROWSER) and not os.path.exists(FLAGS):
        line(None, tr("Brave, Chromium или Chrome не найден: кнопки страниц будут видны только Клоду на снимке", "Brave, Chromium or Chrome not found: only Claude will see the buttons on web pages, in screenshots"))
        return
    flags = read(FLAGS)
    if FLAG in flags.split():
        line(True, tr("Флаг браузера уже стоит", "The browser flag is already there"))
        return
    if flags:
        st["flags_backup"] = backup(FLAGS)
    # Remember each actual destination, even across upgrades and browser changes.
    st.setdefault('flag_paths', {})[FLAGS] = os.path.realpath(FLAGS)
    save(st)
    replace(FLAGS, flags + ('' if not flags or flags.endswith('\n') else '\n') + FLAG + '\n')
    line(True, tr('Флаг браузера добавлен', 'Browser flag added'))


def buttons_off(st: dict) -> None:
    if st.get('flag_added'):
        line(None, tr('Старая установка: проверь флаг браузера вручную', 'Legacy installation: check browser flags manually'), FLAG)
    allowed = {f'{HOME}/.config/{stem}-flags.conf' for _, stem, _ in BROWSERS}
    for path, target in st.get('flag_paths', {}).items():
        if path not in allowed or os.path.realpath(path) != target:
            continue
        flags = read(path)
        rest = re.sub(r'^' + re.escape(FLAG) + r'$(?:\n)?', '', flags, count=1, flags=re.M)
        if rest != flags:
            replace(path, rest)
            line(True, tr('Флаг браузера убран', 'Browser flag removed'))
    if st.get("a11y_before") is False:
        a11y(False)
        line(True, tr("Общий переключатель доступности возвращён", "The system accessibility switch is back as it was"))


def main_brave(args: str) -> bool:
    """The user's ordinary browser, and not its tab, a helper process or a browser with a separate profile."""
    return os.path.basename(args.split(" ")[0]) == BROWSER_PROC and "--type=" not in args and "--user-data-dir" not in args


def brave_ready() -> bool | None:
    """Was the open browser started with the flag? None: it is closed."""
    found = None
    for p in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(p, "rb") as f:
                args = f.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if main_brave(args):
            found = bool(found) or FLAG in args
    return found


# ── the language ─────────────────────────────────────────────────────────────────────
def with_language(text: str, lang: str) -> str:
    """The settings with the right language: change the line if there is one, otherwise add it at the top. Leave the rest alone."""
    end = m.start() if (m := re.search(r"(?m)^\s*\[", text)) else len(text)
    top, n = re.subn(r"""(?m)^[ \t]*language[ \t]*=[ \t]*(?:"[^"\n]*"|'[^'\n]*')""", f'language = "{lang}"', text[:end], count=1)
    return (top if n else f'language = "{lang}"\n' + text[:end]) + text[end:]


def set_language(lang: str) -> bool:
    path = os.environ.get("VIBEDIVE_CONFIG", CONFIG)
    text = read(path) or read(template("config.toml", lang))
    new = with_language(text, lang)
    try:
        ok = tomllib.loads(new).get("language") == lang
    except tomllib.TOMLDecodeError as e:
        return line(False, tr(f"В настройках ошибка, язык не поменян: {e}", f"The settings have an error, the language was not changed: {e}"), path)
    if ok and new != read(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        replace(path, new)
    return ok or line(False, tr("Не вышло поменять язык", "Couldn’t change the language"), tr(f'Впиши сам: language = "{lang}" в начало файла {path}', f'Add it yourself: language = "{lang}" at the top of {path}'))


def language() -> int:
    """vibedive language: which language it is now; vibedive language en: switch after downloading its models."""
    if len(sys.argv) < 3:
        print(tr("Язык: русский. Поменять: vibedive language en", "Language: English. To switch: vibedive language ru"))
        return 0
    want = LANGUAGES.get(sys.argv[2].lower())
    if not want:
        print(tr("✗ VibeDive умеет ru (русский) и en (английский)", "✗ VibeDive speaks en (English) and ru (Russian)"))
        return 2
    if missing_models(want):
        line(None, tr(f"Скачиваю модели речи, около {SIZE[want]} МБ", f"Downloading speech models, about {SIZE[want]} MB"))
        get_models(want)                                   # the models first: without them the assistant will not start in the new language
    if not set_language(want):
        return 1
    if (now := os.environ.get("VIBEDIVE_LANG")) and LANG != want:
        line(None, tr(f"В окружении задано VIBEDIVE_LANG={now}: пока оно есть, настройка не действует", f"VIBEDIVE_LANG={now} is set in the environment: while it is there, the setting has no effect"))
    out(f"{ROOT}/bin/vibedive", "restart")
    line(True, {"ru": "VibeDive теперь понимает и отвечает по-русски", "en": "VibeDive now understands and answers in English"}[want])
    return 0


def install_language() -> int:
    """vibedive install [ru | en]. Default to English on a fresh install and preserve an existing language."""
    named = len(sys.argv) > 2
    want = LANGUAGES.get(sys.argv[2].lower()) if named else LANG if os.path.exists(CONFIG) or os.environ.get("VIBEDIVE_LANG") else "en"
    if not want:
        print("✗ vibedive install ru | en")
        return 2
    if want != LANG:                                       # LANG is chosen when the program starts, so start again in the right language
        os.execve(sys.executable, [sys.executable, "-I", os.path.realpath(__file__), "install", want], {**os.environ, "VIBEDIVE_LANG": want})
    if named:
        os.environ.pop("VIBEDIVE_LANG", None)              # the assistant restarted from here must follow the settings
    return install(want if named else None)


def template(name: str, lang: str = LANG) -> str:
    """The template in the right language: config.toml → config.en.toml."""
    base, ext = os.path.splitext(name)
    return f"{ROOT}/install/{name if lang == 'ru' else base + '.' + lang + ext}"


def mic(fix: bool = False) -> bool:
    """Can anything be heard through the microphone, and is it overloaded: at 100% the background is often louder than speech."""
    v, muted = level.volume()
    if v < 0 or muted or not v:
        return line(False, tr("Микрофон выключен", "The microphone is off") if v >= 0 else tr("Микрофон не найден", "No microphone found"), tr("Включи его в настройках звука", "Turn it on in the sound settings"))
    floor = level.measure()
    if not floor:
        return line(False, tr("Микрофон включён, но молчит", "The microphone is on but silent"), tr("Проверь, не закрыт ли он кнопкой или шторкой", "Check whether a button or a shutter is blocking it"))
    if floor > level.LOUD and fix:
        was, new = level.lower(floor)
        if new < was:
            time.sleep(0.4)
            floor = level.measure() or floor
            line(True, tr("Микрофон был перегружен, уровень убавлен", "The microphone was overloaded, its level is turned down") + f": {was:.0%} → {new:.0%}")
    v, _ = level.volume()
    return line(floor <= level.LOUD, tr(f"Микрофон слышит: уровень {v:.0%}, фон {floor:.3f}", f"The microphone hears: level {v:.0%}, noise {floor:.3f}"), tr("Вокруг шумно или микрофон перегружен: vibedive install", "It is noisy around, or the microphone is overloaded: vibedive install"))


def remember(undo: ExitStack, path: str) -> None:
    target = os.path.realpath(path)
    existed = os.path.exists(target)
    original = read(target)

    def restore():
        if not existed:
            if os.path.isfile(target):
                os.unlink(target)
        elif not os.path.exists(target) or read(target) != original:
            replace(target, original)
            if path == HYPR:
                out('hyprctl', 'reload')
    undo.callback(restore)


def install(language: str | None = None) -> int:
    st = load()
    plan = key_plan()
    if not plan:
        return 1
    try:
        tomllib.loads(read(CONFIG))
    except tomllib.TOMLDecodeError as err:
        line(False, str(err), CONFIG)
        return 1
    if lost := [f"{p} ({tr('пакет', 'package')} {pkg})" for p, pkg in PROGRAMS.items() if not shutil.which(p) and not os.path.exists(f"{HOME}/.local/bin/{p}")]:
        line(False, tr("Не хватает программ: ", "Missing programs: ") + ", ".join(lost), tr("Поставь их и повтори: vibedive install", "Install them and try again: vibedive install"))
        return 1
    if missing_models():
        line(None, tr(f"Скачиваю модели речи, около {SIZE[LANG]} МБ", f"Downloading speech models, about {SIZE[LANG]} MB"))
        get_models()
    line(True, tr("Модели речи на месте", "Speech models are in place"))
    if not (ready := venv_ok()):
        line(None, tr("Собираю окружение Python", "Building the Python environment"))
        get_venv()
        ready = venv_ok()
    if not line(ready, tr("Окружение Python работает", "The Python environment works"), tr("Удали папку .venv и повтори: vibedive install", "Delete the .venv folder and try again: vibedive install")):
        return 1
    if os.path.lexists(LINK) and (other := os.path.realpath(LINK)) != f"{ROOT}/bin/vibedive":
        gone = os.path.islink(LINK) and not os.path.exists(other)
        if not gone and not (other.endswith("/bin/vibedive") and os.path.exists(os.path.dirname(os.path.dirname(other)) + "/install/setup.py")):
            line(False, tr(f"{LINK} уже есть, и это не VibeDive", f"{LINK} already exists, and it is not VibeDive"), tr("Переименуй его и повтори установку.", "Rename it and run the installation again."))
            return 1
    with ExitStack() as undo:
        for path in (STATE, CONFIG, FLAGS):
            remember(undo, path)
        if read(HYPR) != plan[0]:
            return 1
        remember(undo, HYPR)
        if not key_on(st, *plan):
            return 1
        if not os.path.exists(CONFIG):
            os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
            shutil.copy(template('config.toml'), CONFIG)
        restart = language and tomllib.loads(read(CONFIG)).get('language') != language
        if restart and not set_language(language):
            return 1
        before = a11y()
        if before is not None:
            undo.callback(a11y, before)
        buttons_on(st)
        previous = os.readlink(LINK) if os.path.islink(LINK) else None
        if previous is not None and os.path.realpath(LINK) != f'{ROOT}/bin/vibedive':
            out(LINK, 'quit')
            time.sleep(1)
            os.unlink(LINK)
            undo.callback(os.symlink, previous, LINK)
        if not os.path.lexists(LINK):
            os.makedirs(os.path.dirname(LINK), exist_ok=True)
            os.symlink(f'{ROOT}/bin/vibedive', LINK)
            undo.callback(os.unlink, LINK)
        if brave_ready() is False:
            line(None, tr('Перезапусти браузер', 'Restart the browser'))
        if hasattr(level, 'NOTE'):
            remember(undo, level.NOTE)
        volume = level.volume()[0]
        def restore_volume():
            if level.volume()[0] != volume:
                level.restore()
        undo.callback(restore_volume)
        mic(fix=True)
        undo.pop_all()
    if restart:
        out(f'{ROOT}/bin/vibedive', 'restart')
    line(True, tr('Настройки', 'Settings') + f': {CONFIG}')
    print(tr('Готово. Удерживай выбранную клавишу и говори.', 'Ready. Hold the configured shortcut and talk.'))
    return 0


def uninstall() -> int:
    st = load()
    if os.path.realpath(LINK) == f"{ROOT}/bin/vibedive":
        out(LINK, "quit")
    key_off()
    buttons_off(st)
    if (was := level.restore()) is not None:
        line(True, tr("Уровень микрофона снова", "The microphone level is back at") + f" {was:.0%}")
    if os.path.islink(LINK) and os.path.realpath(LINK) == f"{ROOT}/bin/vibedive":
        os.unlink(LINK)
    line(True, tr("Команда vibedive убрана", "The vibedive command is removed"))
    if os.path.exists(STATE):
        os.remove(STATE)
    print("\n" + tr(f"Отменено. Остались настройки, выученные команды и журнал: ~/.config/vibedive, ~/.local/state/vibedive. Вернуть всё: {ROOT}/bin/vibedive install",
                    f"Undone. Your settings, learned commands and the log are still there: ~/.config/vibedive, ~/.local/state/vibedive. To bring everything back: {ROOT}/bin/vibedive install"))
    return 0


def check() -> int:
    ok = [
        line(not (lost := [p for p in PROGRAMS if not shutil.which(p) and not os.path.exists(f"{HOME}/.local/bin/{p}")]), tr("Программы", "Programs"), tr("Не хватает: ", "Missing: ") + ", ".join(lost)),
        line(not missing_models(), tr("Модели речи: русский", "Speech models: English"), "vibedive install"),
        line(venv_ok(), tr("Окружение Python", "Python environment"), "vibedive install"),
        line(BEGIN in read(HYPR), tr("Клавиша", "Shortcut"), "vibedive install"),
        line(bool(a11y()), tr("Кнопки программ", "App buttons"), "vibedive install"),
        line(brave_ready() is not False, tr("Кнопки страниц в браузере", "Buttons on web pages"),
             tr("Перезапусти браузер", "Restart the browser") if FLAG in read(FLAGS).split() else tr("vibedive install, потом перезапусти браузер", "vibedive install, then restart the browser")),
    ]
    for tool in ("playerctl", "brightnessctl"):
        if not shutil.which(tool):
            line(None, tr("Дополнительная программа", "Optional program") + f": {tool}")
    ok.append(mic())
    key = "GEMINI_API_KEY=" in read(f"{ROOT}/.env")
    mine = subprocess.run([f"{ROOT}/bin/vibedive", "commands"], capture_output=True, text=True)
    n = mine.stdout.count("\n    ")
    line(mine.returncode == 0, tr("Выученные команды", "Learned commands") + f": {n}" if n else tr("Выученных команд пока нет", "No learned commands yet"), (mine.stderr.strip().splitlines() or [""])[-1])
    line(key or None, tr("Ключ Gemini", "Gemini key") if key else tr("Ключа Gemini нет: вольные фразы будет разбирать Claude, это медленнее", "No Gemini key: Claude will work out free-form phrases, which is slower"))
    return 0 if all(ok) else 1


if __name__ == "__main__":
    cmd = {"install": install_language, "uninstall": uninstall, "check": check, "language": language}.get(sys.argv[1] if len(sys.argv) > 1 else "install")
    if not cmd:
        raise SystemExit("vibedive install [ru | en] | uninstall | check | language")
    try:
        raise SystemExit(cmd())
    except (OSError, subprocess.CalledProcessError) as e:
        raise SystemExit(tr("✗ Не получилось", "✗ That didn’t work") + f": {e}") from None
