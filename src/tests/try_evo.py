"""Evolution mode without a voice and a screen: requests as text, Claude writes real commands into a temporary folder.

    .venv/bin/python tests/try_evo.py sonnet "Сделай команду, которая говорит, сколько места на диске"
Spends the subscription limit. The phrases Claude tries out are carried out only if they are its own programs.
"""
import asyncio
import os
import sys
import tempfile
import time

for k in [k for k in os.environ if k.startswith(("CLAUDE_CODE", "CLAUDECODE", "ANTHROPIC"))]:
    del os.environ[k]
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from pathlib import Path  # noqa: E402

from fakes import NAMES  # noqa: E402
from fakes import Pupil as Fake  # noqa: E402

from vibedive.act import Actor  # noqa: E402
from vibedive.dialog import Dialog  # noqa: E402
from vibedive.grammar import Grammar  # noqa: E402
from vibedive.learn import Learned  # noqa: E402

ASK = ["Сделай команду, которая говорит, сколько свободного места на диске."]


class Ui(Fake):
    def __init__(self, tmp: Path):
        learned = Learned(str(tmp / "skills"))
        super().__init__(learned, Grammar(NAMES, learned), tmp)
        self.done, self.text = asyncio.Event(), ""
        self.hands = Actor.__new__(Actor)
        self.hands.pulls = set()

    def status(self, t): print(f"   {time.monotonic() - T:5.1f} · {t}")
    def log(self, t): print("         log:", t[:200])
    def say_delta(self, t): self.text += t
    def say_flush(self): self.text += "\n"
    def card(self, t, new=False): pass
    def restart_later(self): print("         restart")
    def claude_state(self, busy, seconds=0): self.done.clear() if busy else self.done.set()

    async def confirm(self, q, detail="", **kw):
        print("   ❓", q, "|", detail[:200])
        return True

    async def ask(self, q, options=()):
        print("   ❔", q, list(options))
        return "как тебе кажется лучше"

    async def rehearse(self, phrase):
        said = []
        for c in self.grammar.parse(phrase).cmds:
            if c.op != "skill":
                return f"«{phrase}» — встроенная команда: {c.say}"
            for what, line, args in self.learned.get(c.a["name"]).steps(c.a["slots"]):
                if what == "run":
                    r = await self.hands.script(line, args, self.learned.dir)
                    said.append(r.say if r.ok else "ошибка: " + r.note)
                else:
                    said.append(f"[{line}]")
        print("         trying:", phrase, "→", said)
        return "Вслух прозвучало бы: " + " ".join(said) if said else "Помощник эту фразу не понял."


async def main():
    global T
    ui = Ui(Path(tempfile.mkdtemp()))
    os.makedirs(ui.learned.dir)
    ui.hear("Сколько места на диске", s=7.0, did=["open терминал"])
    ui.hear("Твой Ватсап", s=2.3, did=["click 24"], bad=True)
    d = Dialog(ui, None, model=sys.argv[1] if len(sys.argv) > 1 else "", extra=ui.teacher.task(), more=ui.teacher.tools)
    d.tools = object()
    d.cwd = ui.learned.dir
    T = time.monotonic()
    await d.open()
    print(f"connected in {time.monotonic() - T:.1f} s")
    for s in sys.argv[2:] or ASK:
        ui.text, T = "", time.monotonic()
        print(f"«{s}»")
        await d.send(s)
        await asyncio.wait_for(ui.done.wait(), 240)
        print(f"   {time.monotonic() - T:5.1f} s. Claude: {ui.text.strip()}")
    await d.close()
    print("\n" + (open(ui.learned.path).read().split("\n\n", 1)[-1] if ui.learned.items else "nothing was learned"))
    for f in sorted(os.listdir(ui.learned.dir)):
        if not f.startswith((".", "commands", "__")):
            print(f"── {f}\n{open(os.path.join(ui.learned.dir, f)).read()}")


if __name__ == "__main__":
    asyncio.run(main())
