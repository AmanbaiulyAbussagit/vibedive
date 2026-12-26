"""Claude Code sessions: which are open in terminals, which are saved and which project they are about.

An open session describes itself in ~/.claude/sessions/<process>.json: its name, state, folder. The whole conversation
is in ~/.claude/projects/<folder>/<number>.jsonl. Here all this is only read.
"""

from __future__ import annotations

import glob
import json
import os
import re
import time
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from .config import PROJECTS
from .lang import label_score, norm, pack, sound, stem

_words = pack("names")
HOME = os.path.expanduser("~")
ROOT = PROJECTS
STORE = os.environ.get("CLAUDE_CONFIG_DIR") or f"{HOME}/.claude"
ONLY = os.environ.get("VIBEDIVE_SESSIONS_IN", "")         # for tests: do not see sessions from other folders
FRESH = "Claude Code"                                     # the window title while the session has no name
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
TITLE = re.compile(r'"(?:customTitle|aiTitle)":"((?:[^"\\]|\\.)+)"')
CWD = re.compile(r'"cwd":"((?:[^"\\]|\\.)+)"')
WORKED = re.compile(r'''(?:"cwd":"|"file_path":"|\bcd (?:\\?["'])?)([~/][^"'\\\s;&|)]+)''')      # where it worked: the folder of commands, the files it edited


@dataclass
class Project:
    path: str
    title: str
    about: str = ""


_known: dict[str, tuple[float, list[Project]]] = {}


def projects(root: str = ROOT) -> list[Project]:
    """The list lives for a few seconds: parsing asks for it on every word it hears."""
    at, out = _known.get(root, (0.0, []))
    if not at or time.monotonic() - at > 5:
        out = _projects(root)
        _known[root] = time.monotonic(), out
    return out


def _projects(root: str) -> list[Project]:
    out = []
    for d in sorted(glob.glob(root + "/*/") + glob.glob(root + "/*/*/")):
        d = d.rstrip("/")
        doc = next((f"{d}/{f}" for f in ("CLAUDE.md", "README.md") if os.path.isfile(f"{d}/{f}")), None)
        if not doc:
            continue
        try:
            with open(doc, encoding="utf-8") as f:
                head = f.read(900)
        except OSError:
            continue
        m = re.search(r"^#\s+(.+)$", head, re.M)
        body = re.sub(r"^#.*$", "", head, flags=re.M).strip()
        out.append(Project(d, m[1].strip() if m else os.path.basename(d), body[:200]))
    return out


def find_project(query: str, items: list[Project] | None = None) -> Project | None:
    q = PROJECT_JUNK.sub(" ", norm(query)).strip()
    if not q:
        return None
    if p := named_project(q, items=items):
        return p
    w = q.split()
    if len(w) > 1 and CLOD.fullmatch(fold(w[0])) and (p := find_project(" ".join(w[1:]), items)):      # “the claude dev project”
        return p
    ear = re.sub(r"^si ?(?=.)", "", fold(q))                # “cloud def” is “Claude Dev” too
    if p := _newest([(s, p) for p in items or projects() for f, _ in _forms(p) if (s := _ear(ear, f)) >= 0.78]):
        return p
    best, score = None, 0.0
    for p in items or projects():
        name = plain_name(p.path)
        s = max(label_score(q, name), label_score(q, p.title), 0.9 * label_score(q, f"{name} {p.title} {p.about[:120]}"))
        if s > score:
            best, score = p, s
    return best if score >= 0.6 else None


def plain_name(path: str) -> str:
    return re.sub(r"[-_]+", " ", os.path.basename(path))


# ── a project by its name alone ────────────────────────────────────────────────
SAID, CLOD, PROJECT_JUNK, JUNK = _words.SAID, _words.CLOD, _words.PROJECT_JUNK, _words.SESSION_JUNK


@lru_cache(4096)
def fold(text: str, cut: bool = False, said: bool = True) -> str:
    """As it sounds, without the difference between voiced and voiceless: “dev” and “def” are the same. cut: without endings."""
    words = " ".join(SAID.get(w, w) if said else w for w in norm(text).split()).split()
    return " ".join(re.sub(r"(.)\1+", r"\1", sound(stem(w) if cut else w).translate(str.maketrans("bvgdz", "pfkts"))) for w in words)


def _ear(q: str, name: str) -> float:
    q, name = q.replace(" ", ""), name.replace(" ", "")
    return SequenceMatcher(None, q, name, autojunk=False).ratio() if q and name else 0.0


def _forms(p: Project) -> list[tuple[str, float]]:
    """How a project may be called: by its folder and by the beginning of its heading. With a weight below one, by the first word."""
    out = {}
    for name in (plain_name(p.path), re.split(r"\s*[:·(+]", p.title)[0]):
        for f in (fold(name), fold(name, True)):
            if len(f) > 2:
                out[f] = 1.0
        if len(f := fold(name, said=False)) > 5:           # “sandbox”: read letter by letter
            out[f] = 1.0
    if re.fullmatch(r"(?:[A-Z][a-z]+){2,}", p.title):       # “dive” means VibeDive
        for part in re.findall(r"[A-Z][a-z]+", p.title):
            out.setdefault(fold(part), 0.97)
    first = fold(plain_name(p.path)).split()[0]
    if len(first) > 2:
        out.setdefault(first, 0.97)
    return list(out.items())


def named_project(query: str, called: bool = False, items: list[Project] | None = None) -> Project | None:
    """A project named in full and without the word “project”. called: only if “Claude” was said before the name."""
    tries = []
    for q in {fold(query), fold(query, True)}:
        if (m := CLOD.match(q)) and (rest := q[m.end():].strip()):
            tries += [(rest, True), *([("t" + rest, True)] if " " not in q else [])]      # “clouddev”: the two d's have merged into one
        if not called:
            tries.append((q, False))
    got = []
    for p in items or projects():
        for f, weight in _forms(p):
            for x, c in tries:
                if weight < 1 and not c:                  # “open kaspi” is a shop, and “claude kaspi” is a project
                    continue
                s = weight * _ear(x, f)
                if s >= (0.95 if len(f) <= 4 else 0.88):   # in a short name one letter decides everything
                    got.append((s, p))
    return _newest(got)


def _newest(got: list[tuple[float, Project]]) -> Project | None:
    """The best one; of the folders with the same name, the one worked in last."""
    top = max((s for s, _ in got), default=0)
    def at(p: Project) -> float:
        try:
            return os.path.getmtime(p.path)
        except OSError:
            return 0.0
    return max((p for s, p in got if s > top - 1e-6), key=at, default=None)


@dataclass
class Session:
    id: str
    title: str = ""                                       # empty: the conversation has only begun
    cwd: str = ""                                         # where it was started: it can only be continued from there
    project: str = ""                                     # the folder of the project it is about
    at: float = 0.0                                       # when something last happened in it
    path: str = ""                                        # the file with the conversation
    voice: bool = False                                   # started by voice: it has already been given the rules of voice mode
    pid: int = 0                                          # open in a terminal
    status: str = ""                                      # idle | busy | waiting
    waits: str = ""                                       # what it is waiting for: permission prompt | input needed
    window: dict | None = None

    @property
    def label(self) -> str:
        return label(self.project, self.title)


def label(project: str, title: str) -> str:
    """The label on the pill: “vibedive · A free Skydive for Hyprland”."""
    return " · ".join(x for x in (os.path.basename(project), title) if x)


# ── open ones ─────────────────────────────────────────────────────────────────
def _stat(pid: int) -> list[str]:
    """The fields of /proc/<pid>/stat after the name: 1: the parent, 2: the group, 4: the terminal, 5: the foreground group, 19: the start time."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            return f.read().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return []


def _env(pid: int) -> dict[str, str]:
    try:
        with open(f"/proc/{pid}/environ", encoding="utf-8", errors="replace") as f:
            return dict(x.split("=", 1) for x in f.read().split("\0") if "=" in x)
    except OSError:
        return {}


def state(pid: int) -> dict | None:
    """What an open session says about itself. None: closed, suspended or not from a terminal."""
    try:
        with open(f"{STORE}/sessions/{pid}.json", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    st = _stat(pid)
    if not st or d.get("kind") != "interactive" or d.get("entrypoint") != "cli" or d.get("procStart", st[19]) != st[19]:
        return None
    if st[4] == "0" or st[2] != st[5]:                    # Ctrl+Z: it is not Claude that is listening in this terminal now
        return None
    return d


def title_of(d: dict) -> str:
    return "" if d.get("nameSource") == "derived" else d.get("name") or ""


def transcript(sid: str) -> str:
    return next(iter(glob.glob(f"{STORE}/projects/*/{sid}.jsonl")), "")


def opened(clients: list[dict] = (), full: bool = True) -> list[Session]:
    """Sessions open in terminals, with their windows. full=False: without projects, the conversation files are not read."""
    out = []
    for f in glob.glob(f"{STORE}/sessions/*.json"):
        pid = os.path.basename(f)[:-5]
        d = state(int(pid)) if pid.isdigit() else None
        if not d or not d.get("cwd", "").startswith(ONLY):
            continue
        s = Session(d["sessionId"], title_of(d), d["cwd"], pid=d["pid"], status=d.get("status") or "", waits=d.get("waitingFor") or "",
                    at=max(d.get(k) or 0 for k in ("promptedAt", "statusUpdatedAt", "startedAt")) / 1000, path=transcript(d["sessionId"]))
        if full:
            seen = _glance(s.path) if s.path else None    # until something is said, there is no file
            s.project = seen.project if seen else about(s.cwd, "")[0]
        out.append(s)
    place(out, clients)
    return sorted(out, key=lambda s: -s.at)


def _panes(term: int) -> list[int]:
    """The numbers of all kitty tabs and splits in the order they were opened."""
    ids = set()
    for p in os.listdir("/proc"):
        if p.isdigit() and (st := _stat(int(p))) and st[1] == str(term):
            e = _env(int(p))
            if e.get("KITTY_PID") == str(term) and e.get("KITTY_WINDOW_ID", "").isdigit():      # otherwise this is a helper of kitty itself
                ids.add(int(e["KITTY_WINDOW_ID"]))
    return sorted(ids)


def bare(title: str) -> str:
    """The window title without the state icon in front."""
    return re.sub(r"^[^\w«\"'(]+", "", title).strip()


def place(items: list[Session], clients: list[dict]) -> None:
    """Find the window of every session. There must be no mistake: the words would go to someone else's terminal. So it is either exactly that window or none."""
    owner: dict[int, list[dict]] = {}
    for w in clients:
        owner.setdefault(w["pid"], []).append(w)
    names = Counter(s.title or FRESH for s in items)
    panes: dict[int, list[int]] = {}
    for s in items:
        term = s.pid
        while term > 1 and term not in owner:
            term = int((_stat(term) or [0, 0])[1])
        ws = owner.get(term)
        if not ws:
            continue
        ids = panes[term] = panes[term] if term in panes else _panes(term)
        mine = _env(s.pid).get("KITTY_WINDOW_ID", "")
        if mine.isdigit() and int(mine) in ids and len(ids) == len(ws) and all(w.get("stableId") for w in ws):
            # every window has one tab: the window that was opened earlier has the smaller number
            s.window = sorted(ws, key=lambda w: int(str(w["stableId"]), 16))[ids.index(int(mine))]
            continue
        same = [w for w in ws if bare(w.get("title") or "") == (s.title or FRESH)]      # the title of a window is the title of its visible tab
        if len(same) == 1 and names[s.title or FRESH] == 1:
            s.window = same[0]


def on_screen(clients: list[dict], monitors: list[dict]) -> list[str]:
    """The addresses of the visible windows, first the one where the person was last."""
    spaces = {(m.get(k) or {}).get("id") for m in monitors for k in ("activeWorkspace", "specialWorkspace")} - {None, 0}
    here = [w for w in clients if w["workspace"]["id"] in spaces and w.get("mapped", True) and not w.get("hidden")]
    full = {w["workspace"]["id"] for w in here if w.get("fullscreen")}
    return [w["address"] for w in sorted(here, key=lambda w: w.get("focusHistoryID", 99)) if w.get("fullscreen") or w["workspace"]["id"] not in full]


# ── saved ones ──────────────────────────────────────────────────────────────
_seen: dict[str, tuple[tuple, Session]] = {}


def about(cwd: str, end: str) -> tuple[str, bool]:
    """The folder of the project the conversation is about, and whether it was found for sure. Conversations often begin in a common folder (“dev”) while the work goes on in one program inside it.
    What counts are the folders where work was done; mentions in the text mean nothing."""
    roots = sorted((p.path for p in projects()), key=len, reverse=True)
    shared = {r for r in roots if any(x.startswith(r + "/") for x in roots)}

    def inside(path: str) -> str:
        return next((r for r in roots if path == r or path.startswith(r + "/")), "")
    best = inside(cwd)
    if best and best not in shared:
        return best, True
    n = Counter(r for p in WORKED.findall(end) if (r := inside(os.path.expanduser(p))) and r not in shared)
    if n and n.most_common(1)[0][1] >= 2:
        return n.most_common(1)[0][0], True
    return best or (cwd if cwd.startswith(HOME + "/") and cwd != ROOT else ""), False


def _glance(path: str, tail: int = 400_000) -> Session | None:
    """The name, folder and project of a conversation: from the beginning and the end of the file, the whole of it can be a hundred megabytes."""
    old = _seen[path][1] if path in _seen else None
    try:
        st = os.stat(path)
        key = (st.st_mtime_ns, st.st_size, tail)
        if path in _seen and _seen[path][0] == key:
            return _seen[path][1]
        with open(path, "rb") as f:
            head = f.read(60_000).decode("utf-8", "replace")
            f.seek(max(0, st.st_size - tail))
            end = f.read().decode("utf-8", "replace")
            title, last = TITLE.findall(end), CWD.findall(end)
            first = CWD.search(head)
            cwd = json.loads(f'"{first[1]}"') if first else ""
            at = json.loads(f'"{last[-1]}"') if last else cwd
            project, sure = about(at, end)
            if tail > 100_000 and st.st_size > tail and not (title and (sure or old and old.project)):      # a long turn: what we need has moved away from the end
                f.seek(max(0, st.st_size - 6_000_000))
                far = f.read().decode("utf-8", "replace")
                title = title or TITLE.findall(far) or TITLE.findall(head)
                project, sure = about(at, far) if not sure else (project, True)
    except OSError:
        return None
    s = Session(os.path.basename(path)[:-6], json.loads(f'"{title[-1]}"') if title else _first_words(head), cwd, at=st.st_mtime, path=path,
                voice='"entrypoint":"sdk' in head)
    s.project = project if sure or not (old and old.project) else old.project
    _seen[path] = key, s
    return s


def _first_words(head: str) -> str:
    """There is no name yet: the beginning of the first request will do."""
    for ln in head.splitlines():
        if '"type":"user"' not in ln or '"isMeta":true' in ln:
            continue
        try:
            c = json.loads(ln)["message"]["content"]
        except (ValueError, KeyError, TypeError):
            continue
        t = c if isinstance(c, str) else next((b.get("text", "") for b in c if b.get("type") == "text"), "")
        t = " ".join(t.split())
        if t and not t.startswith(("<", "[")):
            return t if len(t) <= 42 else t[:42].rsplit(" ", 1)[0].rstrip(" ,.;:—-") + "…"
    return ""


def saved(limit: int = 60, skip: tuple[str, ...] = ()) -> list[Session]:
    """The latest conversations, new ones first. skip: the numbers and folders not to show."""
    files = []
    for f in glob.glob(f"{STORE}/projects/*/*.jsonl"):
        if UUID.fullmatch(os.path.basename(f)[:-6]):
            try:
                files.append((os.path.getmtime(f), f))
            except OSError:
                continue
    out = []
    for _, f in sorted(files, reverse=True)[:limit]:
        s = _glance(f, 90_000)
        if s and s.title and s.id not in skip and s.cwd not in skip and s.cwd.startswith(ONLY):
            out.append(s)
    return out


def by_id(sid: str) -> Session | None:
    path = transcript(sid) if sid else ""
    return _glance(path) if path else None


# ── searching by name ────────────────────────────────────────────────────────
def _like(q: str, name: str) -> float:
    """Two short words may be similar by chance."""
    s = label_score(q, name)
    return s if s >= 0.66 or " " in q or " " in name else 0.0


def titled(query: str, items: list[Session]) -> Session | None:
    """A session whose name was said almost in full and without the word “session”."""
    q = norm(query)
    got = [(s_, s) for s in items if len(q.split()) > 1 and (s_ := label_score(q, s.title.replace("-", " "))) >= 0.85]
    return max(got, key=lambda x: (x[0], bool(x[1].pid), x[1].at))[1] if got else None


def rank(query: str, items: list[Session], project: str = "") -> list[Session]:
    """Those that match by name or by project: open ones first, then recent ones. project: only the sessions of this project."""
    if project:
        items = [s for s in items if s.project == project or s.project.startswith(project + "/")]
        if not query:
            return sorted(items, key=lambda s: s.at, reverse=True)
    q = JUNK.sub("", norm(query) + " ").strip() or norm(query)
    names = {p.path: p.title for p in projects()}
    got = []
    for s in items:
        title, name = s.title.replace("-", " "), plain_name(s.project)
        got.append((max(_like(q, title), _like(q, name), 0.95 * _like(q, names.get(s.project, "").replace("-", " ")),
                        0.95 * _like(q, f"{name} {title}")), s))
    best = max((x for x, _ in got), default=0)
    return sorted((s for x, s in got if x >= max(0.6, best - 0.12)), key=lambda s: (bool(s.pid), s.at), reverse=True)
