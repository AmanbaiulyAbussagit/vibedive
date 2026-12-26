"""Claude Code sessions: which are open, where their windows are, what project they are about, and talking to the one in a terminal."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_claude import Desk  # noqa: E402

from vibedive import live, sessions  # noqa: E402
from vibedive.live import Live, Lost, Tail, brief, events, spoken  # noqa: E402

DEV = f"{sessions.ROOT}/dev"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    return Desk(tmp_path, monkeypatch)


# ── a project by name ─────────────────────────────────────────────────────────
def test_project_names_as_heard(desk):
    desk.projects += [sessions.Project(f"{DEV}/map-studio", "map-studio"), sessions.Project(f"{sessions.ROOT}/claude", "Настройка Claude Code"), sessions.Project(f"{sessions.ROOT}/study", "Учёба")]
    name = lambda q, **kw: (p := sessions.named_project(q, **kw)) and os.path.basename(p.path)  # noqa: E731
    for q in ("Клод Дев", "СлодДев", "СлодDеv", "Clod Dev", "Claude Dev", "клод деф", "клон дев", "клоуд дев"):
        assert name(q, called=True) == "dev", q
    assert name("клот вайб дайв") == name("Клод VibeDive") == name("клот дайв") == "vibedive" and name("дайв") is None
    assert name("клод мап") == "map-studio" and name("мап") is None  # just “мап” is not a project request
    assert name("учёбу") == "study" and name("клод стади") == "study" and name("DEF") == "dev" and name("дев", called=True) is None
    for q in ("клод код", "клод привет", "клод нет", "клод где", "клод стоп", "клод дай", "клод день", "клод давай", "клод да", "клод дверь", "девять", "дела", "стол", "диван", "дискорд", "телеграм"):
        assert name(q) is None, q
    find = lambda q: os.path.basename(sessions.find_project(q).path)  # noqa: E731
    assert find("СиДф") == "dev" and find("вайб дайв") == find("Wite Dive") == find("дайв") == "vibedive"


# ── which there are ──────────────────────────────────────────────────────────
def test_label():
    assert sessions.label(f"{DEV}/vibedive", "Режим Эволюции") == "vibedive · Режим Эволюции"
    assert sessions.label(f"{DEV}/vibedive", "") == "vibedive" and sessions.label("", "Погода") == "Погода" and sessions.label("", "") == ""


def test_opened_with_windows(desk):
    a, b, c = desk.open("Стикеры", f"{DEV}/art-studio"), desk.open("Плашка"), desk.open("", DEV)
    got = {s.pid: s for s in sessions.opened(desk.hj("clients"))}
    assert [got[t.pid].label for t in (a, b, c)] == ["art-studio · Стикеры", "vibedive · Плашка", "dev"]
    assert all(got[t.pid].window["address"] == t.window["address"] for t in (a, b, c))
    a.gone, b.paused = True, True                           # closed; suspended with Ctrl+Z, so it is no longer Claude that listens
    assert [s.pid for s in sessions.opened(desk.hj("clients"))] == [c.pid]


def test_window_is_exact_or_none(desk):
    a, b = desk.open("Плашка"), desk.open("Плашка")          # the same names, but each has its own window: the order of opening tells them apart
    at = lambda: {s.pid: s.window and s.window["address"] for s in sessions.opened(desk.hj("clients"))}  # noqa: E731
    assert at() == {a.pid: "0x1", b.pid: "0x2"}
    desk.others.append({**a.window, "address": "0x9", "stableId": "99", "title": "vim"})      # more windows than tabs: the order cannot be trusted
    assert at() == {a.pid: None, b.pid: None}
    b.publish(title="Другое")
    b.window["title"] = "✳ Другое"
    assert at() == {a.pid: "0x1", b.pid: "0x2"}               # the titles differ, so they will do too


def test_foreign_and_background_sessions_are_not_ours(desk):
    t = desk.open("Плашка")
    path = f"{desk.store}/sessions/{t.pid}.json"
    text = open(path, encoding="utf-8").read()
    for a, b in (('"entrypoint": "cli"', '"entrypoint": "sdk-py"'), ('"interactive"', '"bg"'), ('"777"', '"778"')):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(a, b))
        assert not sessions.opened(desk.hj("clients"))


def test_on_screen():
    w = lambda a, ws, f, **kw: {"address": a, "workspace": {"id": ws}, "focusHistoryID": f, **kw}  # noqa: E731
    mons = [{"activeWorkspace": {"id": 1}, "specialWorkspace": {"id": 0}}, {"activeWorkspace": {"id": 3}, "specialWorkspace": {"id": -98}}]
    some = [w("a", 1, 2), w("b", 1, 0), w("c", 2, 1), w("d", 3, 3), w("e", -98, 4), w("f", 1, 5, hidden=True)]
    assert sessions.on_screen(some, mons) == ["b", "a", "d", "e"]
    assert sessions.on_screen([w("a", 1, 0, fullscreen=2), w("b", 1, 1)], mons) == ["a"]      # nothing is visible under a full-screen window


def test_project_is_where_the_work_is(desk):
    cd = '{"cwd":"%s"}{"file_path":"%s/daemon.py"}' % (DEV, f"{DEV}/vibedive/vibedive")
    assert sessions.about(f"{DEV}/vibedive/tests", "") == (f"{DEV}/vibedive", True)
    assert sessions.about(DEV, cd * 3) == (f"{DEV}/vibedive", True)
    assert sessions.about(DEV, f"посмотри {DEV}/vibedive и {DEV}/vibedive/x " * 9) == (DEV, False)  # to mention is not to work on
    relative = DEV.replace(os.path.expanduser('~') + '/', '~/', 1)
    assert sessions.about(DEV, 'cd ~/Projects/dev/art-studio && ls {"command":"cd \\"~/Projects/dev/art-studio\\" && npm t"}'.replace('~/Projects/dev', relative)) == (f"{DEV}/art-studio", True)
    assert sessions.about(sessions.ROOT, "") == ("", False) and sessions.about("/tmp/x", "") == ("", False)


def test_saved(desk):
    ids = [f"{i:08d}-1111-4111-8111-111111111111" for i in range(5)]
    desk.save("Погода", sessions.ROOT, ids[0], at=5000, voice=True)
    desk.save("", f"{DEV}/vibedive", ids[1], at=4000)
    desk.save("Стикеры", f"{DEV}/art-studio", ids[2], at=3000)
    desk.save("Скрытая", f"{DEV}/vibedive/skills", ids[3], at=6000)
    desk.save("Помощник", f"{DEV}/vibedive", "agent-a1", at=7000)  # not a conversation with a human
    got = sessions.saved(skip=(f"{DEV}/vibedive/skills", ids[2]))
    assert [(s.label, s.voice) for s in got] == [("Погода", True), ("vibedive · Привет, сделай дело", False)]
    assert sessions.by_id(ids[2]).label == "art-studio · Стикеры" and sessions.by_id("нет") is None


def test_title_far_from_the_end(desk):
    """In one long turn the name moves megabytes away from the end of the file."""
    sid = "00000009-1111-4111-8111-111111111111"
    path = desk.save("Большая работа", f"{DEV}/vibedive", sid)
    with open(path, "a", encoding="utf-8") as f:
        f.write(('{"type":"user","cwd":"%s","toolUseResult":"%s"}\n' % (DEV, "x" * 9000)) * 90)
    assert sessions.by_id(sid).title == "Большая работа"


def test_find_by_words(desk):
    a = desk.open("ИИ-агент для рисования стикеров", f"{DEV}/art-studio")
    desk.open("Окна и обои", f"{sessions.ROOT}/desktop")
    desk.save("Старые стикеры", f"{DEV}/art-studio", "00000001-1111-4111-8111-111111111111")
    now = sessions.opened(desk.hj("clients"))
    some = now + sessions.saved(skip=tuple(s.id for s in now))
    find = lambda q: [s.title for s in sessions.rank(q, some)]  # noqa: E731
    assert find("про стикеры")[0] == a.title and find("проект рабочий стол") == ["Окна и обои"] and find("обои") == ["Окна и обои"]
    assert not find("в платонусе") and not find("банан")


# ── what is spoken ───────────────────────────────────────────────────────────
def test_spoken():
    assert spoken("**Готово.** Правка в `~/Projects/vibedive/src/vibedive/live.py`, см. [сайт](https://x.y/z)") == "Готово. Правка в live.py, см. сайт."
    assert spoken("## Итог\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- [x] первое\n2. второе\n```py\nprint()\n```\n---") == "Итог.\nпервое.\nвторое."
    assert spoken("имя_файла и 2*3*4") == "имя_файла и 2*3*4" + "." and spoken("```\nкод\n```") == ""


def test_brief():
    assert brief("Коротко.", 350) == ("Коротко.", "")
    text = "Первое предложение. " * 10 + "Хвост."
    head, rest = brief(text, 100)
    assert head.endswith("предложение.") and 80 <= len(head) <= 100 and len(head) + len(rest) + 1 == len(text)
    head, rest = brief("слово " * 200, 100)
    assert len(head) <= 100 and rest and head.endswith("слово")


def test_events_skip_foreign_rows():
    rows = (b'{"type":"assistant","isSidechain":true,"message":{"stop_reason":"end_turn","content":[{"type":"text","text":"\xd0\xb0"}]}}\n'
            b'{"type":"assistant","isApiErrorMessage":true,"message":{"stop_reason":"stop_sequence","content":[{"type":"text","text":"API Error: 529"}]}}\n'
            b'{"type":"user","message":{"content":[{"type":"tool_result"}]}}\n{"broken\n'
            b'{"type":"call-started","name":"Bash","input":{"description":"ls"},"toolUseId":"t1"}\n'
            b'{"type":"queue-operation","operation":"remove"}\n{"type":"system","subtype":"turn_duration"}\n')
    assert events(rows) == [("failed", "API Error: 529"), ("tool", "Bash", {"description": "ls"}, "t1"), ("taken",), ("end",)]


def test_tail_reads_only_new(desk):
    t = desk.open("Плашка")
    s, = sessions.opened(desk.hj("clients"))
    tail = Tail(s)
    assert tail.read()[1] == []                              # do not retell the old
    t.write(t.answer("Новое."))
    with open(t.path, "ab") as f:
        f.write(b'{"type":"system",')                       # the line is still being written
    assert tail.read()[1] == [("said", "Новое.", True)] and tail.read()[1] == []
    with open(t.path, "ab") as f:
        f.write(b'"subtype":"turn_duration"}\n')
    assert tail.read()[1] == [("end",)]
    old = desk.save("Прошлый", f"{DEV}/vibedive", "00000077-1111-4111-8111-111111111111")
    t.publish(id="00000077-1111-4111-8111-111111111111")      # /resume in the same window: do not read a long old conversation aloud
    assert tail.read()[1] == [] and s.id.startswith("00000077")
    t.path = old
    t.write(t.answer("Дальше."))
    assert tail.read()[1] == [("said", "Дальше.", True)]
    t.publish(id="00000078-1111-4111-8111-111111111111")      # /clear: there is no file yet, it appears with the first request
    assert tail.read()[1] == []
    t.path = t.path.replace("00000077", "00000078")
    t.write({"type": "user", "promptSource": "typed", "message": {"content": "привет"}})
    assert tail.read()[1] == [("heard", "привет")]


# ── the conversation ─────────────────────────────────────────────────────────
class Ui:
    """The main module as Live sees it."""
    awake, hushed, hears = True, False, False

    def __init__(self): self.said, self.cards, self.lines, self.ends, self.asked, self.answers, self.logs, self.waiting, self.left = [], [], [], [], [], [], [], None, 0
    def go(self, coro): return asyncio.create_task(coro)
    def say_delta(self, t): self.said.append(t)
    def say_flush(self): pass
    def card(self, t, new=False): self.cards.append(t)
    def status(self, t): self.lines.append(t)
    def tag(self): pass
    def log(self, t): self.logs.append(t)
    def say(self, t): self.said.append(t)
    def phase(self, *a, **kw): pass
    def claude_state(self, busy, seconds=0): self.ends.append(round(seconds, 1))
    def live_gone(self, why=""): self.left += 1

    async def ask(self, question, options=None, hint=""):
        self.asked.append(question)
        self.waiting = asyncio.get_running_loop().create_future()
        if self.answers:
            self.waiting.set_result(self.answers.pop(0))
        return await self.waiting

    def give_answer(self, text):
        if self.waiting and not self.waiting.done():
            self.waiting.set_result(text)


def talk(fn):
    """Connect to an open session and talk."""
    def test(tmp_path, monkeypatch):
        monkeypatch.setattr(live, "TICK", 0.01)
        monkeypatch.setattr(live, "SETTLE", 0.2)
        desk = Desk(tmp_path, monkeypatch)

        async def h(f, *a): return f(*a)

        async def main():
            ui = Ui()
            desk.hands = desk
            v = Live(ui, desk, h, read=60)

            async def until(what):
                for _ in range(400):
                    if what():
                        return
                    await asyncio.sleep(0.01)
                raise AssertionError("не дождались")

            async def join(t):
                await v.attach(next(s for s in sessions.opened(desk.hj("clients")) if s.pid == t.pid))
            await fn(desk, ui, v, join, until)
            await v.close()
        asyncio.run(main())
    test.__name__, test.__doc__ = fn.__name__, fn.__doc__
    return test


@talk
async def test_message_and_answer(desk, ui, v, join, until):
    t = desk.open("Плашка")
    t.line = "мой черновик"
    await join(t)
    assert v.label == "vibedive · Плашка" and v.cwd == f"{DEV}/vibedive" and not v.busy
    await v.send("Поправь  кнопку")
    assert t.got == ["Поправь кнопку"] and t.line == "мой черновик" and v.busy and v.turn and not desk.focused      # the draft is in place, the focus is untouched
    t.write({"type": "call-started", "name": "Read", "input": {"file_path": "/a/main.qml"}, "toolUseId": "1"}, t.answer("Сейчас посмотрю.", last=False),
            {"type": "assistant", "message": {"stop_reason": "tool_use", "content": [{"type": "tool_use", "name": "Read", "id": "1", "input": {"file_path": "/a/main.qml"}}]}})
    await until(lambda: ui.said)
    t.finish("**Готово.** Кнопка больше. " + "Подробности в файле. " * 5)
    await until(lambda: ui.ends)
    assert ui.lines == ["Читаю main.qml"] and ui.said == ["Сейчас посмотрю.", "Готово. Кнопка больше. Подробности в файле. Остальное на экране."]
    assert not v.busy and not v.turn and v.rest.startswith("Подробности") and not ui.cards      # the window is visible: no card is needed


@talk
async def test_answer_from_a_hidden_window_is_shown(desk, ui, v, join, until):
    t = desk.open("Плашка", space=2)
    await join(t)
    await v.send("Привет")
    t.finish("Привет!")
    await until(lambda: ui.ends)
    assert ui.said == ui.cards == ["Привет!"] and t.got == ["Привет"]


@talk
async def test_busy_session_takes_the_message_in_line(desk, ui, v, join, until):
    t = desk.open("Плашка", status="busy")
    await join(t)
    assert v.turn and not v.busy
    await v.send("И ещё проверь тесты")
    assert t.got and v.queued and v.busy
    t.write({"type": "system", "subtype": "turn_duration"})      # it finished the earlier work, our request is still ahead
    await asyncio.sleep(0.05)
    assert v.busy and not ui.ends
    t.write({"type": "queue-operation", "operation": "dequeue"}, {"type": "user", "promptSource": "queued", "message": {"content": "И ещё проверь тесты"}})
    t.finish("Тесты прошли.")
    await until(lambda: ui.ends)
    assert ui.said == ["Тесты прошли."] and not v.busy


@talk
async def test_first_enter_may_be_lost(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    t.deaf = 1
    await v.send("Привет")
    assert t.got == ["Привет"] and t.keys == ["ctrl+s", "Return", "Return"]
    t.finish("И тебе.")
    await until(lambda: ui.ends)
    t.deaf = 9
    with pytest.raises(Lost, match="Не вижу"):
        await v.send("Ещё раз")
    assert not v.busy


@talk
async def test_slash_is_not_a_command(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    typed = []
    t.type = typed.append
    t.deaf = 0
    asyncio.get_running_loop().call_later(0.3, lambda: t.write({"type": "user", "promptSource": "typed", "message": {"content": "/model haiku"}}))
    await v.send("/model haiku")
    assert typed == [" /model haiku"]
    with pytest.raises(Lost, match="меняется в её окне"):
        await v.set_model("haiku")


@talk
async def test_permission(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    for answer, key, then in (("да", "1", "busy"), ("нет", "Escape", "idle"), ("второй", "2", "busy")):
        t.keys.clear()
        ui.answers = [answer]
        t.ask("permission prompt")
        await until(lambda: key in t.keys)
        assert t.status == then and "Можно?" in ui.asked[-1]
        await asyncio.sleep(0.05)
        t.publish(status="idle")
        await asyncio.sleep(1.1)


@talk
async def test_question_answered_by_number_and_by_words(desk, ui, v, join, until):
    t = desk.open("Плашка", status="waiting", waits="input needed")      # it asked before we connected
    ui.answers = ["давай второй"]
    await join(t)
    await until(lambda: len(t.keys) == 3)
    assert t.keys == ["ctrl+s", "2", "ctrl+s"] and ui.asked == ["Клод задал вопрос, он на экране."]
    await asyncio.sleep(0.05)
    t.keys.clear()
    ui.answers = ["Лучше синий, и покрепче"]
    t.ask()
    await until(lambda: t.got)
    assert t.got == ["Лучше синий, и покрепче"] and t.keys == ["Escape", "ctrl+s", "Return"]


@talk
async def test_several_questions_in_a_row(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    taps = []
    t.tap = lambda key, mods="": mods or (taps.append(key), t.publish(status="busy", waits="") if len(taps) == 2 else None)
    ui.answers = ["первый", "третий"]
    t.ask()
    await until(lambda: len(taps) == 2)
    assert taps == ["1", "3"] and len(ui.asked) == 2


@talk
async def test_question_in_a_hidden_window(desk, ui, v, join, until):
    """The window does not come forward by itself: the human may be typing in another one, and Enter would answer for them."""
    t = desk.open("Плашка", space=2)
    await join(t)
    ui.answers = ["нет"]
    t.ask()
    await until(lambda: ui.asked)
    await asyncio.sleep(0.05)
    assert ui.asked == ["Клод задал вопрос. Показать?"] and not desk.focused and not t.keys
    t.publish(status="idle", waits="")
    await asyncio.sleep(0.05)
    ui.answers = ["да", "первый"]
    t.ask()
    await until(lambda: "1" in t.keys)
    assert desk.focused == [t.window["address"]]


@talk
async def test_question_before_sending(desk, ui, v, join, until):
    """A mod may ask before every message (effort-band used to). It must not be bypassed."""
    t = desk.open("Плашка")
    t.guard, t.line = True, "мой черновик"
    await join(t)
    ui.answers = ["да"]
    await v.send("Поправь кнопку")
    await until(lambda: t.got and t.keys[-1] == "ctrl+s")
    assert t.got == ["Поправь кнопку"] and t.line == "мой черновик" and "Отправить?" in ui.asked[0] and v.busy and not t.effort
    t.finish("Готово.")
    await until(lambda: ui.ends)
    ui.answers = ["нет"]
    await v.send("Удали всё")
    await until(lambda: len(ui.ends) == 2)
    await asyncio.sleep(2.2)                                 # and Enter is not pressed a second time
    assert len(t.got) == 1 and "Удали всё" in t.line and not v.busy and t.status == "idle"


@talk
async def test_trouble_inside_a_question_is_told(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    t.tap = lambda key, mods="": None
    ui.answers = ["Своими словами, пожалуйста"]
    t.ask()
    await until(lambda: ui.said)
    assert "не закрывается" in ui.said[0]


@talk
async def test_question_answered_by_hand(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    t.ask()
    await until(lambda: ui.asked)
    t.publish(status="busy", waits="")
    await until(lambda: ui.waiting.done())
    await asyncio.sleep(0.05)
    assert not t.keys and not v.listening


@talk
async def test_question_that_does_not_close(desk, ui, v, join, until):
    t = desk.open("Плашка", status="waiting", waits="input needed")
    await join(t)
    t.tap = lambda key, mods="": None
    with pytest.raises(Lost, match="не закрывается"):
        await v.send("Своими словами, пожалуйста")


@talk
async def test_stop(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    await v.interrupt()
    assert not t.keys                                        # it does nothing: an extra Escape would open the list of messages
    await v.send("Начни большое дело")
    await v.interrupt()
    assert t.keys[-1] == "Escape" and not v.busy
    await until(lambda: ui.ends)
    assert not v.turn and not ui.said


@talk
async def test_closed_and_hidden(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    t.gone = True
    with pytest.raises(Lost, match="уже закрыта"):
        await v.send("Ты тут?")
    await until(lambda: ui.left)
    assert v.client is None and not v.here
    b, c = desk.open("Другая"), desk.open("Другая")
    desk.others.append({**b.window, "address": "0x9", "stableId": "99", "title": "vim"})
    with pytest.raises(Lost, match="окна я не вижу"):
        await join(c)


@talk
async def test_limit(desk, ui, v, join, until):
    t = desk.open("Плашка")
    await join(t)
    await v.send("Привет")
    t.publish(status="idle")
    t.write({"type": "assistant", "isApiErrorMessage": True, "message": {"stop_reason": "stop_sequence", "content": [{"type": "text", "text": "You've hit your session limit"}]}})
    await until(lambda: ui.ends)
    assert ui.said == ["Лимит подписки Claude на сейчас закончился. Быстрые команды продолжают работать."] and ui.logs


@talk
async def test_new_title_and_new_talk_in_the_same_window(desk, ui, v, join, until):
    t = desk.open("", DEV)
    await join(t)
    assert v.label == "dev"
    await v.send("Почини плашку")
    t.write({"type": "assistant", "message": {"stop_reason": "tool_use", "content": [{"type": "tool_use", "name": "Edit", "id": "1", "input": {"file_path": f"{DEV}/vibedive/overlay/shell.qml"}}]}}, *[
        {"type": "user", "cwd": f"{DEV}/vibedive", "message": {"content": []}}] * 2)
    t.publish(title="Починка плашки")
    t.finish("Починила.")
    await until(lambda: ui.ends and v.label == "vibedive · Починка плашки")  # the project is clear once the work has started
