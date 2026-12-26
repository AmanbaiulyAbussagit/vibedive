"""Parsing phrases without a neural network, sound or a screen: .venv/bin/python -m pytest -q tests"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vibedive.ax import El  # noqa: E402
from vibedive.decide import pick_labels  # noqa: E402
from vibedive.grammar import Grammar, choice, hanging, is_stop, yesno  # noqa: E402
from fakes import desktop_names  # noqa: E402
from vibedive.pilot import parse_line  # noqa: E402
from vibedive.ru import norm  # noqa: E402
from vibedive.safety import enter_risk, question, risk_of  # noqa: E402
from vibedive.voice import speakable  # noqa: E402

G = Grammar(desktop_names({}))


def ops(text):
    p = G.parse(text)
    return [c.op for c in p.cmds], p


@pytest.mark.parametrize("text,want", [
    ("Открой браузер.", ["open"]), ("открой ютуб и найди котов", ["open", "search"]), ("Загугли погоду в Астане", ["search"]),
    ("Сделай громче", ["vol"]), ("громкость на тридцать процентов", ["vol"]), ("Поставь на паузу", ["media"]), ("Следующий трек", ["media"]),
    ("Закрой окно", ["win"]), ("Разверни на весь экран", ["win"]), ("Перейди на второй стол", ["ws"]), ("Педи на второй стол", ["ws"]),
    ("Новая вкладка", ["tab"]), ("закрой вкладку и открой телеграм", ["tab", "open"]), ("Листай вниз", ["scroll"]), ("в начало страницы", ["scroll"]),
    ("нажми энтер", ["key"]), ("контрол эс", ["key"]), ("нажми написать", ["click"]), ("Напечатай привет, как дела", ["type"]),
    ("Поставь таймер на пять минут", ["timer"]), ("Клод, почини бота", ["claude"]), ("Стоп", ["ctl"]), ("Stop.", ["ctl"]), ("Сtop", ["ctl"]),
    ("не слушай", ["ctl"]), ("режим клода", ["ctl"]), ("что ты умеешь", ["ctl"])])
def test_commands(text, want):
    got, p = ops(text)
    assert got == want and not p.rest


@pytest.mark.parametrize("text", ["напиши Диме, что я опоздаю", "сколько тут писем от банков", "создай новое письмо", "открой первое видео",
                                  "напиши письмо маме", "сидит за столом", "а ты вчера ходил в кино"])
def test_to_models(text):
    got, p = ops(text)
    assert p.rest and "type" not in got


def test_power_asks():
    for t in ("выключи компьютер", "перезагрузи ноутбук"):
        assert G.parse(t).cmds[0].risk


def test_answers():
    assert yesno("Да.") and yesno("давай") and yesno("Нет, не надо") is False and yesno("расскажи про погоду") is None
    o = ["Чёрный", "Белый", "Серый"]
    assert [choice(s, o) for s in ("второй", "вариант три", "давай чёрный", "последний")] == [1, 2, 0, 2]
    assert hanging("открой файл и") and not hanging("открой файл")


def test_numbers():
    from vibedive.ru import fix_numbers
    assert fix_numbers("Нажми номер 1венадцать") == "Нажми номер двенадцать" and fix_numbers("будет 1емнадцать") == "будет семнадцать"
    assert fix_numbers("в 2025 году 3 кота, 5минут") == "в 2025 году 3 кота, 5минут"
    assert fix_numbers("сколько будет17мнадца умножить на 23") == "сколько будет 17 умножить на 23" and fix_numbers("через 10сять минут") == "через 10 минут"


def test_stop_at_script_border():
    from vibedive.ru import norm
    assert {norm(x) for x in ("Стоop", "Сtop", "Stop", "Стоп.", "Стop")} == {"стоп"} and norm("Стоop стоп") == "стоп стоп"


def test_stop_is_always_understood():
    from vibedive.grammar import is_stop, yesno
    for t in ("Стоп", "Стой!", "Хватит.", "Всё, стоп", "Так, стоп", "Клод, стоп", "Стоп, стоп, стоп", "Остановись", "Замолчи"):
        assert is_stop(t), t
    for t in ("Собь", "Сопь.", "Топ", "Соп", "Цой", "Сой", "Той", "Солб", "Сол", "Тр", "Хр.", "Саб", "Ой", "Топ. Топ", "Ар", "Сова", "Сава", "Соко.", "Сои"):
        assert is_stop(t, busy=True) and not is_stop(t), t
    for t in ("Угу", "Ага", "Да", "Нет", "Ну", "Что?", "Где", "Сто", "Три", "Второй", "Громче", "Дальше", "Короче", "Мама", "Стоп-кадр поставь на третью минуту", "Топ десять фильмов", "Сто рублей", "Сорок", "Сама", "Сайт", "Снова", "Скажи"):
        assert not is_stop(t, busy=True), t
    assert is_stop("Тестоп") and is_stop("Тё-стоп") and not is_stop("Севастополь") and is_stop("Замочи", busy=True) and is_stop("Заморчи.", busy=True) and not is_stop("Автостоп", busy=True)
    assert yesno("Собь") is False and yesno("Цой") is False and yesno("Стол") is False and yesno("Второй") is None


def test_mixed_letters():
    assert norm("Сtop") == "стоп" and norm("web-сайт") == "web-сайт" and norm("Сhrome") == "chrome" and norm("Claude") == "клод"


@pytest.mark.parametrize("label,kind", [("Оплатить", "pay"), ("Place order", "pay"), ("Удалить черновик", "delete"), ("Discard", "delete"),
                                        ("Отправить", "send"), ("Submit", "send"), ("Sign out", "account"), ("Написать", ""), ("Настройки", ""), ("Поиск", "")])
def test_risk(label, kind):
    assert risk_of(label) == kind


def test_enter_risk():
    assert "rm" in enter_risk("kitty", "", "rm -rf x", True) and enter_risk("brave", "Поиск", "котики", False) == ""
    assert enter_risk("telegram", "Написать сообщение", "привет", False)


def test_pilot_lines():
    assert parse_line("click 12") == {"op": "click", "btn": "left", "n": 12, "label": ""}
    assert parse_line("click 640 300 Отправить")["x"] == 640
    assert parse_line("press ctrl+l")["keys"] == ["ctrl", "l"] and parse_line("type «привет»")["text"] == "привет"
    assert parse_line("Сейчас нажму") is None


@pytest.mark.parametrize("line,text", [
    ("confirm Send to Dima: “I'll be late.”", "Send to Dima: “I'll be late.”"), ("confirm “Send to Dima”", "Send to Dima"), ('open "Telegram"', "Telegram"), ("ask «Какой?»", "Какой?"),
    ("confirm “Да” или “нет”", "“Да” или “нет”"), ('confirm "a" and "b"', '"a" and "b"')])
def test_quotes_around_and_inside(line, text):
    """2026-12-25: the question “Send to Alikhan: “…”?” lost its closing quotation mark."""
    assert parse_line(line)["text"] == text


def test_question_mark_after_quoted_words():
    assert question("", "", "отправить Диме: «буду в пять.»") == "Отправить Диме: «буду в пять»?"


def test_fast_model_sees_only_buttons():
    """Letters, tabs, email and long numbers must not go to Google."""
    els = [El(1, 43, "Написать", 0, 0, 9, 9, web=True), El(2, 88, "Мама — Рецепт борща", 0, 0, 9, 9, web=True), El(3, 37, "Мой банк", 0, 0, 9, 9),
           El(4, 43, "ivan@example.com", 0, 0, 9, 9, web=True), El(5, 43, "Карта 4400123412341234", 0, 0, 9, 9, web=True),
           El(6, 43, "Закладка", 0, 0, 9, 9), El(7, 40, "Пароль", 0, 0, 9, 9, web=True), El(8, 91, "Дима: завтра в пять", 0, 0, 9, 9, web=True)]
    assert pick_labels(els, "buttons", True) == {"e1": "Написать"}
    assert pick_labels(els, "off", True) == {} and "e2" in pick_labels(els, "all", True) and "e7" not in pick_labels(els, "all", True)


def test_speakable():
    s = speakable("Готово: **файл** `src/index.js`, см. https://github.com/a/b и API 50%")
    assert not any(ch in s for ch in "*`/%") and "процентов" in s


@pytest.mark.parametrize("text, q", [
    ("Включи что-нибудь спокойное для работы", "спокойное для работы музыка"), ("Включи спокойную музыку", "спокойную музыку"),
    ("Включи Моргенштерна на ютубе", "Моргенштерна"), ("Поставь какую-нибудь музыку для сна", "музыку для сна"), ("Включи что-нибудь", "музыка"),
])
def test_music_goes_straight_to_youtube(text, q):
    c, = G.parse(text).cmds
    assert (c.op, c.a["q"], c.soft) == ("play", q, True)


def test_music_words_that_mean_something_else():
    assert [G.parse(t).cmds[0].op for t in ("Включи следующую песню", "Включи музыку", "Включи звук", "Включи мою музыку")] == ["media", "media", "vol", "click"]
    from vibedive.grammar import play_query
    assert play_query("Хочу послушать что-нибудь весёлое.") == "весёлое музыка" and play_query("Включи джаз") == "джаз"


def test_which_button_the_fast_model_may_press():
    from vibedive.decide import Verdict
    assert Verdict("screen", 0.8, pick=7, pick_conf=0.93).button == 7 and Verdict("screen", 0.8, pick=7, pick_conf=0.8).button == 0
    assert Verdict("noise", 0.5, pick=7, pick_conf=0.99).button == 7
    assert not any(v.button for v in (Verdict("noise", 0.5, pick=7, pick_conf=0.93), Verdict("noise", 0.9, pick=7, pick_conf=1.0),
                                      Verdict("question", 0.9, pick=7, pick_conf=1.0), Verdict("project", 0.9, pick=7, pick_conf=1.0)))


class FakeCb:
    """Hearing without a model: the recognizer always answers “открой браузер” (open the browser), the sound comes in blocks."""
    def __init__(self): self.log = []
    def on_start(self, u): self.log.append("начало")
    def on_resume(self, u): pass
    def on_partial(self, u, t): pass
    def on_level(self, v): pass
    def on_loud(self, floor): self.log.append("громко")
    def on_error(self, e): raise e
    def on_settled(self, u, t): self.log.append("прочитано"); return 200
    def on_final(self, u, t): self.log.append(f"конец:{t}")


def hear(blocks, text="открой браузер", hold=False, noise=0.1):
    """blocks is [(how long, speech?, loudness)], at the pace of real sound."""
    import asyncio

    import numpy as np

    from vibedive.ears import BLOCK, Ears

    async def run():
        cb = FakeCb()
        e = Ears(lambda pcm: text, cb)
        e.noise = noise
        if hold:
            e.hold()
        for n, speech, rms in blocks:
            for _ in range(n):
                e.feed(np.full(BLOCK, rms, np.float32), speech, rms)
                await asyncio.sleep(0.032 if rms < 0.025 else 0.004)
        if hold:
            e.release()
            for _ in range(30):
                e.feed(np.full(BLOCK, noise, np.float32), False, noise)
                await asyncio.sleep(0.032)
        return cb.log
    return asyncio.run(run())


def test_phrase_ends_even_when_room_is_louder_than_the_threshold():
    """2026-12-22: microphone at 100 %, noise 0.1. The tail looked like speech forever, the phrase was read again and again and never ended."""
    log = hear([(30, True, 0.27), (90, False, 0.19)])
    assert "конец:открой браузер" in log and log.count("прочитано") <= 3 and "громко" in log


def test_held_key_is_read_even_if_no_voice_was_noticed():
    assert "конец:открой браузер" in hear([(40, False, 0.004)], hold=True, noise=0.003)
    assert hear([(40, False, 0.004)], text="", hold=True, noise=0.003)[-1] == "конец:"


@pytest.mark.parametrize("text,new", [
    ("Стоп, лучше открой почту", "лучше открой почту"), ("Стоп стоп открой почту", "открой почту"), ("Клод, стоп, открой почту", "открой почту"),
    ("Хватит. А что такое магма?", "А что такое магма?"), ("Отмена, открой ютуб", "открой ютуб"),
    ("Стоп", ""), ("Стоп, стоп, стоп", ""), ("Хватит, спасибо", ""), ("Остановись на пятой странице", ""), ("открой почту и стоп", ""), ("", "")])
def test_new_request_after_stop(text, new):
    from vibedive.grammar import after_stop
    assert after_stop(text) == new


def test_desk_misheard_at_the_end():
    """2026-12-23: “перейди на второй стол” (go to workspace two) was heard with “стой” (stop) and went to the slow model."""
    for t in ("Перейди на второй стой", "открой калькулятор и перейди на второй стоп", "вернись на первый стоп", "перенеси окно на третий стой"):
        p = G.parse(t)
        assert not p.rest and p.cmds[-1].op in ("ws", "win"), t
    assert G.parse("Стой").cmds[0].a == {"do": "stop"} and is_stop("Стой")
    assert not any(c.op == "ws" for t in ("второй, стой", "первый стоп") for c in G.parse(t).cmds)


def test_own_voice_is_told_from_the_same_words_said_later():
    """2026-12-23: “For “work mode” I will… Remember it?”, “Yes”, “Remembered”, “Work mode”: the last one was taken for an echo."""
    from vibedive.voice import Voice
    v = Voice.__new__(Voice)
    v.recent = [[10.0, 13.0, "На рабочий режим буду делать: открываю телеграм."], [13.0, 13.8, "Запомнить?"], [15.0, 15.7, "Запомнила."]]
    assert v.heard_self("рабочий режим", 11.0) and v.heard_self("запомнить", 13.3)      # it began while this was being spoken
    assert not v.heard_self("Рабочий режим", 16.1) and not v.heard_self("Запомнила", 16.0) and not v.heard_self("Да", 13.5)


def test_quiet_room_does_not_ask_to_lower_the_mic():
    assert "громко" not in hear([(30, True, 0.03), (20, False, 0.005)], noise=0.005)


def test_key_clicks_after_the_phrase_do_not_keep_it_open():
    """The detector says “speech” for another half a second after speech, and every keyboard click started the count of silence again."""
    click = [(3, True, 0.005), (1, True, 0.022)]
    log = hear([(10, False, 0.005), (25, True, 0.03), *click * 5], noise=0.005)
    assert "конец:открой браузер" in log


def test_second_word_after_a_pause_is_still_speech():
    log = hear([(10, False, 0.005), (20, True, 0.03), (5, False, 0.005), (12, True, 0.03)], noise=0.005)
    assert log.count("начало") == 1 and not any(x.startswith("конец") for x in log)


def test_latin_letters_inside_russian_words():
    from vibedive.ru import one_script
    assert one_script("Закрой бpаузер и Telegram, открой YouTube") == "Закрой браузер и Telegram, открой YouTube"


@pytest.mark.parametrize("heard", ["Вайб дайв", "Вайб-дайв", "Вайпдайв", "Вайт дайв", "Vibe Dive", "WibeDive", "Wibe Dive", "White Dive", "Vb Dive", "вайп Dйv", "VibeDif"])
def test_own_name_as_heard(heard):
    from vibedive.ru.speech import clean
    assert clean(f"{heard}, открой почту.") == "VibeDive, открой почту." and clean(f"Открой проект {heard} и почини кнопку") == "Открой проект VibeDive и почини кнопку"
    assert G.parse(clean(f"Выключи {heard}.")).cmds[0].a == {"do": "quit"} and [c.op for t in (f"Эй, {heard}, сделай громче", f"Громче, {heard}") for c in G.parse(clean(t)).cmds] == ["vol"] * 2


@pytest.mark.parametrize("text", ["Введи в поле привет", "Выйди в меню", "Включи вайфай", "Открой вайбер", "Открой гугл драйв", "Открой Web Dev", "Увидев это, нажми отправить"])
def test_own_name_is_not_everywhere(text):
    from vibedive.ru.speech import clean
    assert clean(text) == text


@pytest.mark.parametrize("text", ["А можешь, можешь отключить Клода", "Клод, отключись", "закончить разговор с Клодом", "выключи клода", "быстрый режим"])
def test_leaving_claude(text):
    c = G.parse(text).cmds
    assert len(c) == 1 and c[0].op == "ctl" and c[0].a["do"] == "fast"


def test_unclear_answer_is_not_consent():
    """“Show me first” in reply to “Delete it?” is not consent, even in the middle of a conversation with Claude."""
    import asyncio

    from vibedive.daemon import Daemon

    async def ask(said, **kw):
        d, sent = Daemon.__new__(Daemon), []
        d.claude_mode, d.queue = True, []
        d.voice = type("Voice", (), {"stop": lambda self: None})()

        async def answer(*a, **kw): return said
        async def to_claude(t): sent.append(t)
        d._wait_answer, d.to_claude, d.go = answer, to_claude, asyncio.ensure_future
        got = await d.confirm("Удалить?", "", **kw)
        await asyncio.sleep(0)
        return got, sent
    words = "сначала покажи что там внутри"
    assert asyncio.run(ask(words)) == (False, [words]) and asyncio.run(ask("покажи")) == (False, [])
    assert asyncio.run(ask("да")) == (True, []) and asyncio.run(ask("нет")) == (False, [])
    assert asyncio.run(ask(words, words=True)) == (words, [])


@pytest.mark.parametrize("text,to", [
    ("Зайди на сайт Tmpmail.", "duckduckgo.com/?q=%5CTmpmail"), ("открой сайт колеса точка кз", "duckduckgo.com/?q=%5C%D0%BA%D0%BE%D0%BB%D0%B5%D1%81%D0%B0.kz"),
    ("зайди на сайт озон", "www.ozon.ru"), ("открой сайт темп мейл на новом столе", "duckduckgo.com/?q=%5C%D1%82%D0%B5%D0%BC%D0%BF%20%D0%BC%D0%B5%D0%B9%D0%BB")])
def test_any_site_by_name(text, to):
    c, = G.parse(text).cmds
    assert c.op == "open" and c.a["kind"] == "site" and c.a["id"] == "https://" + to and (c.a.get("ws") == "new") == ("новом" in text)


@pytest.mark.parametrize("text", ["открой сайт, который я вчера смотрел", "открой первый сайт", "зайди на темп мейл"])
def test_site_needs_the_screen(text):
    assert not any(c.op == "open" for c in G.parse(text).cmds)


@pytest.mark.parametrize("text,where,q", [
    ("Открой вайлдберриз и найди кроссовки", "wildberries", "кроссовки"), ("найди на озоне наушники", "ozon", "наушники"), ("найди наушники на валберис", "wildberries", "наушники"),
    ("найди песню на яндекс музыке", "music", "песню"), ("открой браузер и найди котов", "google", "котов"), ("открой гугл и найди рецепт борща", "google", "рецепт борща")])
def test_search_inside_the_named_site(text, where, q):
    c = G.parse(text).cmds[-1]
    assert (c.op, c.a["where"], c.a["q"]) == ("search", where, q)


@pytest.mark.parametrize("text", ["Введи в поиске Алихан", "вбей в поиск Алихан", "набери Алихан в поиске", "введи в строку поиска погода", "впиши в поле имя Алихан", "напечатай в чат привет",
                                  "Найди Алихана тут", "поищи Алихана в чатах", "найди Алихана в этом чате", "найди слово урок на странице", "найди Алихана в телеграме"])
def test_look_on_the_screen_not_in_google(text):
    p = Grammar(desktop_names({"телеграм": "org.telegram.desktop"})).parse(text)
    assert not p.cmds and p.rest


@pytest.mark.parametrize("text,op", [("напечатай в поисках приключений", "type"), ("напечатай встретимся в чате", "type"), ("введи Алихан", "type"), ("найди фильм про чат", "search"),
                                     ("найди гостиницу в Астане", "search"), ("найди как удалить сообщения в чате", "search"), ("загугли погоду тут", "search")])
def test_ordinary_typing_and_search(text, op):
    got, p = ops(text)
    assert got == [op] and not p.rest


def test_search_inside_a_program_is_for_the_model():
    g = Grammar(desktop_names({"телеграм": "org.telegram.desktop", "файлы": "files"}))      # this computer may not have them
    for text in ("открой телеграм и найди Диму", "открой файлы и найди отчёт"):
        p = g.parse(text)
        assert [c.op for c in p.cmds] == ["open"] and p.rest.startswith("найди")


def test_ambiguous_consent():
    for phrase in ('Да, хотя лучше нет', 'Я сказал да вчера', 'Можно ли это сделать', 'Да, но сначала подожди', 'Конечно не надо'):
        assert yesno(phrase) is not True, phrase
