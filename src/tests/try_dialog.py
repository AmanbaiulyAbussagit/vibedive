"""A conversation with Claude Code without sound: the delay, permissions, a question with options, screen tools."""
import asyncio
import os
import sys
import tempfile
import time

for k in [k for k in os.environ if k.startswith(("CLAUDE_CODE", "CLAUDECODE", "ANTHROPIC"))]:
    del os.environ[k]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.dialog import Dialog  # noqa: E402
from vibedive.sessions import find_project  # noqa: E402


class Ui:
    def __init__(self): self.done, self.text = asyncio.Event(), ""
    def status(self, t): print("   ·", t)
    def say_delta(self, t): self.text += t
    def say_flush(self): pass
    def say(self, t): print("   🔊", t)
    def card(self, t, new=False): pass
    def log(self, t): print("   log", t[:200])
    def claude_state(self, busy, seconds=0):
        if not busy:
            self.done.set()
    async def confirm(self, q, detail="", words=False): print("   ❓", q, "|", detail[:80]); return True
    async def ask(self, q, options=()): print("   ❔", q, list(options)); return "второй"


class Desk:
    async def look(self): return "Окно: brave «Погода»\n1 кнопка «Обновить»", None
    async def act(self, c): print("   screen:", c.replace("\n", " | ")); return "выполнено"


async def main():
    for q in ("бот афиши", "дайджест новостей", "каспи", "карта жк", "обои"):
        p = find_project(q)
        print(f"project “{q}” →", p and os.path.basename(p.path))
    ui = Ui()
    d = Dialog(ui, Desk(), model=sys.argv[1] if len(sys.argv) > 1 else "", mode=sys.argv[2] if len(sys.argv) > 2 else "auto")
    t = time.monotonic()
    await d.open(tempfile.mkdtemp())
    print(f"connected in {time.monotonic() - t:.1f} s")
    for s in ["Привет, Клод! Ты меня слышишь?", "Создай файл привет точка тэ икс тэ со словом тест и скажи, когда готово.",
              "Спроси меня через варианты, какой цвет я хочу: чёрный, белый или серый.", "Что сейчас у меня на экране? И нажми обновить."]:
        ui.done.clear()
        ui.text = ""
        await d.send(s)
        await asyncio.wait_for(ui.done.wait(), 60)
        print(f"“{s}”\n   first word in {d.first_ms:.0f} ms, the whole turn {time.monotonic() - d.t_sent:.1f} s: {ui.text.strip()!r}")
    print("files:", os.listdir(d.cwd), "session", bool(d.session))
    await d.close()


asyncio.run(main())
