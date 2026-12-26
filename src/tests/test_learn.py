"""Learning without sound, a screen or models: the store of commands, recognizing phrases, lessons by voice."""
import asyncio
import gc
import os
import subprocess
import time

import pytest
from fakes import called

from vibedive.act import Actor
from vibedive.learn import Diary, Learned, Skill, Story, alike, kind, opposite


# ── recognizing ──────────────────────────────────────────────────────────────
def test_exact_and_free(L, G):
    L.save(Skill("рабочий режим", ["рабочий режим", "включи рабочий режим"], ["открой телеграм"]))
    assert called(G, "Рабочий режим.") == ("рабочий режим", {}, True)
    assert called(G, "Ну давай, включи, пожалуйста, рабочий режим") == ("рабочий режим", {}, True)
    assert called(G, "рабочего режима") == ("рабочий режим", {}, False)
    assert called(G, "выключи рабочий режим") is None and called(G, "не включай рабочий режим") is None
    p = G.parse("Включи рабочий режим и открой ютуб")
    assert [c.op for c in p.cmds] == ["skill", "open"] and not p.rest


def test_slots(L, G):
    L.save(Skill("погода", ["погода", "погода в {город}", "какая погода в {город}"], ["run ./weather.py {город}"]))
    L.save(Skill("яркость ночью", ["ночная яркость {число}"], ["яркость {число}"]))
    assert called(G, "Погода в Усть-Каменогорске") == ("погода", {"город": "Усть-Каменогорске"}, True)
    assert called(G, "какая погода в Нижнем Новгороде?") == ("погода", {"город": "Нижнем Новгороде"}, True)
    assert called(G, "Погода") == ("погода", {}, True)
    assert called(G, "Ночная яркость двадцать пять") == ("яркость ночью", {"число": "25"}, True)
    assert called(G, "ночная яркость побольше") is None
    p = G.parse("погода в Астане и открой ютуб")
    assert [c.op for c in p.cmds] == ["skill", "open"] and p.cmds[0].a["slots"] == {"город": "Астане"}
    assert not G.parse("погода в Астане").closed and not G.parse("погода").closed      # the phrase may go on


def test_learned_beats_builtin_only_when_exact(L, G):
    """“закрой вкладки” (close the tabs) was learned as “close all”, but “закрой вкладку” (close the tab) must stay built in."""
    L.save(Skill("все вкладки", ["закрой вкладки"], ["press ctrl+shift+w"]))
    assert called(G, "Закрой вкладки") == ("все вкладки", {}, True)
    assert G.parse("закрой вкладку").cmds[0].op == "tab"
    L.save(Skill("почта и календарь", ["открой почту и открой календарь"], ["открой почту", "второй стол", "открой календарь"]))
    assert called(G, "Открой почту и открой календарь") == ("почта и календарь", {}, True)
    assert [c.op for c in G.parse("открой почту и закрой окно").cmds] == ["open", "win"]


@pytest.mark.parametrize("a,b", [("включи", "выключи"), ("включить", "выключи"), ("открой", "закрой"), ("заблокируй", "разблокируй"), ("подключи", "отключи"),
                                 ("покажи", "закажи"), ("сверни", "разверни")])
def test_opposites(a, b):
    assert opposite(a, b) and alike([a, "свет"], [b, "свет"]) == 0


def test_alike():
    assert alike("открой почту мамы".split(), "открой почту папы".split()) == 0
    assert alike("стол один".split(), "стол два".split()) == 0
    assert alike("ю туб".split(), "ютуб".split()) >= 0.93 and alike("открой прейв".split(), "открой брейв".split()) > 0.8
    assert not opposite("прейв", "брейв") and not opposite("погода", "погоду")


def test_two_similar_commands_go_to_the_model(L, G):
    L.save(Skill("а", ["музыка для работы"], ["открой ютуб"]))
    L.save(Skill("б", ["музыка для работа"], ["открой гугл"]))
    assert called(G, "музыку для работы") is None and called(G, "музыка для работы")[0] == "а"


# ── storing ──────────────────────────────────────────────────────────────────
def test_file_survives_and_keeps_hand_notes(L, G):
    L.save(Skill("погода", ["погода"], ["run ./weather.py"], about="Говорит \"погоду\"\nи всё"))
    L.save(Skill("кино", ["вечер кино"], ["открой нетфликс", "на весь экран"], ask="Точно?", where="brave"))
    with open(L.path, encoding="utf-8") as f:
        text = f.read()
    with open(L.path, "w", encoding="utf-8") as f:
        f.write(text.replace('[[command]]\nname = "погода"', '# моя пометка\n[[command]]\nname = "погода"  # и ещё одна'))
    L.refresh()
    L.save(Skill("кино", ["вечер кино", "кинотеатр"], ["открой нетфликс"]))
    text = open(L.path, encoding="utf-8").read()
    assert "# моя пометка" in text and "# и ещё одна" in text and text.startswith("# Выученные команды")
    again = Learned(L.dir)
    assert [(s.name, s.say, s.do, s.ask) for s in again.items] == [("погода", ["погода"], ["run ./weather.py"], ""), ("кино", ["вечер кино", "кинотеатр"], ["открой нетфликс"], "")]
    assert again.items[0].about == 'Говорит "погоду" и всё' and os.stat(L.path).st_mode & 0o777 == 0o600
    L.forget(L.get("погода"))
    assert [s.name for s in Learned(L.dir).items] == ["кино"]


def test_broken_file_keeps_old_commands(L, G):
    L.save(Skill("кино", ["вечер кино"], ["открой нетфликс"]))
    with open(L.path, "a", encoding="utf-8") as f:
        f.write('[[command]]\nsay = ["ой"\n')
    L.refresh()
    assert L.error and called(G, "вечер кино")
    with open(L.path, "w", encoding="utf-8") as f:
        f.write('[[command]]\nsay = ["вечер кино"]\n')
    L.refresh()
    assert "do" in L.error and called(G, "вечер кино")
    assert "ошибка" in L.problems(Skill("x", ["тихий час"], ["громкость 10"]), G)[0]      # do not add to a broken file
    with open(L.path, "w", encoding="utf-8") as f:
        f.write('[[command]]\nsay = ["тихий час"]\ndo = ["громкость 10"]\n')
    L.refresh()
    assert not L.error and called(G, "тихий час") and not called(G, "вечер кино")


def test_history_in_git(L):
    L.save(Skill("кино", ["вечер кино"], ["открой нетфликс"]))
    open(f"{L.dir}/.env", "w").write("KEY=1")
    L.commit("проверка")
    log = subprocess.run(["git", "-C", L.dir, "log", "--format=%an %s"], capture_output=True, text=True).stdout
    files = subprocess.run(["git", "-C", L.dir, "ls-files"], capture_output=True, text=True).stdout.split()
    assert log.startswith("VibeDive ") and "commands.toml" in files and ".env" not in files


def test_what_cannot_be_taught(L, G):
    bad = lambda say, do=("открой ютуб",): L.problems(Skill("x", [say], list(do)), G)      # noqa: E731
    for t in ("стоп", "да", "нет", "отмена", "Клод", "Клод открой ютуб", "не слушай", "режим эволюции", "режим доработки", "быстрый режим", "что ты выучила", "{что}", "{что} на", "ой", "погода {где} {когда}"):
        assert bad(t), t
    assert not bad("рабочий режим") and not bad("погода в {город}", ["run echo {город}"]) and not bad("громче", ["громкость 100"])
    assert "нет места {город}" in bad("погода", ["run echo {город}"])[0]
    assert "нет файла" in bad("погода", ["run ./нет.py"])[0]
    assert bad("рабочий режим", ["рабочий режим"]) and bad("рабочий режим", ["открой ютуб", "рабочий режим"])
    L.save(Skill("а", ["первая команда"], ["вторая команда"]))
    assert "вызывает эту же" in L.problems(Skill("б", ["вторая команда"], ["первая команда"]), G)[0]
    assert "уже вызывает" in bad("первая команда")[0] and not L.problems(Skill("x", ["первая команда"], ["открой ютуб"]), G, take=True)
    os.makedirs(L.dir, exist_ok=True)
    open(f"{L.dir}/w.sh", "w").write("#!/bin/sh\necho 1\n")
    assert not bad("погода", ["run ./w.sh"]) and os.access(f"{L.dir}/w.sh", os.X_OK)


def test_steps_and_arguments():
    assert [kind(x) for x in ("открой ютуб", "press ctrl+n", "open brave", "run ./x.py {город}", "say привет", "claude почини", "new tab", "click «Написать»", "site темп мейл")] == \
        ["phrase", "act", "act", "run", "act", "phrase", "phrase", "act", "act"]
    s = Skill("п", ["погода в {город} {когда} числа", "погода"], ["run ./w.py {город} '{когда}' \"{город}\"", "найди {город} в гугле"])
    (k, line, args), (k2, line2, _) = s.steps({"город": "$(rm -rf ~); Астана", "когда": "5"})
    assert (k, line, args) == ("run", './w.py "${1}" "${2}" "${1}"', ["$(rm -rf ~); Астана", "5"]) and (k2, line2) == ("phrase", "найди $(rm -rf ~); Астана в гугле")
    assert s.steps({})[0][2] == ["", ""]


# ── programs ─────────────────────────────────────────────────────────────────
@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
def test_scripts(tmp_path):
    a = Actor.__new__(Actor)
    a.pulls = set()
    run = lambda line, *args, **kw: asyncio.run(a.script(line, list(args), str(tmp_path), **kw))      # noqa: E731
    r = run('echo "Привет, $1"; pwd', "Мир; echo взлом")
    assert r.ok and r.say == f"Привет, Мир; echo взлом\n{tmp_path}"
    r = run("echo лишнее; echo 'Нет связи' >&2; exit 3")
    assert not r.ok and r.note == "Нет связи" and not r.lost
    t = time.monotonic()
    assert run("sleep 5 & echo готово").say == "готово" and time.monotonic() - t < 2      # what was left running does not hold it up
    assert "Не закончила" in run("sleep 9", limit=0.3).note
    os.environ["ANTHROPIC_API_KEY"] = "секрет"
    try:
        assert run('echo "[$ANTHROPIC_API_KEY]"; basename "$VIBEDIVE"').say == "[]\nvibedive"
    finally:
        del os.environ["ANTHROPIC_API_KEY"]
    gc.collect()                                         # the abandoned output of “sleep 5 &” is closed here and not in someone else's test


# ── teaching phrases ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("text,say,then", [
    ("Запомни, когда я скажу рабочий режим, открой телеграм и ютуб.", "рабочий режим", "открой телеграм и ютуб."),
    ("Когда я говорю работа открывай телеграм", "работа", "открывай телеграм"),
    ("Запомни когда я скажу рабочий стол два открой терминал", "рабочий стол два", "открой терминал"),
    ("Если я скажу доброе утро открой почту и открой календарь", "доброе утро", "открой почту и открой календарь"),
    ("Запомни: на слова пора спать выключи звук и заблокируй экран", "пора спать", "выключи звук и заблокируй экран"),
    ("Новая команда рабочий режим это открой телеграм и ютуб", "рабочий режим", "открой телеграм и ютуб"),
    ("Запомни команду «кино» — открой нетфликс и разверни на весь экран", "кино", "открой нетфликс и разверни на весь экран"),
    ("когда я скажу включи свет, расскажи анекдот про лампочку", "включи свет", "расскажи анекдот про лампочку"),
    ("Запомни, если скажу тихий час, то ты должна сделать громкость 10", "тихий час", "сделать громкость 10")])
def test_teaching_phrases(G, text, say, then):
    c, = G.parse(text).cmds
    assert (c.op, c.a["do"], c.a["say"], c.a["then"]) == ("learn", "teach", say, then)


@pytest.mark.parametrize("text,do", [
    ("Я имел в виду открой ватсап", "fix"), ("Нет, я сказал громче", "fix"), ("надо было открыть терминал", "fix"), ("это значит открой калькулятор", "fix"),
    ("не то", "wrong"), ("нет, не то", "wrong"), ("Ты не так поняла", "wrong"), ("Неправильно.", "wrong"),
    ("забудь команду рабочий режим", "forget"), ("забудь это", "forget"), ("удали команду погода", "forget"),
    ("Что ты выучила?", "list"), ("Тто ты выучила", "list"), ("То-то выучила", "list"), ("какие у тебя есть команды", "list"), ("покажи мои команды", "list"),
    ("запомни это как рабочий режим", "name"), ("Запомни последние три команды как утро", "name"), ("запомни это", "name")])
def test_other_lessons(G, text, do):
    c, = G.parse(text).cmds
    assert (c.op, c.a["do"]) == ("learn", do)


@pytest.mark.parametrize("text", ["Режим Эволюции.", "Эволюция", "включи режим эволюции", "давай эволюционировать", "Режим революции", "Режим доработки.", "включи режим доработки", "давай тебя доработаем", "хочу тебя научить новому", "давай учиться новому",
                                  "научись новому", "Режим обучения", "давай научим тебя новым командам"])
def test_improvement_mode(G, text):
    c, = G.parse(text).cmds
    assert (c.op, c.a["do"]) == ("ctl", "evo")


@pytest.mark.parametrize("text", ["Научись показывать погоду", "добавь команду, которая показывает курс доллара", "хочу, чтобы ты умела считать калории"])
def test_improvement_task(G, text):
    c, = G.parse(text).cmds
    assert (c.op, c.a["text"]) == ("evo", text)


@pytest.mark.parametrize("text", ["Запомни, что у меня завтра встреча", "я сказал спасибо", "я хотел бы съездить в горы", "забудь про письмо", "Я имел в виду в новом рабочем столе.",
                                  "не то чтобы я против", "удали письмо", "когда я скажу", "покажи команды гитхаба"])
def test_not_a_lesson(G, text):
    assert not any(c.op in ("learn", "evo") for c in G.parse(text).cmds)


def test_waits_for_the_second_half(G):
    assert G.unfinished("Запомни, когда я скажу рабочий режим") and not G.unfinished("Запомни, когда я скажу рабочий режим, открой ютуб") and not G.unfinished("открой ютуб")


# ── phrases from the user's log ──────────────────────────────────────────────
@pytest.mark.parametrize("text,ops", [
    ("Открой Ватсап в прейве", ["open"]), ("Ддай новое окно, брейв.", ["window"]), ("Новое окно в новом рабочем столе.", ["window"]), ("Ладно, тогда открой новое окно", ["window"]),
    ("Е-ма. Закрой Telegram", ["close"]), ("Нет, закрой телеграм", ["close"]), ("Открой, пожалуйста, терминал", ["open"]), ("открой телеграм и ютуб", ["open", "open"]),
    ("Закрой телеграм, ватсап и калькулятор", ["close"] * 3), ("открой телеграм и ютуб и сделай громче", ["open", "open", "vol"]), ("открывай почту", ["open"]),
    ("открой телеграм на новом столе", ["open"])])
def test_from_the_log(G, text, ops):
    p = G.parse(text)
    assert [c.op for c in p.cmds] == ops and not p.rest


@pytest.mark.parametrize("text", ["не открывай телеграм", "Твой Ватсап.", "Мам, закрой окно", "Саша, выключи музыку", "окно браузера", "открой первое видео на столе"])
def test_not_guessed(G, text):
    assert G.parse(text).rest


def test_new_desk(G):
    a = {t: G.parse(t).cmds[0].a for t in ("новое окно в новом рабочем столе", "открой браузер на третьем столе", "открой телеграм на новом столе", "новое окно терминала", "Открой Ватсап в прейве")}
    assert [x.get("ws") for x in a.values()] == ["new", 3, "new", None, None]
    assert "new" not in a["открой телеграм на новом столе"] and a["новое окно терминала"]["id"] == "kitty" and "whatsapp" in a["Открой Ватсап в прейве"]["id"]


# ── lessons: a conversation with a fake assistant ────────────────────────────
def test_teach_by_voice(d, G):
    d.teach("Запомни, когда я скажу рабочий режим, открой телеграм и ютуб.", True)
    assert d.log_ == ["На «рабочий режим» буду делать: открываю Telegram, потом открываю YouTube. Запомнить?", "Запомнила."] and called(G, "Рабочий режим")
    d.teach("Когда я скажу рабочий режим, открой почту", False)
    assert "Заменить на новое: открываю Gmail?" in d.log_[0] and d.learned.items[0].do == ["открой телеграм и ютуб"]
    d.teach("Когда я скажу рабочий режим, открой почту", True)
    assert [s.do for s in d.learned.items] == [["открой почту"]]
    d.teach("Когда я скажу опоздаю, напиши Диме, что я опоздаю", False)
    assert "буду делать: напиши Диме, что я опоздаю." in d.log_[0]      # a model will do this: repeat what was said
    d.teach("Когда я скажу громче, громкость 100", True)
    assert "встроенная команда" in d.log_[0] and called(G, "громче")
    r = d.teach("Когда я скажу стоп, открой почту")
    assert not r.ok and "заняты" in d.log_[0]


def test_correction_becomes_a_phrase(d, G):
    d.hear("Твой Ватсап.")
    d.teach("Я сказал открой ватсап", True)
    assert d.ran == ["открой ватсап"] and d.log_[0] == "Запомнить: «твой ватсап» — это «открой ватсап»?" and called(G, "твой ватсап")
    assert d.diary.items[-1].bad
    d.hear("Дай ватсап")
    d.teach("я имел в виду открой ватсап", True)
    assert len(d.learned.items) == 1 and d.learned.items[0].say == ["твой ватсап", "дай ватсап"]
    d.hear("Открой ватсап.", "сразу")
    d.teach("я сказал открой ватсап")                      # the same thing: there is nothing to learn
    d.diary.items.clear()
    d.teach("я сказал открой ватсап")                      # nothing to talk about


def test_wrong(d, G):
    d.hear("Твой Ватсап.")
    d.hear("эм", "шум")
    d.teach("Не то.", "Открой ватсап.", True)
    assert d.log_[0] == "Что нужно было сделать?" and d.ran == ["Открой ватсап"] and called(G, "твой ватсап")
    assert d.diary.items[0].bad and not d.diary.items[1].bad
    d.hear("Мой Ютуб")
    d.teach("не то", "открой ютуб", True)
    assert d.ran == ["открой ютуб"] and called(G, "мой ютуб")
    d.hear("Мой Гугл")
    d.teach("не то", "неважно")
    d.teach("не то", None)
    d.diary.items.clear()
    d.teach("не то")                                     # nothing was done: this was not said to us
    assert not d.log_


def test_wrong_learned_command_gives_the_phrase_back(d, G):
    d.learned.save(Skill("музыка", ["включи музыку", "моя музыка"], ["открой ютуб"]))
    d.hear("моя музыка", "выучено", did=["музыка"])
    d.teach("не то", "открой спотифай", True)
    assert called(G, "моя музыка")[0] == "открой спотифай" and d.learned.get("музыка").say == ["включи музыку"]


def test_wrong_habit_is_dropped(d, G):
    d.learned.alias("что-то плохо слышно", "громче", auto=True)
    d.hear("Что-то плохо слышно", "выучено", did=["громче"])
    d.teach("не то", "неважно")
    assert not d.learned.items and not called(G, "что-то плохо слышно")


def test_name_what_was_done(d, G):
    d.teach("запомни это")
    assert "нечего" in d.log_[0]
    d.hear("Открой ютуб.", "сразу")
    d.hear("второй стол", "сразу")
    d.hear("ты где", "шум")
    d.hear("Новое письмо", steps=["click «Написать»", "look", "type Привет"], where="brave-origin")
    d.teach("Запомни последние три команды как утро", True)
    assert d.learned.get("утро").do == ["Открой ютуб", "второй стол", "click «Написать»", "look", "type Привет"] and not d.learned.get("утро").where
    d.teach("запомни это", "Быстрое письмо.", True)
    s = d.learned.get("быстрое письмо")
    assert s.do[0] == "click «Написать»" and s.where == "brave-origin"


def test_forget_and_list(d):
    d.teach("что ты выучила")
    assert d.log_[0].startswith("Пока ничего")
    d.teach("когда я скажу рабочий режим, открой телеграм", True)
    d.learned.save(Skill("погода", ["погода", "какая погода"], ["run echo"], about="Говорит погоду."))
    d.learned.alias("сделай-ка чуть погромче", "громче", auto=True)
    d.teach("что ты выучила")
    assert d.log_ == ["Я выучила 2 команды: «рабочий режим», «погода». И ещё 1 привычку."]
    d.teach("забудь команду какая погода", True)
    assert d.log_ == ["Забыть команду «погода»?", "Забыла."] and not d.learned.get("погода")
    d.teach("забудь команду марсоход")
    assert "не знаю" in d.log_[0]
    d.teach("забудь это", False)
    assert d.log_ == ["Забыть команду «рабочий режим»?"] and d.learned.get("рабочий режим")


# ── learning by itself ───────────────────────────────────────────────────────
def test_habit_on_the_second_time(d, G):
    e = d.hear("Что-то плохо слышно", "быстрая модель", steps=["громче"])
    assert not d.teacher.habit(e, "громче")
    e = Story("Что-то плохо слышно.", "быстрая модель", steps=["громче"])
    assert d.teacher.habit(e, "громче") and called(G, "что-то плохо слышно")[0] == "громче" and d.learned.items[0].auto
    d.diary.add(e)
    assert not d.teacher.habit(Story("Что-то плохо слышно", "быстрая модель", steps=["громче"]), "громче")      # it already knows
    d.hear("Создай новое письмо", "быстрая модель", steps=["click «Написать»"], where="brave-origin")
    assert not d.teacher.habit(Story("Создай новое письмо", steps=["click «Новое»"]))      # next time it is another button
    assert d.teacher.habit(Story("Создай новое письмо", steps=["click «Написать»"], where="brave-origin"))
    assert d.learned.items[-1].where == "brave-origin"
    d.cfg["learn"]["habits"] = False
    d.hear("Убавь-ка немножко", steps=["тише"])
    assert not d.teacher.habit(Story("Убавь-ка немножко", steps=["тише"]), "тише")


def test_corrected_phrase_is_not_a_habit(d):
    d.hear("Что-то плохо слышно", steps=["громче"], bad=True)
    assert not d.teacher.habit(Story("Что-то плохо слышно", steps=["громче"]), "громче")


def test_offer_once(d, G):
    offer = lambda e, *a: (d.answers.extend(a), d.log_.clear(), asyncio.run(d.teacher.offer(e)))      # noqa: E731
    steps = ["open brave", "press ctrl+n"]
    offer(d.hear("Чистое окно", steps=steps))
    assert not d.log_
    offer(d.hear("Чистое окно.", steps=["open brave"]))
    assert not d.log_                                    # the steps differ: it depends on the screen
    offer(d.hear("чистое окно", steps=steps), True)
    assert "Второй раз" in d.log_[0] and d.learned.get("чистое окно").do == steps
    d.hear("Другое дело", steps=steps)
    offer(d.hear("Другое дело", steps=steps), False)
    offer(d.hear("Другое дело", steps=steps))            # they refused: do not ask again
    assert not d.log_ and not d.learned.get("другое дело")


# ── the diary ──────────────────────────────────────────────────────────────────
def test_diary(d, G, tmp_path):
    d.hear("Новое окно в другом мире", s=6.0)
    d.hear("новое окно в другом мире", s=9.0, did=["press super+n"])
    d.hear("открой ютуб", "сразу", s=0.2)
    d.hear("найди письмо", did=["click 3"], s=1.8)
    d.hear("ну и вот", "шум")
    d.hear("Твой Ватсап", did=["click 24"], s=2.0, bad=True)
    d.hear("громче", "сразу", bad=True)
    d.hear("передумал", ok=False, note="остановлено")
    again = Diary(str(tmp_path / "diary.jsonl"))
    assert [(x.said, x.how, x.ok, x.s, x.did, x.bad) for x in again.items] == [(x.said, x.how, x.ok, x.s, x.did, x.bad) for x in d.diary.items]
    hard = again.hard(G.understands)
    assert [(n, e.said) for n, e in hard] == [(2, "новое окно в другом мире"), (1, "громче"), (1, "Твой Ватсап")]
    d.learned.alias("твой ватсап", "открой ватсап")
    d.hear("Твой Ватсап", did=["click 24"], s=9.0)
    assert "Трудные фразы" in d.teacher.report() and "«Твой Ватсап» — пилот" in d.teacher.report()
    assert os.stat(tmp_path / "diary.jsonl").st_mode & 0o777 == 0o600
    quiet = Diary(str(tmp_path / "нет.jsonl"), on_disk=False)
    quiet.add(Story("секрет"))
    assert not os.path.exists(tmp_path / "нет.jsonl") and not quiet.items


def test_diary_does_not_grow(tmp_path):
    path = str(tmp_path / "d.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"said": "а", "ok": true}\nмусор\n' * 500)
    assert len(Diary(path).items) == Diary.KEEP and len(open(path).readlines()) == Diary.KEEP


# ── Claude's tools ───────────────────────────────────────────────────────────
def test_claude_teaches(d, G):
    t = {x.name: x for x in d.teacher.tools()}
    call = lambda tool, **a: asyncio.run(t[tool].handler(a))["content"][0]["text"]      # noqa: E731
    assert "нет файла" in call("teach", name="Диск", say=["сколько места"], do=["run ./disk.sh"], about="Место на диске")
    os.makedirs(d.learned.dir, exist_ok=True)
    open(f"{d.learned.dir}/disk.sh", "w").write("#!/bin/sh\necho 1\n")
    got = call("teach", name="Диск", say=["«Сколько места?»", "место на диске", ""], do=["run ./disk.sh", "открой ютуб", "напиши Диме, что я опоздаю"], about="Место на диске")
    assert "работает" in got and "ютуб: сразу" in got and "через Claude" in got and called(G, "Сколько места")
    assert "встроенной командой" in call("teach", name="Громко", say=["громче"], do=["громкость 100"], about="Очень громко")
    assert 'name = "Диск"' in call("learned") and "забыта" in call("forget", name="диск") and "нет" in call("forget", name="диск")
    assert "Последние фразы" in call("recent") and not d.learned.for_pilot().count("громкость")
    d.learned.save(Skill("погода", ["погода", "погода в {город}"], ["run echo"], about="Говорит погоду"))
    assert "«погода», «погода в {город}»: Говорит погоду" in d.learned.for_pilot() and d.learned.for_model() == [("громче", "Очень громко"), ("погода", "Говорит погоду")]
    assert d.learned.dir in d.teacher.task() and "<" not in d.teacher.task().replace("«", "").replace("->", "")
    d.hear("Непонятное дело", s=7)
    assert d.teacher.greeting().endswith("Таких фраз 1.")


def test_disabled_diary_does_not_open_history(tmp_path, monkeypatch):
    path = str(tmp_path / "diary.jsonl")
    Diary(path).add(Story("old phrase"))
    assert Diary(path).recent()
    def forbidden(*args, **kwargs):
        raise AssertionError("A disabled diary must not access the file")
    monkeypatch.setattr("vibedive.learn.open", forbidden, raising=False)
    diary = Diary(path, on_disk=False)
    new = Story("new phrase")
    diary.add(new)
    diary.mark(new)
    assert not diary.items and not diary.recent() and not diary.before(new)
    assert not diary.hard(lambda phrase: False)
