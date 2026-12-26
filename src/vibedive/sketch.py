"""Drawing: what the person circled on the screen while talking.

The pill draws (overlay/Draw.qml), and only the bounds of the marks in logical pixels come here.
One colour is one number; screenshots are in the Marks folder of your pictures.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

from .ax import El
from .desk import jpeg
from .lang import RU, tr

SENT = os.path.expanduser("~/.cache/mark/sent")
KEEP_DAYS = 7
COLORS = {"red": "красный", "yellow": "жёлтый", "green": "зелёный", "blue": "синий", "purple": "фиолетовый"} if RU else {c: c for c in ("red", "yellow", "green", "blue", "purple")}
KINDS = tr({"pen": "обведено", "box": "рамка"}, {"pen": "circled", "box": "box"})
MEANT = tr("Фраза — о них: «это», «сюда», «здесь» и названия цветов указывают на пометки. Сами пометки нарисованы поверх экрана, в программе их нет.",
           "The phrase is about them: “this”, “here”, “there” and colour names point to the marks. The marks are drawn over the screen, the app itself does not have them.")


@dataclass
class Sketch:
    marks: list[dict]            # { type, color, box: [x1, y1, x2, y2], to: [x, y] }
    marked: object               # the screenshot with the marks and without them (PIL)
    clean: object
    logical: float               # the width of the screen in logical pixels
    paths: tuple[str, str] | None = None

    def __post_init__(self):
        self.jpeg, self.scale = jpeg(self.marked, self.logical)

    def places(self, k: float, els: list[El] = ()) -> str:
        """The marks by colour; k: how many screenshot pixels there are in a logical one. els: the elements of the window, some of them are marked."""
        rows, groups = [], {}
        for m in self.marks:
            groups.setdefault(m["color"], []).append(m)
        for n, (c, ms) in enumerate(groups.items(), 1):
            for m in ms:
                px = lambda v: [round(x * k) for x in v]  # noqa: E731
                where = tr("стрелка указывает на", "an arrow points to") + f" {px(m['to'])}" if m["type"] == "arrow" else f"{KINDS[m['type']]} {px(m['box'])}"
                got = "; ".join(tr(f"{e.n} «{e.name[:50]}»", f"{e.n} “{e.name[:50]}”") for e in self.under(m, els))
                rows.append(f"{n}. {COLORS[c]}: {where}" + (tr(", элементы: ", ", elements: ") + got if got else ""))
        return "\n".join(rows)

    @staticmethod
    def under(m: dict, els: list[El]) -> list[El]:
        """The elements inside what was circled or under the tip of an arrow. If a part of a big button was circled, that counts too."""
        def at(e, x, y):
            return abs(e.x - x) <= e.w / 2 and abs(e.y - y) <= e.h / 2
        x1, y1, x2, y2 = m["box"]
        if m["type"] != "arrow" and (inside := [e for e in els if x1 <= e.x <= x2 and y1 <= e.y <= y2]):
            return inside[:12]
        x, y = m["to"] if m["type"] == "arrow" else ((x1 + x2) / 2, (y1 + y2) / 2)
        return sorted((e for e in els if at(e, x, y)), key=lambda e: e.w * e.h)[:1]

    def for_pilot(self, els: list[El]) -> str:
        return tr("Пользователь отметил места на снимке, координаты в пикселях снимка", "The user marked places on the screenshot, coordinates are in screenshot pixels") + f":\n{self.places(1 / self.scale, els)}\n{MEANT}"

    def save(self) -> tuple[str, str]:
        """Files for Claude Code: with the marks and without. Those older than a week are deleted."""
        if self.paths is None:
            os.makedirs(SENT, exist_ok=True)
            for f in os.scandir(SENT):
                if re.fullmatch(r"[\d-]+(?:-clean)?\.png", f.name) and time.time() - f.stat().st_mtime > KEEP_DAYS * 86400:
                    os.unlink(f.path)
            base = os.path.join(SENT, time.strftime("%Y%m%d-%H%M%S"))
            self.paths = f"{base}.png", f"{base}-clean.png"
            for im, p in zip((self.marked, self.clean), self.paths):
                im.save(p, "PNG", compress_level=1)
        return self.paths

    def for_claude(self) -> str:
        """A note added to the phrase. It can be a single line: it is typed into a terminal window without line breaks."""
        marked, clean = self.save()
        head = tr(f"Я обвёл это на экране. Снимок с пометками: {marked} — посмотри его через Read. Без пометок: {clean}. Координаты в пикселях этих снимков:",
                  f"I marked this on the screen. The screenshot with my marks: {marked} — look at it with Read. Without marks: {clean}. Coordinates are in pixels of these screenshots:")
        return f"\n\n({head}\n{self.places(self.marked.width / self.logical)}\n{MEANT})"


__all__ = ["Sketch"]
