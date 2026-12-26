"""Capture the pill states on the isolated test desktop. Run from src/:

    tests/nest.sh start
    (eval "$(tests/nest.sh env)"; .venv/bin/python tests/look.py FOLDER)
    tests/nest.sh stop
"""
import asyncio
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["VIBEDIVE_NAME"] = "vibedive-look"
from vibedive.config import RUN  # noqa: E402
from vibedive.panel import Panel  # noqa: E402

OUT = sys.argv[1]
ANSWER = "Готово. Бот теперь повторяет запрос, если сайт не ответил, и пишет об этом в журнал. Проверила на трёх адресах, всё работает.\n\nОстался один вопрос: как часто проверять новые события?"


async def main():
    os.makedirs(RUN, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    p = Panel(lambda m: None)
    await p.start()
    await asyncio.sleep(1.0)

    async def shot(name, wait=0.45):
        await asyncio.sleep(wait)
        await asyncio.to_thread(subprocess.run, ["/usr/bin/grim", "-g", "300,0 680x420", f"{OUT}/{name}.png"])

    p.state(shown=True, phase="idle", mode="", line="")
    await shot("1-слушает")
    p.state(phase="hear", line="Открой почту и найди письма от")
    for v in (0.3, 0.8, 0.5, 0.9):
        p.level(v)
        await asyncio.sleep(0.07)
    await shot("2-слышит", 0.05)
    p.state(phase="act", line="Нажимаю «Написать»")
    await shot("3-делает")
    p.state(phase="idle", line="Нет номера 40", signal="warn")
    await shot("4-предупреждение")
    p.state(phase="idle", line="")
    p.ask("Отправить письмо?", "Кому: mama@example.com\nТема: Привет")
    await shot("5-вопрос")
    p.ask()
    p.state(phase="speak", mode="Клод", line="")
    p.card(ANSWER)
    p.read(120)
    await shot("6-клод", 0.7)
    p.card("")
    p.ask("Как часто проверять новые события?", "", ["Раз в час", "Два раза в день", "Раз в день утром"])
    await shot("7-варианты")
    p.ask()
    p.state(phase="idle", mode="vibedive · Бесплатный аналог Skydive для Linux", line="")
    await shot("8-сессия")
    p.state(phase="hear", line="Поправь кнопку отправки и проверь тесты")
    p.level(0.8)
    await shot("9-сессия-слышит")
    p.state(phase="idle", mode="freefall-linux-live · Категории и конкурсы проекта с очень длинным названием", line="")
    await shot("10-длинное-название")
    p.ask("Клод задал вопрос, он на экране.", "", None, "Назови номер или ответь словами")
    await shot("11-ответ-словами")
    p.stop()

asyncio.run(main())
