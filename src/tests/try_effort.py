"""How long to wait for the first word and the result with different models and efforts: try_effort.py model effort"""
import asyncio
import os
import sys
import tempfile
import time
import warnings

warnings.filterwarnings("ignore")
for k in [k for k in os.environ if k.startswith(("CLAUDE_CODE", "CLAUDECODE", "ANTHROPIC"))]:
    del os.environ[k]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.dialog import Dialog  # noqa: E402


class Ui:
    def __init__(self): self.done, self.text = asyncio.Event(), ""
    def __getattr__(self, n): return lambda *a, **k: None
    def say_delta(self, t): self.text += t
    def claude_state(self, busy, seconds=0):
        if not busy:
            self.done.set()


async def main(model, effort):
    ui = Ui()
    d = Dialog(ui, None, model=model, mode="auto", effort=effort)
    await d.open(tempfile.mkdtemp())
    out = []
    for s in ["Почему небо голубое?", "Создай файл покупки, в нём молоко, хлеб и сыр. На экране не открывай.", "Посоветуй, с чего начать учить программирование."]:
        ui.done.clear()
        ui.text = ""
        await d.send(s)
        await asyncio.wait_for(ui.done.wait(), 50)
        out.append(f"{d.first_ms / 1000:.1f}/{time.monotonic() - d.t_sent:.1f} s “{ui.text.strip()[:70]}”")
    print(f"{model or 'default'} {effort or '-'}: " + " | ".join(out), flush=True)
    await d.close()


asyncio.run(main(sys.argv[1], sys.argv[2]))
