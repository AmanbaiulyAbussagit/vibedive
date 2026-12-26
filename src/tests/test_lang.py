"""Two languages: every label has a pair, both language folders have the same words, the settings samples match."""
import ast
import glob
import importlib
import os
import re
import subprocess
import sys
import tomllib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from vibedive.config import find_language  # noqa: E402

CYR = re.compile("[а-яё]", re.I)
MARKS = {"сразу", "выучено", "быстрая модель", "пилот", "шум", "Клод", "урок", "отказ", "поиск"}      # internal marks (learn.HOW, Task.field)
ALLOWED = {
    "act.py": {"отправить", "отправить сообщение", *"января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split(),
               "января февраля марта апреля мая июня июля августа сентября октября ноября декабря", "понедельник вторник среда четверг пятница суббота воскресенье"},
    "config.py": {"Проекты"}, "daemon.py": {"женском", "мужском"}, "dialog.py": {"женском"}, "sketch.py": {"красный", "жёлтый", "зелёный", "синий", "фиолетовый"},
    "text.py": None, "setup.py": {"русский", "по-русски", "английский", "по-английски", "VibeDive теперь понимает и отвечает по-русски"}}


def lonely(path: str) -> list[str]:
    """Russian strings outside tr(…) and plural(…) that do not look like a two-language pattern."""
    tree, skip = ast.parse(open(path, encoding="utf-8").read()), set()
    allowed = ALLOWED.get(os.path.basename(path), set())
    if allowed is None:
        return []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body and isinstance(n.body[0], ast.Expr):
            skip.add(id(n.body[0].value))                    # explanations
        if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("tr", "plural"):
            skip.update(id(x) for a in (n.args[:1] if getattr(n.func, "id", "") == "tr" else n.args) for x in ast.walk(a))
    return [f"{os.path.basename(path)}:{n.lineno}: {n.value[:80]}" for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and CYR.search(n.value) and id(n) not in skip
            and n.value not in MARKS | allowed and len(n.value) > 1 and not ("|" in n.value and re.search("[a-z]{3}", n.value)) and not re.search(r"\[[^\]]*[а-яё]", n.value)]


@pytest.mark.parametrize("path", [*sorted(glob.glob(f"{ROOT}/vibedive/*.py")), f"{ROOT}/install/setup.py"], ids=os.path.basename)
def test_every_text_has_a_pair(path):
    assert not lonely(path)


def test_the_check_itself_works(tmp_path):
    f = tmp_path / "x.py"
    f.write_text('"""Пояснение"""\na = tr("да", "yes")\nb = "нет"\nc = tr("да", "нет пары")\n', encoding="utf-8")
    assert [x.split(": ")[1] for x in lonely(str(f))] == ["нет", "нет пары"]


def test_english_texts_are_english():
    """The second half of a pair and the folder vibedive/en have no Russian letters (except “ё” and button labels that appear on screens)."""
    bad = []
    for path in [*glob.glob(f"{ROOT}/vibedive/*.py"), f"{ROOT}/install/setup.py"]:
        for n in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr":
                assert len(n.args) == 2, f"{path}:{n.lineno}"
                bad += [f"{os.path.basename(path)}:{n.lineno}: {x.value}" for x in ast.walk(n.args[1]) if isinstance(x, ast.Constant) and isinstance(x.value, str) and CYR.search(x.value) and x.value not in MARKS]
    assert not bad


def test_same_words_in_both_folders():
    """Everything the shared code takes from a language folder exists in both."""
    used = set()
    for path in glob.glob(f"{ROOT}/vibedive/*.py"):
        text = open(path, encoding="utf-8").read()
        used |= set(re.findall(r'pack\("(\w+)"\)\.(\w+)', text))
        names = dict(re.findall(r'(?m)^(\w+) = pack\("(\w+)"\)$', text)) | ({"L": "grammar"} if re.search(r"from \.grammar import .*\bL\b", text) else {})
        used |= {(mod, attr) for var, mod in names.items() for attr in re.findall(rf"(?<![\w.]){var}\.(\w+)", text)}
    assert len({mod for mod, _ in used}) == 7 and len(used) > 60
    assert not [f"{x}.{mod}.{attr}" for mod, attr in sorted(used) for x in ("ru", "en") if not hasattr(importlib.import_module(f"vibedive.{x}.{mod}"), attr)]


def test_choice_of_language(monkeypatch):
    for k in ("VIBEDIVE_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(k, raising=False)
    assert find_language() == "en" and find_language("ru") == "ru"
    monkeypatch.setenv("LANG", "ru_RU.UTF-8")
    assert find_language() == "ru" and find_language("en") == "en"
    monkeypatch.setenv("LC_MESSAGES", "en_US.UTF-8")         # the system is in Russian, but messages were asked for in English
    assert find_language() == "en"
    monkeypatch.setenv("VIBEDIVE_LANG", "ru")
    assert find_language("en") == "ru"


def shell(*argv, **env) -> str:
    keep = {k: v for k, v in os.environ.items() if k not in ("VIBEDIVE_LANG", "LC_ALL", "LC_MESSAGES", "LANG", "VIBEDIVE_CONFIG")}
    r = subprocess.run([f"{ROOT}/bin/vibedive", *argv], capture_output=True, text=True, env={**keep, "VIBEDIVE_NAME": "vibedive-no-such", **env}, timeout=20)
    return r.stdout + r.stderr


def test_command_line_in_both_languages(tmp_path, monkeypatch):
    """bin/vibedive chooses the language itself, without Python, in the same order as find_language."""
    monkeypatch.delenv("VIBEDIVE_LANG")
    home = {"HOME": str(tmp_path)}
    assert "not running" in shell("status", **home) and "не запущен" in shell("status", LANG="ru_RU.UTF-8", **home)
    conf = tmp_path / ".config/vibedive/config.toml"
    os.makedirs(conf.parent)
    for text, want in (('language = "en"\n', "en"), ("  language='ru'   # так\n", "ru"), ('# language = "en"\n', "ru"), ('[voice]\nlanguage = "en"\n', "ru"), ('language = ""\n', "ru")):
        conf.write_text(text)
        got = "en" if "not running" in shell("status", LANG="ru_RU.UTF-8", **home) else "ru"
        assert got == want == find_language(str(tomllib.loads(text).get("language", "")) or "ru"), text
    assert "running" in shell("status", VIBEDIVE_LANG="en", LANG="ru_RU.UTF-8", **home)
    ru, en = shell("help", VIBEDIVE_LANG="ru"), shell("help", VIBEDIVE_LANG="en")
    assert not CYR.search(en) and len(ru.splitlines()) == len(en.splitlines()) > 12
    name = lambda t: [re.split(r"\s{2,}", x.strip())[0] for x in t.splitlines()[1:]]      # noqa: E731
    assert [x for x, y in zip(name(ru), name(en)) if x != y and "text" not in x and "language" not in x] == []
    assert "I don’t know" in shell("nonsense", VIBEDIVE_LANG="en") and "Не знаю" in shell("nonsense", VIBEDIVE_LANG="ru")


def test_templates_match():
    code = lambda t: [re.sub(r"\s*--.*", "", x) for x in t.splitlines() if re.sub(r"\s*--.*", "", x).strip()]      # noqa: E731
    ru, en = (open(f"{ROOT}/install/{f}", encoding="utf-8").read() for f in ("hyprland.lua", "hyprland.en.lua"))
    assert code(ru) == code(en) and not CYR.search(en) and all(t.startswith("-- >>> vibedive") and t.endswith("-- <<< vibedive\n") for t in (ru, en))
    ru, en = (open(f"{ROOT}/install/{f}", encoding="utf-8").read() for f in ("config.toml", "config.en.toml"))
    keys = lambda t: re.findall(r'^(?:# )?([a-z_]+) = |^(\[\w+\])', t, re.M)      # noqa: E731
    assert keys(ru) == keys(en) and not CYR.search(en)
    from vibedive.config import DEFAULT
    for text, lang in ((ru, "ru"), (en, "en")):
        assert tomllib.loads(text)["language"] == lang
        on = tomllib.loads(re.sub(r"(?m)^# (?=[a-z_]+ = )", "", text))      # remove the hash signs: the examples are the default values
        for k, v in on.items():
            if isinstance(v, dict) and k != "names":
                assert {x: DEFAULT[k][x] for x in v} == v, k
