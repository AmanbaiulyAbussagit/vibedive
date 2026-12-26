"""“Continue this session”: a phrase → the right conversation with Claude Code → its name on the pill."""
import asyncio

from fakes import DEV, OLD, tag
from fakes import terminals as live

from vibedive import sessions
from vibedive.decide import Verdict


@live
async def test_the_one_on_screen(d, s):
    a, b = s.open("Стикеры", f"{DEV}/art-studio", x=0, focus=3), s.open("Плашка", x=700, focus=1)
    s.open("Обои", f"{sessions.ROOT}/desktop", space=2, focus=0)
    await d.hear("Продолжи эту сессию")
    assert tag(d) == "vibedive · Плашка" and d.said == ["Продолжаем."] and d.last.how == "Клод" and not s.focused
    await d.hear("Поправь кнопку")
    assert b.got == ["Поправь кнопку"] and not a.got
    await d.hear("Переключись на левую сессию")
    assert tag(d) == "art-studio · Стикеры"
    await d.hear("Скажи этой сессии проверить тесты")          # “this” is the one where the human was last
    assert b.got[-1] == "проверить тесты" and tag(d) == "vibedive · Плашка"


@live
async def test_words_after_the_name_go_to_the_session(d, s):
    t = s.open("Плашка")
    await d.hear("Клод, продолжи эту сессию и почини кнопку отправки.")
    assert t.got == ["почини кнопку отправки."] and tag(d) == "vibedive · Плашка" and not d.said


@live
async def test_by_name_on_another_desktop(d, s):
    s.open("Плашка")
    t = s.open("ИИ-агент для рисования стикеров", f"{DEV}/art-studio", space=2)
    await d.hear("Вернись к сессии про стикеры")
    assert tag(d) == "art-studio · ИИ-агент для рисования стикеров" and s.focused == [t.window["address"]] and "Продолжаем: ИИ-агент" in d.said[0]


@live
async def test_single_session_elsewhere_and_none(d, s):
    s.open("Плашка", space=2)
    await d.hear("Продолжи сессию")
    assert tag(d) == "vibedive · Плашка" and s.focused
    s.terms[0].gone = True
    await d.hear("Выйди из сессии")
    s.save("Погода", sessions.ROOT, OLD)
    await d.hear("Продолжи эту сессию", "погода")
    assert d.asked == ["На экране нет сессии Клода. Какую продолжить?"] and d.options == ["vibedive · Плашка", "Погода"]  # a closed one can be continued too
    assert d.dialog is d.talk and d.talk.session == OLD and tag(d) == "Погода" and d.talk.intro == "правила"


@live
async def test_open_session_is_never_started_twice(d, s):
    t = s.open("Плашка")
    s.save("Старая плашка", f"{DEV}/vibedive", OLD, voice=True)
    await d.hear("Продолжи последнюю сессию")
    assert d.talk.session == OLD != t.id and tag(d) == "vibedive · Старая плашка" and d.talk.cwd == f"{DEV}/vibedive" and not d.talk.intro
    t.window["title"] = "vim"
    s.others.append({**t.window, "address": "0x9", "stableId": "99"})      # the window was not found
    await d.hear("Продолжи сессию плашка")
    assert d.talk.session == OLD                                # “Плашка” is open: do not touch it with a connection of our own


@live
async def test_list_and_choice(d, s):
    s.open("Плашка", focus=0), s.open("Стикеры", f"{DEV}/art-studio", focus=1)
    await d.hear("Какие сессии открыты?", "стикеры")
    assert sorted(d.options) == ["art-studio · Стикеры", "vibedive · Плашка"] and tag(d) == "art-studio · Стикеры"
    await d.hear("Какие сессии открыты?", "нет")
    assert tag(d) == "art-studio · Стикеры" and len(d.said) == 1      # only the question itself


@live
async def test_leaving_instead_of_an_answer(d, s):
    await d.hear("Клод")
    f = d.answer = asyncio.get_running_loop().create_future()
    assert d._lesson_instead("Быстрый режим") and f.result() is None
    d.answer = asyncio.get_running_loop().create_future()
    assert not d._lesson_instead("Второй") and d.answer


@live
async def test_unknown_name(d, s):
    s.open("Плашка")
    await d.hear("Продолжи сессию про огурцы", None)
    assert d.asked == ["Такой сессии не нашла. Какую продолжить?"] and not d.claude_mode
    d.verdicts = [Verdict("noise", 0.9)]
    await d.hear("Открой сессию в платонусе")                  # this is not about Claude: the fast model decides
    assert d.last.how == "шум" and not d.claude_mode
    await d.hear("Клод")
    await d.hear("Открой сессию в платонусе")                  # in a conversation this is a request to Claude
    assert d.talk.sent == ["Открой сессию в платонусе"]


@live
async def test_project_without_sessions(d, s):
    await d.hear("Продолжи проект VibeDive")
    assert d.dialog is d.live and s.launched == [[f"{DEV}/vibedive"]] and tag(d) == "vibedive" and d.said == ["Открыла проект vibedive. Что делаем?"]


@live
async def test_project_by_its_name_alone(d, s):
    """“Клод Дев”, however recognition wrote it, is a new session in the folder dev, even if there are others already."""
    s.open("Плашка", DEV), s.save("Старое", DEV, OLD)
    for i, words in enumerate(("Открой Клод Дев", "СлодDeв", "Открой Clod Dev.", "Клон, запусти новую сессию в проекте СиДф.", "И уже здесь открой новую сессию DEF"), 1):
        await d.hear(words)
        assert s.launched == [[DEV]] * i and d.dialog is d.live and d.live.s.pid == s.terms[-1].pid and tag(d) == "dev", words
        assert d.said == ["Открыла проект dev. Что делаем?"]
        await d.hear("Быстрый режим")
    await d.hear("Клод")
    await d.hear("Клод Десктоп")                               # in the middle of a conversation too
    assert s.launched[-1] == [f"{sessions.ROOT}/desktop"] and tag(d) == "desktop"
    await d.hear("Сделай док ниже")
    assert s.terms[-1].got == ["Сделай док ниже"] and not d.talk.sent


@live
async def test_project_and_what_to_do_there(d, s):
    await d.hear("Открой проект вайб дайв и почини кнопку отправки")
    assert s.launched == [[f"{DEV}/vibedive"]] and s.terms[-1].got == ["почини кнопку отправки"] and not d.said


@live
async def test_open_a_named_session(d, s):
    s.save("Двойной клик по имени файла", sessions.ROOT, OLD)
    s.save("Обои и окна", f"{sessions.ROOT}/desktop", OLD[:-1] + "2", at=1_600_000_000)
    s.save("Обои для сайта", f"{DEV}/vibedive", OLD[:-1] + "3")
    await d.hear("Открой сессию двойной клик по имени")
    assert s.launched == [[sessions.ROOT, "--resume", OLD]] and d.dialog is d.live and d.live.session == OLD
    assert d.said == ["Открыла сессию «Двойной клик по имени файла»."]
    await d.hear("Быстрый режим")
    s.terms[-1].gone = True
    await d.hear("Открой двойной клик по имени файла")          # without the word “session”: there is no such button on the screen
    assert s.launched[-1] == [sessions.ROOT, "--resume", OLD]
    await d.hear("Открой проект рабочий стол, сессию про обои")
    assert s.launched[-1][-1] == OLD[:-1] + "2"
    n = len(s.launched)
    await d.hear("Открой сессию про обои в проекте рабочий стол")      # already open: do not start it a second time
    assert len(s.launched) == n


@live
async def test_unheard_project_is_asked(d, s):
    s.save("Плашка", f"{DEV}/vibedive", OLD)
    await d.hear("Запусти новую сессию в проекте абракадабра", "вайб дайв")
    assert "Какой открыть" in d.asked[0] and d.options == ["vibedive"] and s.launched == [[f"{DEV}/vibedive"]]


@live
async def test_window_without_a_session(d, s):
    """Claude Code asks whether to trust the folder: the window is open, but there is nobody to talk to yet."""
    s.trusted = False
    await d.hear("Открой проект VibeDive")
    assert "голос к окну не подключился" in d.said[0] and not d.claude_mode


@live
async def test_window_does_not_break_a_busy_talk(d, s):
    await d.hear("Клод")
    d.talk.busy = True
    await d.hear("Открой проект VibeDive")
    assert s.launched and d.dialog is d.talk and "прежнем разговоре" in d.said[0]


@live
async def test_general_talk_is_just_claude(d, s):
    await d.hear("Клод")
    assert tag(d) == "Клод"
    await d._begin(f"{DEV}/vibedive", True, "Готово.")
    assert tag(d) == "vibedive"
    d.talk.session = OLD
    s.save("Новая плашка", f"{DEV}/vibedive", OLD)
    await d.hear("Сделай плашку круглее")
    d.claude_state(False, 1)
    for _ in range(100):
        await asyncio.sleep(0.01)
        if tag(d) != "vibedive":
            break
    assert tag(d) == "vibedive · Новая плашка"
    await d.hear("Выйди из этой сессии")
    assert tag(d) == "" and d.talk.label == ""
    await d.hear("Клод")
    assert tag(d) == "Клод" and d.talk.cwd == d.common


@live
async def test_leaving_and_closing(d, s):
    t = s.open("Плашка")
    await d.hear("Продолжи эту сессию")
    await d.hear("Быстрый режим")
    assert tag(d) == "" and d.dialog is d.talk and d.live.client is None
    await d.hear("Продолжи эту сессию")
    t.gone = True
    for _ in range(300):
        await asyncio.sleep(0.01)
        if not d.claude_mode:
            break
    assert tag(d) == "" and d.dialog is d.talk and d.panel.state_now["line"] == "Сессия закрыта"


@live
async def test_busy_claude_is_not_dropped(d, s):
    s.open("Плашка")
    await d.hear("Клод")
    d.talk.busy = True
    await d.hear("Продолжи эту сессию")
    assert d.dialog is d.talk and "ещё занят" in d.said[0]


@live
async def test_stop_and_sleep(d, s):
    t = s.open("Плашка", status="busy")
    await d.hear("Продолжи эту сессию")
    assert d.said == ["Продолжаем. Она ещё работает."]
    await d.hear("Стоп")                                        # it is not working on our request, but “stop” was said to it
    assert t.keys == ["Escape"] and t.status == "idle"
    await d.hear("Начни дело")
    d.sleep()
    await asyncio.sleep(0.05)
    assert d.live.client is None and not d.claude_mode
    d.awake = True
    await d.hear("Клод, продолжай")                             # came back to the same one
    assert t.got == ["Начни дело", "продолжай"] and tag(d) == "vibedive · Плашка"


@live
async def test_the_rest_of_a_long_answer(d, s):
    t = s.open("Плашка")
    await d.hear("Продолжи эту сессию")
    await d.hear("Расскажи")
    t.finish("Это длинное предложение ответа. " * 20)
    for _ in range(100):
        await asyncio.sleep(0.01)
        if d.live.rest:
            break
    await d.hear("Читай дальше")
    assert "длинное предложение" in d.said[0] and t.got == ["Расскажи"]


@live
async def test_model_is_not_switched_in_a_terminal(d, s):
    """/model in a terminal changes the model for all new sessions too."""
    t = s.open("Плашка")
    await d.hear("Продолжи эту сессию")
    await d.hear("Переключись на хайку")
    assert "меняется в её окне" in d.said[0] and not t.got


@live
async def test_loose_wording(d, s):
    s.open("Плашка")
    d.verdicts = [Verdict("session", 0.9)]
    await d.hear("Давай дальше общаться с тем окошком, где мы кодили")
    assert tag(d) == "vibedive · Плашка"
