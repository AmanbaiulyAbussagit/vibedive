"""The whole main module, but with a fake screen, voice and models: what the assistant does with a phrase and what it learns."""
import asyncio
import os
import time
import types

import pytest
from fakes import NAMES, WRITE, live, utterance

from vibedive import daemon
from vibedive.act import Done
from vibedive.decide import Verdict
from vibedive.grammar import Grammar
from vibedive.learn import Skill, Story
from vibedive.task import Outcome


# ── learned commands ─────────────────────────────────────────────────────────
@live
async def test_command_for_one_program(d):
    """2026-12-23: any command tied to a program failed with an internal error."""
    d.learned.save(Skill("письмо", ["создай новое письмо"], ["press ctrl+n"], where="brave-origin"))
    await d.hear("Создай новое письмо")
    assert ("key", ["ctrl", "n"]) in d.hands.log and d.last.how == "выучено" and d.last.ok
    d.desk.win["class"], d.verdicts = "kitty", [Verdict("noise", 0.9)]
    await d.hear("Создай новое письмо")                     # in a terminal the same phrase means something else
    assert not any(x[0] == "key" for x in d.hands.log) and d.last.how == "шум"


@live
async def test_steps_go_in_order_and_speak(d):
    os.makedirs(d.learned.dir)
    with open(d.learned.dir + "/hi.sh", "w") as f:
        f.write("#!/bin/sh\necho \"В городе $1 тепло\"\n")
    d.learned.save(Skill("утро", ["утро в {городе}"], ["открой ютуб", "run sh ./hi.sh {городе}", "press f"]))
    await d.hear("Утро в Новой Алме, пожалуйста")
    assert d.actor.ran == ["Открываю YouTube"] and d.said == ["В городе Новой Алме тепло"] and ("key", ["f"]) in d.hands.log
    assert (d.last.how, d.last.did, d.last.ok) == ("выучено", ["утро"], True)


@live
async def test_failed_step_stops_the_rest(d):
    d.learned.save(Skill("утро", ["доброе утро"], ["run echo нет сети >&2; exit 1", "открой ютуб"]))
    await d.hear("Доброе утро")
    assert not d.actor.ran and not d.last.ok and d.last.note == "нет сети"
    d.learned.save(Skill("уборка", ["уборка"], ["закрой телеграм", "открой ютуб"]))
    d.actor.bad["close"] = Done(note="Telegram не открыт")            # there is nothing to close: work goes on
    await d.hear("Уборка")
    assert d.actor.ran == ["Закрываю Telegram", "Открываю YouTube"] and d.last.ok


@live
async def test_missing_button_is_given_to_claude(d):
    d.learned.save(Skill("отчёт", ["отправь отчёт"], ["открой почту", "click «Отчёт»"], about="Отправляет отчёт"))
    d.actor.ax.els, d.verdicts, d.plans = [], [Verdict("screen", 0.8)], [Outcome(steps=["click 3"])]
    d.actor.app = lambda: asyncio.sleep(0, "brave-origin")
    started = time.monotonic()
    await d.hear("Отправь отчёт")
    (phrase, before), = d.tasks
    assert phrase == "Отправь отчёт (Отправляет отчёт)" and "открой почту" in before and d.last.ok and time.monotonic() - started > 3.5      # the button was waited for


@live
async def test_command_calling_itself_stops(d):
    d.learned.save(Skill("а", ["первая команда"], ["вторая команда"]))
    d.learned.save(Skill("б", ["вторая команда"], ["первая команда"]))
    await d.hear("Первая команда")
    assert not d.last.ok and "сама себя" in d.last.note


@live
async def test_question_before_risky_command(d):
    d.learned.save(Skill("чистка", ["очисти загрузки"], ["открой ютуб"], ask="Удалить всё из загрузок?"))
    await d.hear("Очисти загрузки", "нет")
    assert d.asked == ["Удалить всё из загрузок?"] and not d.actor.ran and d.last.note == "ты отказался"
    await d.hear("Очисти загрузки", "да")
    assert d.actor.ran == ["Открываю YouTube"]


# ── the fast model, the pilot and habits ─────────────────────────────────────
@live
async def test_habit_after_second_time(d):
    yes = Verdict("screen", 0.8, 0.8, 14, 0.98)
    for n in (1, 2):
        d.verdicts = [yes]
        await d.hear("Создай новое письмо")
        assert d.last.how == "быстрая модель" and len(d.learned.items) == n - 1
    s, = d.learned.items
    assert (s.do, s.where, s.auto) == (["click «Написать»"], "brave-origin", True)
    await d.hear("Создай новое письмо")                     # without a model: verdicts is empty
    assert d.last.how == "выучено" and ("click", "left", 1) in d.hands.log
    await d.hear("Не то", "неважно")
    assert not d.learned.items and d.diary.items[-2].bad


@live
async def test_own_words_for_known_command(d):
    v = Verdict("vol_up", 0.9, 0.9, phrase="громче")
    for _ in range(2):
        d.verdicts = [v]
        await d.hear("Что-то плохо слышно")
        assert d.actor.ran == ["Громче"]
    await d.hear("Что-то плохо слышно")
    assert d.actor.ran == ["Громче"] and d.last.how == "выучено" and d.learned.items[0].auto


@live
async def test_pilot_offers_to_remember_once(d):
    done = lambda: Outcome(steps=["click 5", "press enter"], replay=["click «Входящие»", "press enter", "look"], where="brave-origin")  # noqa: E731
    d.verdicts, d.plans = [Verdict("screen", 0.8)], [done()]
    await d.hear("Покажи мне входящие письма")
    assert not d.asked
    d.verdicts, d.plans = [Verdict("screen", 0.8)], [done()]
    await d.hear("Покажи мне входящие письма", "нет")
    assert len(d.asked) == 1 and not d.learned.items
    d.verdicts, d.plans = [Verdict("screen", 0.8)], [done()]
    await d.hear("Покажи мне входящие письма")
    assert not d.asked                                       # do not bother with the same thing a second time
    d.diary.items.clear()
    for a in ((), ("да",)):
        d.verdicts, d.plans = [Verdict("screen", 0.8)], [done()]
        await d.hear("Покажи мне входящие письма", *a)
    assert d.learned.items[0].do == ["click «Входящие»", "press enter"] and d.learned.items[0].where == "brave-origin"


@live
async def test_learned_commands_are_known_to_the_fast_model(d):
    d.learned.save(Skill("погода", ["погода"], ["открой ютуб"], about="Говорит погоду"))
    d.verdicts = [Verdict("my0", 0.9, 0.9, phrase="погода")]
    await d.hear("Скажи, тепло ли на улице")
    assert d.mine == [("погода", "Говорит погоду")] and d.actor.ran == ["Открываю YouTube"] and d.last.how == "быстрая модель"


@live
async def test_talk_nearby_is_ignored(d):
    d.verdicts = [Verdict("noise", 0.95)]
    await d.hear("А он ей и говорит, приходи завтра")
    assert not d.tasks and not d.actor.ran and d.last.how == "шум"
    n = len(d.diary.items)
    await d.hear("Да")                                       # nothing was asked
    assert len(d.diary.items) == n
    await d.hear("Не то")                                    # and nothing was done
    assert not d.asked


@live
async def test_correction_knows_the_last_request(d):
    d.verdicts, d.plans = [Verdict("screen", 0.8)], [Outcome(steps=["open письмо от мамы"])]
    await d.hear("Открой письмо от мамы")
    d.plans = [Outcome(steps=["open письмо от Димы"])]
    await d.hear("Нет, от Димы")                             # do not ask the fast model: for it this is a fragment
    assert "Прошлая фраза: «Открой письмо от мамы»" in d.tasks[-1][1] and d.tasks[-1][0] == "Нет, от Димы"


# ── lessons ──────────────────────────────────────────────────────────────────
@live
async def test_lesson_then_use(d):
    await d.hear("Запомни, когда я скажу рабочий режим, открой телеграм и ютуб", "да")
    assert "Запомнила." in d.said and d.last.how == "урок"
    await d.hear("Рабочий режим")
    assert d.actor.ran == ["Открываю Telegram", "Открываю YouTube"]
    await d.hear("Запомни это как «моё утро»", "да")         # a lesson does not count: “this” is the last thing that was done
    assert d.learned.get("моё утро").do == ["Рабочий режим"]
    await d.hear("Забудь команду моё утро", "да")
    assert not d.learned.get("моё утро") and d.learned.get("рабочий режим")


@live
async def test_correction_is_done_and_remembered(d):
    d.verdicts, d.plans = [Verdict("screen", 0.8)], [Outcome(steps=["click 1"])]
    await d.hear("Твой ватсап")
    await d.hear("Я имел в виду открой ватсап", "да")
    assert d.actor.ran == ["Открываю WhatsApp"] and d.asked == ["Запомнить: «твой ватсап» — это «открой ватсап»?"]
    await d.hear("Твой ватсап")
    assert d.actor.ran == ["Открываю WhatsApp"] and d.last.how == "выучено"


@live
async def test_lesson_instead_of_an_answer(d):
    """The pilot's question is answered with a correction: the question is dropped and the correction is carried out."""
    async def ask(phrase, before=""):
        await d._wait_answer("Что сделать с экраном?")
        return Outcome()
    d.verdicts, d._asked_was = [Verdict("screen", 0.8)], d.panel.ask
    d.panel.ask = lambda *a, **kw: None                      # we will answer ourselves
    daemon.Task.run = lambda self, phrase, before="": ask(phrase, before)
    d.phrase("Чёрный экран")
    while d.answer is None:
        await asyncio.sleep(0.002)
    assert not d._lesson_instead("Выключи") and not d._lesson_instead("Открой терминал")      # this may be an answer too
    assert d._lesson_instead("Я имел в виду, открой терминал") and d.answer is None and d.job is None
    await asyncio.sleep(0.01)
    d.panel.ask = d._asked_was
    await d.hear("Я имел в виду, открой терминал", "да")
    assert d.actor.ran == ["Открываю Терминал"] and d.learned.items[0].say == ["чёрный экран"]


@live
async def test_chat_is_not_a_website(d):
    """2026-12-25: “open the Alikhan chat” was said in Telegram, and the first website found under that name opened."""
    d.verdicts, d.plans = [Verdict("site", 0.71)], [Outcome(steps=["click 14"])]
    await d.hear("Открой Алихан чат")
    assert [t[0] for t in d.tasks] == ["Открой Алихан чат"] and not d.actor.ran
    d.verdicts = [Verdict("site", 0.71)]
    await d.hear("Открой Алихан")
    assert len(d.tasks) == 1 and len(d.actor.ran) == 1


@live
async def test_called_while_closing(d):
    """The key was pressed in the half second while the assistant is closing: the press is not lost."""
    d.command("quit")
    assert d.quit.is_set() and not d.again
    d.command("press")
    assert d.again and not d.pressed_at


@live
async def test_correction_stops_the_running_job(d):
    """2026-12-25: “I meant, open the terminal” waited until the pilot finished what it had misunderstood and asked a question too."""
    async def run(task, phrase, before=""):
        await asyncio.sleep(60)
    daemon.Task.run = run
    d.verdicts = [Verdict("screen", 0.8)]
    d.phrase("Чёрный экран")
    await asyncio.sleep(0.02)
    assert d.job is not None
    await d.hear("Я имел в виду, открой терминал", "да")
    assert d.actor.ran == ["Открываю Терминал"] and d.learned.items[0].say == ["чёрный экран"]


def asking(d, got):
    """The pilot pressed something, found several similar things and wants to ask which one is needed."""
    async def run(task, phrase, before=""):
        d.tasks.append((phrase, before))
        if len(d.tasks) == 1:
            task.ui.status("Ищу")
            while not d.queue:
                await asyncio.sleep(0.002)
            got.append(await task.ui.ask("Который из трёх?", ahead=True))
        return Outcome()
    daemon.Task.run = run
    d.verdicts, d.asked = [Verdict("screen", 0.8)], []
    d.phrase("Найди чат с Алиханом")


async def until(fn):
    for _ in range(1000):
        if fn():
            return
        await asyncio.sleep(0.002)
    raise AssertionError("не дождались")


@live
async def test_answer_said_before_the_question(d):
    """2026-12-25: “this one, the first” was said while the pilot was still looking, and it asked again anyway."""
    got = []
    asking(d, got)
    await until(lambda: d.job_acted)
    d.phrase("Вот этот, первый, что вышел")
    await until(lambda: d.job is None)
    assert got == ["Вот этот, первый, что вышел"] and not d.asked and not d.queue and len(d.tasks) == 1


@live
async def test_yes_and_no_buttons_only_for_such_questions(d):
    """2026-12-25: under “Whose chat should I open?” the card offered “Yes” and “No”."""
    hints = []

    async def wait(q, detail="", options=None, timeout=60, hint=""):
        hints.append(hint)
        return "первый"
    d._wait_answer = wait
    for q in ("Нашлось три Алихана: С., Б. и Т. Чей чат открыть?", "Какой из них?", "Открыть Алихана С. или Б.?", "На какое время поставить?"):
        assert await d.ask(q) == "первый" and hints.pop() == "Ответь словами", q
    for q in ("Удалить файл?", "Файл уже есть. Заменить его?", "Удалить всё, что выделено?", "Заменить или нет?", "Кое-что осталось. Закрыть?"):
        assert await d.ask(q) == "первый" and hints.pop() == "", q
    await d.ask("Какой?", ["первый", "второй"])
    await d.ask("Какой?", hint="Скажи название")
    assert hints == ["", "Скажи название"]


@live
async def test_other_request_is_not_an_answer(d):
    got = []
    asking(d, got)
    d.answers = ["второй"]
    await until(lambda: d.job_acted)
    d.phrase("Открой ютуб")
    await until(lambda: d.job is None and d.actor.ran)
    assert got == ["второй"] and d.asked == ["Который из трёх?"] and d.actor.ran == ["Открываю YouTube"]


@live
async def test_typed_answer(d):
    """vibedive text “yes” is the same as saying “yes” aloud: an answer to the question, not a new phrase."""
    d.panel.ask = lambda q="", *a, **kw: q and d.asked.append(q)      # we will answer ourselves
    d.command("text Когда я скажу рабочий режим, открой ютуб")
    for text, done in ("text да", lambda: d.answer is not None), ("", lambda: d.learned.get("рабочий режим")):
        for _ in range(500):
            if done():
                break
            await asyncio.sleep(0.002)
        text and d.command(text)
    assert len(d.asked) == 1 and d.learned.get("рабочий режим").do == ["открой ютуб"]


# ── with Claude ──────────────────────────────────────────────────────────────
@live
async def test_evolution_mode(d):
    await d.hear("Режим эволюции")
    assert d.claude_mode and d.dialog is d.evo and d._mode() == "Эволюция" and "Чему научить" in d.said[0]
    await d.hear("Научись говорить погоду")
    assert d.evo.sent == ["Научись говорить погоду"] and not d.talk.sent
    await d.hear("Запомни, когда я скажу утро, открой почту")      # here Claude handles this: it can do it better
    assert len(d.evo.sent) == 2
    d.learned.save(Skill("погода", ["какая погода"], ["открой ютуб"]))
    await d.hear("Какая погода")                             # what was learned works in the middle of a conversation too
    assert d.actor.ran == ["Открываю YouTube"] and len(d.evo.sent) == 2
    d.learned.save(Skill("место", ["сколько места"], ["run echo Свободно 52 гигабайта"]))
    d.card("Готово. Попробуй.")
    await d.hear("Сколько места")                            # the answer is on the card instead of Claude's earlier words
    assert d.said == ["Свободно 52 гигабайта"] and d.card_text == "Свободно 52 гигабайта"
    await d.hear("Быстрый режим")
    assert not d.claude_mode and d.dialog is d.talk and not d.evo.client


@live
async def test_asking_to_learn_opens_evolution(d):
    await d.hear("Научись говорить курс доллара")
    assert d.dialog is d.evo and d.evo.sent == ["Научись говорить курс доллара"] and d.last.how == "Клод"
    d.evo.busy = True
    await d.hear("Быстрый режим")
    assert not d.claude_mode and d.dialog is d.evo           # it will finish what it started
    await d.hear("Клод, почини сайт")
    assert not d.talk.sent and "ещё занят" in d.said[0]
    d.evo.busy = False
    d.claude_state(False, 3)
    assert d.dialog is d.talk
    await d.hear("Клод, почини сайт")
    assert d.talk.sent == ["почини сайт"] and d._mode() == "Клод"


@live
async def test_claude_tries_a_phrase_silently(d):
    d.learned.save(Skill("привет", ["скажи привет"], ["run echo Привет", "открой ютуб"]))
    got = await d.rehearse("скажи привет")
    assert "Вслух прозвучало бы: Привет" in got and not d.said and d.actor.ran == ["Открываю YouTube"]
    assert "пробовать её нельзя" in await d.rehearse("быстрый режим")
    d.learned.save(Skill("беда", ["сделай беду"], ["run echo Нет ключа >&2; exit 1"]))
    got = await d.rehearse("сделай беду")
    assert "не получилось" in got and "Нет ключа" in got
    await d.hear("Скажи привет")
    assert d.said == ["Привет"]                              # and an ordinary phrase is spoken again


@live
async def test_stopped_command_is_not_a_success(d):
    d.learned.save(Skill("долго", ["долгая работа"], ["run sleep 30"]))
    d.phrase("Долгая работа")
    await asyncio.sleep(0.05)
    assert d.stop_all()
    await asyncio.sleep(0.02)
    assert not d.last.ok and d.last.note == "остановлено"


@live
async def test_stop_and_do_something_else(d):
    """2026-12-23: “Stop, open YouTube” stopped itself, and the second part was not carried out."""
    await d.hear("Стоп, открой ютуб")
    assert d.actor.ran == ["Открываю YouTube"] and d.last.ok
    d.claude_on(quiet=True)
    d.talk.busy = True
    await d.hear("Стоп. Новая вкладка")
    assert d.actor.ran == ["Новая вкладка"] and not d.talk.sent and not d.talk.busy
    await d.hear("Стоп, лучше сделай два файла")
    assert d.talk.sent == ["лучше сделай два файла"] and not d.actor.ran


@live
async def test_stop_over_the_voice(d):
    """The voice goes quiet already at “sto…”, but a whole “stop” is still a stop and not the start of the next phrase."""
    dropped = []
    d.ears = types.SimpleNamespace(u=None, held=False, drop=lambda: dropped.append(1))
    d.voice.speaking, d.voice.stop = True, lambda: setattr(d.voice, "speaking", False) or True
    d.actor.prefetch = lambda: asyncio.sleep(0)
    u = utterance()
    d.on_start(u)
    d.on_partial(u, "Сто")
    assert not d.voice.speaking and not dropped
    d.on_partial(u, "Стоп")
    assert dropped
    d.on_start(u := utterance())                             # in silence “stop” interrupts nothing: wait for the end of the phrase
    d.on_partial(u, "Стоп")
    assert len(dropped) == 1


# ── pauses ───────────────────────────────────────────────────────────────────
@live
async def test_how_long_to_wait_for_more(d):
    L = d.cfg["listen"]
    d.decider.on = False
    wait = lambda t: d.on_settled(utterance(), t)      # noqa: E731
    assert wait("Открой телеграм") == wait("Громче") == L["pause_command"]
    assert wait("Не то") == wait("Что ты выучила") == L["pause_phrase"]
    assert wait("Запомни, когда я скажу рабочий режим") == wait("Открой телеграм и") == 1300
    assert wait("Запомни, когда я скажу рабочий режим, открой телеграм") == L["pause_claude"]
    d._drop_spec()


@pytest.mark.parametrize("text", ["Что ты выучила?", "Ту ты выучила", "Тто ты выучила", "што ты уже выучил", "чему ты научилась", "о ты выучила"])
def test_what_is_learned(text):
    c, = Grammar(NAMES).parse(text).cmds
    assert c.op == "learn" and c.a["do"] == "list"


def test_story_line_keeps_remarks():
    assert "Telegram не открыт" in Story("закрой телеграм", "сразу", ["Закрываю Telegram (Telegram не открыт)"]).line()


@live
async def test_numbers_go_away(d):
    """2026-12-24: the numbers stayed on top of another program and another workspace."""
    async def show():
        d.actor.numbered = [WRITE] * 9
        d.panel.log.clear()
    gone = lambda: not d.actor.numbered and ("marks", []) in d.panel.log  # noqa: E731
    await show()
    await d.hear("громче")
    assert d.actor.numbered                                # sound does not change the screen
    await d.hear("нажми номер пять")
    assert gone()
    await show()
    await d.hear("второй стол")
    assert gone()
    await show()
    d.status("Нажимаю")                                    # the pilot pressed it
    assert gone()
    seen, run = [], d.actor.run

    async def spy(c):
        seen.append(len(d.actor.numbered))
        return await run(c)
    d.actor.run = spy
    await show()
    await d.hear("нажми номер пять и нажми номер семь")    # the second number of the same phrase is still needed
    assert seen == [9, 9] and gone()
