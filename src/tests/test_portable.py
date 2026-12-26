"""Someone else's computer: other folders, another browser and another way of signing in to Claude."""
import os

from vibedive import act, config, desk, names, pilot


def home(monkeypatch, tmp_path, dirs=(), xdg=""):
    monkeypatch.setattr(config, "HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    for d in dirs:
        os.makedirs(tmp_path / d)
    if xdg:
        os.makedirs(tmp_path / ".config")
        (tmp_path / ".config/user-dirs.dirs").write_text(xdg)
    return str(tmp_path)


def test_projects(monkeypatch, tmp_path):
    h = home(monkeypatch, tmp_path)
    assert config.find_projects() == f"{h}/Projects"                   # there is nothing: the home folder does not count as projects
    os.makedirs(f"{h}/code")
    assert config.find_projects() == f"{h}/code"
    os.makedirs(f"{h}/Проекты")
    assert config.find_projects() == f"{h}/Проекты"
    assert config.find_projects("/srv/work/") == "/srv/work"


def test_xdg(monkeypatch, tmp_path):
    h = home(monkeypatch, tmp_path, ["Work"], 'XDG_DOWNLOAD_DIR="$HOME/Загрузки"\nXDG_PROJECTS_DIR="$HOME/Work"\nXDG_DESKTOP_DIR="$HOME/"\n')
    assert config.xdg("DOWNLOAD", "Downloads") == f"{h}/Загрузки" and config.xdg("MUSIC", "Music") == f"{h}/Music"
    assert config.find_projects() == f"{h}/Work"
    monkeypatch.setattr(names, "HOME", h)
    assert names.folder("PICTURES/Screenshots") == f"{h}/Pictures/Screenshots" and names.folder("") == h


def test_browser(monkeypatch):
    class R:
        stdout = "firefox.desktop\n"
    monkeypatch.setattr(desk.subprocess, "run", lambda *a, **k: R)
    assert desk.default_browser() == "firefox"


def test_screenshot(monkeypatch, tmp_path):
    monkeypatch.setattr(act, "HOME", str(tmp_path))
    assert "slurp" in act.screenshot(False)[2] and "slurp" not in act.screenshot(True)[2]
    os.makedirs(tmp_path / ".local/bin")
    (tmp_path / ".local/bin/screenshot").touch()
    assert act.screenshot(True) == [f"{tmp_path}/.local/bin/screenshot", "full"]


def test_api_key(monkeypatch):
    monkeypatch.setattr(pilot, "STRIP_ENV", list(pilot.STRIP_ENV))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert "ANTHROPIC_API_KEY" not in pilot.clean_env()
    pilot.keep_key()
    assert "ANTHROPIC_API_KEY" in pilot.clean_env() and "CLAUDECODE" not in pilot.clean_env()


def test_terminal_clipboard(monkeypatch, tmp_path):
    for k in ("KITTY_CONFIG_DIRECTORY", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(act, "HOME", str(tmp_path))
    keys = lambda app: ["+".join(act.clipboard_keys(app, k)) for k in "cv"]  # noqa: E731
    plain, shift = ["ctrl+c", "ctrl+v"], ["ctrl+shift+c", "ctrl+shift+v"]
    assert keys("firefox") == plain and keys("foot") == keys("kitty") == shift       # no kitty.conf: Ctrl+C would interrupt the program
    os.makedirs(tmp_path / ".config/kitty")
    conf = tmp_path / ".config/kitty/kitty.conf"
    conf.write_text("# map ctrl+c copy_to_clipboard\nfont_size 12\nmap --when-focus-on title:x ctrl+v paste_from_clipboard\n")
    assert keys("kitty") == shift
    conf.write_text("map ctrl+c       copy_to_clipboard\nmap Control+V paste_from_clipboard\nmap ctrl+shift+c send_key ctrl+c\n")
    assert keys("kitty") == plain and keys("foot") == shift
    (tmp_path / ".config/kitty/keys.conf").write_text("map ctrl+c copy_to_clipboard\ninclude kitty.conf\n")
    conf.write_text("include keys.conf\nmap ctrl+v send_text all x\n")
    assert keys("kitty") == ["ctrl+c", "ctrl+shift+v"]
    conf.write_text("include keys.conf\nmap ctrl+c copy_or_interrupt\n")
    assert keys("kitty") == shift
