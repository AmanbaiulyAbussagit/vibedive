"""What can be opened by name: apps (.desktop), sites, folders."""

from __future__ import annotations

import configparser
import glob
import os
import re
from dataclasses import dataclass, field
from urllib.parse import quote

from .desk import data_dirs, default_browser
from .config import PROJECTS, xdg
from .lang import LANG, RU, norm, pack, sim, tr

HOME = os.path.expanduser("~")


@dataclass
class Target:
    kind: str                       # app | site | folder
    id: str                         # the name of the .desktop file, the address of a site or a path
    title: str                      # what to call it for the user
    names: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)   # the window classes of the app


_words = pack("names")
APP_ALIASES, SITES, SEARCH, FOLDERS = _words.APP_ALIASES, _words.SITES, _words.SEARCH, _words.FOLDERS


def folder(p: str) -> str:
    kind, _, sub = p.partition("/")
    d = HOME if not p else PROJECTS if p == "PROJECTS" else xdg(kind, {"DOWNLOAD": "Downloads"}.get(kind, kind.capitalize()))
    return f"{d}/{sub}" if sub else d


def called(title: str, names: list[str], fallback: str) -> str:
    """What to call it aloud and on the screen. The voice cannot read a name in another alphabet: an English word is taken, or the name of the file if there is none."""
    return title if RU or re.search(r"[a-z]", title, re.I) else (names[0] if names else fallback.split(".")[-1].replace("-", " ")).capitalize()


def search_url(where: str, q: str) -> str:
    return SEARCH[where][2].format(quote(q, safe=""))


def first_hit(name: str) -> str:
    """A site whose address we do not know: DuckDuckGo goes straight to the first one it finds (“temp mail” → temp-mail.io)."""
    return "https://duckduckgo.com/?q=" + quote("\\" + name, safe="")


FLATPAK_ALIASES = {"com.google.Chrome": "google-chrome", "com.brave.Browser": "brave-browser",
                   "org.chromium.Chromium": "chromium", "org.mozilla.firefox": "firefox"}
BROWSER_IDS = {key.lower() for key in FLATPAK_ALIASES} | {"brave", "brave-origin", "brave-browser", "firefox", "chromium", "google-chrome", "zen", "vivaldi", "org.mozilla.firefox", "com.google.chrome", "app.zen_browser.zen"}


def is_browser(aid: str) -> bool:
    return any(aid.lower() == b or aid.lower().startswith(b + "-") for b in BROWSER_IDS)


class Names:
    def __init__(self, extra: dict[str, str] | None = None, browser: str = ""):
        self.items: list[Target] = []
        apps: dict[str, Target] = {}
        local = os.getenv("XDG_DATA_HOME", "")
        roots = [local if os.path.isabs(local) else f"{HOME}/.local/share", *data_dirs()]
        # Load low priority entries first so user overrides (including Hidden) win.
        for d in reversed(list(dict.fromkeys(roots))):
            for path in sorted(glob.glob(glob.escape(d) + "/applications/**/*.desktop", recursive=True)):
                cp = configparser.RawConfigParser(strict=False)
                cp.optionxform = str
                try:
                    cp.read(path, encoding="utf-8")
                    e = cp["Desktop Entry"]
                except Exception:
                    continue
                aid = os.path.basename(path)[:-8]
                if e.get("Type") != "Application" or e.get("NoDisplay", "").lower() == "true" or e.get("Hidden", "").lower() == "true":
                    apps.pop(aid, None)
                    continue
                title = e.get(f"Name[{LANG}]") or e.get("Name") or aid
                names = {norm(x) for x in (e.get("Name"), e.get(f"Name[{LANG}]")) if x}
                base = FLATPAK_ALIASES.get(aid, aid)
                known = [a for key, al in APP_ALIASES.items() if base == key or base.startswith(key + "-") for a in al]
                if title != (shown := called(title, known, aid)):
                    title = shown
                    known.append(shown)
                names |= {norm(a) for a in known}
                cls = [c for c in (e.get("StartupWMClass"), aid, aid.split(".")[-1]) if c]
                apps[aid] = Target("app", aid, title, sorted(names), cls)
        # Generic names belong to the preferred browser only, never to a random directory entry.
        generic = {norm(x) for x in tr(["браузер", "интернет", "browser"], ["browser", "web browser", "internet"])}
        preferred = os.path.basename(browser) if browser else default_browser()
        browsers = sorted(a for a in apps if is_browser(a))
        selected = preferred if preferred in apps else next((a for a in browsers if a.startswith(preferred + "-")), None)
        if not selected and browsers:
            selected = browsers[0]
        for aid in browsers:
            apps[aid].names = sorted(set(apps[aid].names) - generic)
        if selected:
            apps[selected].names.extend(sorted(generic))
        self.items += apps.values()
        self.items += [Target("site", u, t, [norm(a) for a in al] + [norm(t)]) for u, t, al in SITES]
        self.items += [Target("folder", d, called(os.path.basename(d), al, d) if p else tr("Домашняя папка", "Home folder"), [norm(a) for a in al])
                       for p, al in FOLDERS if os.path.isdir(d := folder(p))]
        for name, url in (extra or {}).items():        # the person's own words from the settings
            self.items.insert(0, Target("site" if "://" in url else "app", url, name, [norm(name)]))

    def find(self, query: str, kinds: tuple[str, ...] = ("app", "site", "folder")) -> tuple[Target | None, float]:
        """The best match and how sure it is. An installed app is more important than a site with the same name."""
        q = norm(query)
        best, score = None, 0.0
        if not q:
            return None, 0.0
        for t in self.items:
            if t.kind not in kinds:
                continue
            s = max((sim(q, n) for n in t.names), default=0.0)
            if s > score + 1e-6:
                best, score = t, s
        return best, score
