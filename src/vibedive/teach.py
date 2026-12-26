"""Teaching the assistant.

By voice in a few seconds, without neural networks: “when I say work mode, open Telegram and YouTube”, “not that”,
“I meant open WhatsApp”, “remember that as …”, “forget the command …”, “what have you learned”.
By itself: the same request for the second time is remembered (the quick model) or offered to be remembered (the pilot).
With Claude: “evolution mode”, “learn to …”: it writes a command, checks it, and the command works at once.
"""

from __future__ import annotations

import asyncio
import os
import re
import time

from .act import Done, plural
from .config import PATH, ROOT, STATE
from .grammar import yesno
from .lang import norm, pack, tr
from .learn import Diary, Skill, Story, kind

LESSON, DECLINED = "урок", "отказ"
REMEMBERED, BROKEN = tr("Запомнила.", "Got it, I’ll remember."), tr("в файле команд ошибка, сначала её нужно исправить.", "there’s an error in the commands file, it has to be fixed first.")
THEN = tr(", потом ", ", then ")
SKIP = re.compile(tr(r"(?:уже )?(?:ничего|неважно|проехали|забудь|все нормально)(?: .+)?",
                     r"(?:oh |no )?(?:nothing|never ?mind|forget (?:it|about (?:it|that))|(?:it )?doesnt matter|(?:its|thats) (?:ok|fine|all right|alright|nothing)|no worries|skip (?:it|that)|leave it|cancel)(?: .+)?"))
HERE = {"click", "double", "right", "type", "press", "scroll"}      # steps that depend on which window is in front

TASK = pack("prompts").TEACH


def spoken(text: str) -> str:
    """A phrase without punctuation at the ends, as it is written in a pattern."""
    return re.sub(r"^[\s.,!?;:«»“”\"—-]+|[\s.,!?;:«»“”\"—-]+$", "", text).lower()


def step(text: str) -> str:
    return re.sub(r"^[\s.,;:—-]+|[\s.,;—-]+$", "", text)


class Teacher:
    FRESH = 120                                         # seconds: which past phrase a correction refers to

    def __init__(self, d):
        self.d = d
        self.last = ""                                  # the last learned command, for “forget that”

    # ── lessons by voice ────────────────────────────────────────────────────────
    async def lesson(self, a: dict) -> Done:
        self.d.told(LESSON)
        await asyncio.sleep(0.03)                       # the work stopped by this phrase will have time to get into the diary
        return await getattr(self, "_" + a["do"])(a)

    def _before(self, noise: bool) -> Story | None:
        """The phrase in question. noise: one that seemed to be background noise will do too."""
        for e in reversed(self.d.diary.items):
            if time.time() - e.at > self.FRESH:
                return None
            if e.how not in (LESSON, DECLINED) and (noise or e.how != "шум"):
                return e
        return None

    async def _teach(self, a: dict) -> Done:
        say, then = spoken(a["say"]), step(a["then"])
        s, plan = Skill(say, [say], [then]), self._plan(then)
        old = self.d.learned.owner(s.phrases[0])
        if old and not old.auto:
            q = tr(f"На «{say}» я уже делаю другое: {self._tell(old)}. Заменить на новое: {plan}?", f"“{say}” already does something else: {self._tell(old)}. Replace it with this: {plan}?")
        elif self.d.grammar.builtin(say):
            q = tr(f"«{say}» — встроенная команда. Заменить её на новую: {plan}?", f"“{say}” is a built-in command. Replace it with this: {plan}?")
        else:
            q = tr(f"На «{say}» буду делать: {plan}. Запомнить?", f"When you say “{say}”: {plan}. Shall I remember that?")
        return await self._save(s, q)

    def _plan(self, then: str) -> str:
        """How the assistant understood the request. In its own words: a misheard word is easier to notice that way than when the phrase is repeated."""
        p = self.d.grammar.parse(then)
        return THEN.join(c.say[:1].lower() + c.say[1:] for c in p.cmds) if p.cmds and not p.rest else then

    def _tell(self, s: Skill) -> str:
        """What a command does, in the words of the assistant."""
        return THEN.join(tr("запускаю программу", "running a program") if kind(x) == "run" else x if kind(x) == "act" else self._plan(x) for x in s.do)

    async def _save(self, s: Skill, question: str) -> Done:
        if bad := self.d.learned.problems(s, self.d.grammar, take=True):
            self.d.say(tr("Не получится: ", "I can’t: ") + BROKEN if self.d.learned.error else tr("Так не получится", "That won’t work") + f": {bad[0]}.")
            return Done(False, note=bad[0])
        if not await self.d.confirm(question):
            self.d.phase("idle", tr("Не запомнила", "Not saved"), dim=True, hold=1.5)
            return Done(note=tr("не запомнила: ты отказался", "not saved: you said no"))
        self.d.learned.save(s, take=True)
        self.last = s.name
        self.d.log(tr("выучено: ", "learned: ") + self.d.veil(f"{' / '.join(s.say)} → {' | '.join(s.do)}"))
        self.d.say(REMEMBERED)
        return Done()

    async def _fix(self, a: dict) -> Done:
        return await self._instead(self._before(True), a["then"])

    async def _wrong(self, a: dict) -> Done:
        was = self._before(False)
        if was is None:                                 # nothing was being done, so this was not for us
            self.d.phase("idle", "")
            return Done()
        self.d.diary.mark(was)
        if was.how == "выучено" and was.did and (s := self.d.learned.get(was.did[0])) and s.auto and not self.d.learned.error:
            self.d.learned.forget(s)                    # the habit turned out to be harmful
        got = await self.d.ask(tr("Что нужно было сделать?", "What should I have done?"))
        if not got or yesno(got) is False or SKIP.fullmatch(norm(got)):
            self.d.phase("idle", "")
            return Done()
        return await self._instead(was, got)

    async def _instead(self, was: Story | None, then: str) -> Done:
        """Do what was really asked for and offer to remember it."""
        then = step(then)
        if was and not was.bad:
            self.d.diary.mark(was)
        r = await self.d.inside(self.d.work(then))
        if not r.ok or r.note or was is None or Diary.same(was.said, then) or len(was.said.split()) > 8:
            return r
        say = spoken(was.said)
        if self.d.learned.problems(Skill(then, [say], [then]), self.d.grammar, take=True):
            return r
        if await self.d.confirm(tr(f"Запомнить: «{say}» — это «{then}»?", f"Shall I remember that “{say}” means “{then}”?")):
            self.last = self.d.learned.alias(say, then).name
            self.d.log(tr("выучено: ", "learned: ") + self.d.veil(f"{say} → {then}"))
            self.d.say(REMEMBERED)
        return r

    async def _name(self, a: dict) -> Done:
        """“Remember that as …”, “remember the last three commands as …”."""
        done = [e for e in self.d.diary.items if e.how not in (LESSON, DECLINED, "шум", "Клод") and e.ok and not e.bad and time.time() - e.at < 1800][-max(1, a["n"]):]
        if not done:
            self.d.say(tr("Пока нечего запоминать. Сначала скажи, что сделать.", "There’s nothing to remember yet. Tell me what to do first."))
            return Done()
        say = spoken(a["say"] or await self.d.ask(tr("Какой фразой это вызывать?", "What will you say to run it?")) or "")
        if not say:
            return Done(note=tr("не запомнила: нет фразы", "not saved: there’s no phrase"))
        do = [x for e in done for x in (e.steps if e.how == "пилот" and e.steps else [step(e.said)])]
        s = Skill(say, [say], do, where=done[0].where if do[0].split()[0] in HERE else "")
        return await self._save(s, tr(f"На «{say}» буду делать: {self._tell(s)}. Запомнить?", f"When you say “{say}”: {self._tell(s)}. Shall I remember that?"))

    async def _forget(self, a: dict) -> Done:
        L = self.d.learned
        if a["what"]:
            s = L.find(a["what"])
        else:
            s = L.get(self.last) or next((L.get(e.did[0]) for e in reversed(self.d.diary.items) if e.how == "выучено" and e.did), None)
        if s is None:
            self.d.say(tr(f"Команды «{spoken(a['what'])}» я не знаю.", f"I don’t know a command called “{spoken(a['what'])}”.") if a["what"] else tr("Скажи, какую команду забыть.", "Tell me which command to forget."))
            return Done()
        if L.error:
            self.d.say(BROKEN[:1].upper() + BROKEN[1:])
            return Done(False, note=L.error)
        if await self.d.confirm(tr(f"Забыть команду «{s.name}»?", f"Forget the command “{s.name}”?"), " / ".join(s.say)[:300]):
            L.forget(s)
            self.d.log(tr("забыто: ", "forgotten: ") + self.d.veil(f"{s.name}"))
            self.d.say(tr("Забыла.", "Forgotten."))
        return Done()

    async def _list(self, a: dict) -> Done:
        mine, own = ([s for s in self.d.learned.items if s.auto == auto] for auto in (False, True))
        if not mine and not own:
            self.d.say(tr("Пока ничего. Скажи: запомни, когда я скажу рабочий режим, открой телеграм. Или включи режим эволюции.", "Nothing yet. Say: when I say work mode, open Telegram. Or turn on evolution mode."))
            return Done()
        names = ", ".join(tr(f"«{s.name}»", f"“{s.name}”") for s in mine[-6:])
        extra, many = plural(len(own), "привычку", "привычки", "привычек", "habit"), plural(len(mine), "команду", "команды", "команд", "command")
        said = (tr(f"Я выучила {many}: {names}.", f"I’ve learned {many}: {names}.") + (tr(f" И ещё {extra}.", f" And {extra}.") if own else "") if mine else
                tr(f"Команд пока нет, но я запомнила {extra}.", f"No commands yet, but I’ve picked up {extra}."))
        rows = [tr(f"«{s.say[0]}»", f"“{s.say[0]}”") + f" — {s.about.rstrip('.') or self._tell(s)}" for s in (mine or own)[-10:]]
        self.d.say(said, "\n".join(rows))
        return Done()

    # ── learning by itself ──────────────────────────────────────────────────────────
    def habit(self, e: Story, target: str = "") -> bool:
        """The quick model understood a request the same way for the second time: from now on we can do without it. target: a phrase that parsing understands."""
        say = spoken(e.said)
        if not self.d.cfg["learn"]["habits"] or len(say) < 6 or len(say.split()) > 8 or not e.steps:
            return False
        if not any(x.ok and not x.bad and x.steps == e.steps for x in self.d.diary.before(e)):
            return False
        s = Skill(target or say, [say], [target] if target else e.steps, where=e.where, auto=True)
        if self.d.learned.owner(s.phrases[0]) or self.d.learned.problems(s, self.d.grammar):
            return False
        if target:
            self.d.learned.alias(say, target, auto=True)
        else:
            self.d.learned.save(s)
        self.last = s.name
        self.d.log(tr("привычка: ", "habit: ") + self.d.veil(f"{say} → {' | '.join(s.do)}"))
        return True

    async def offer(self, e: Story) -> None:
        """The pilot did the same thing with the same steps for the second time: offer to remember it. We ask only once."""
        if not self.d.cfg["learn"]["habits"] or not e.ok or e.note or not e.steps or len(e.said.split()) > 10:
            return
        was = self.d.diary.before(e)
        if any(x.how == DECLINED for x in was) or not any(x.how == "пилот" and x.ok and not x.bad and x.steps == e.steps for x in was):
            return
        say = spoken(e.said)
        s = Skill(say, [say], e.steps, where=e.where)
        if self.d.learned.problems(s, self.d.grammar) or not await self.d.idle(1.0) or e.bad:
            return
        if await self.d.confirm(tr(f"Второй раз делаю это одинаково. Запомнить «{say}», чтобы дальше сразу?", f"That’s the second time I’ve done this the same way. Remember “{say}” to do it at once from now on?"), self._tell(s), timeout=15):
            self.d.learned.save(s)
            self.last = s.name
            self.d.log(tr("выучено: ", "learned: ") + self.d.veil(f"{say} → {' | '.join(s.do)}"))
            self.d.say(REMEMBERED)
        else:
            self.d.diary.add(Story(e.said, DECLINED))

    # ── together with Claude ──────────────────────────────────────────────────────
    def task(self) -> str:
        config = os.environ.get("VIBEDIVE_CONFIG", PATH)
        return TASK.replace("<dir>", self.d.learned.dir).replace("<config>", config).replace("<root>", ROOT).replace("<log>", f"{STATE}/vibedive.log")

    def greeting(self) -> str:
        n = len(self.d.diary.hard(self.d.grammar.understands))
        return tr("Режим эволюции. Чему научить?", "Evolution mode. What should I learn?") + (
            tr(f" Или скажи: разбери, что не получалось. Таких фраз {n}.", f" Or say: look into what went wrong. I have {n} such phrase{'s' * (n != 1)}.") if n else "")

    def report(self) -> str:
        """What the assistant heard and what came of it, for Claude."""
        hard = self.d.diary.hard(self.d.grammar.understands)
        rows = [tr("Последние фразы, новые внизу:", "Recent phrases, the newest at the bottom:"), *(self.d.diary.recent(15) or [tr("пусто", "empty")]), "",
                tr("Трудные фразы за две недели, частые сверху:", "Difficult phrases of the last two weeks, the most frequent on top:")]
        return "\n".join(rows + ([f"{plural(n, 'раз', 'раза', 'раз', 'time')}: {e.line()}" for n, e in hard[:15]] or [tr("нет", "none")]))

    def _how(self, do: str) -> str:
        k = kind(do)
        if k == "run":
            return tr("программа", "a program")
        return (tr("сразу", "at once") if k == "act" or self.d.grammar.understands(re.sub(r"\{[^}]*\}", tr("слово", "word"), do)) else
                tr("через Claude по снимку экрана, 2–5 секунд", "through Claude from a screenshot, 2–5 seconds"))

    def _teach_tool(self, a: dict) -> str:
        L, clean = self.d.learned, lambda v: [x for x in (" ".join(str(y).split()) for y in v) if x]
        name = " ".join(a["name"].split())
        s = Skill(name, [spoken(x) for x in clean(a["say"])], clean(a["do"]), *(" ".join(a.get(k, "").split()) for k in ("about", "ask", "where")))
        if bad := L.problems(s, self.d.grammar):
            return tr("Не сохранено:", "Not saved:") + "\n" + "\n".join("- " + x for x in bad)
        hidden = [x for x in s.say if self.d.grammar.builtin(x)]
        L.save(s)
        self.last = name
        self.d.log(tr("выучено: ", "learned: ") + self.d.veil(f"{' / '.join(s.say)} → {' | '.join(s.do)}"))
        self.d.phase("act", tr("Выучила", "Learned") + f": {name}")
        rows = [tr(f"Команда «{name}» работает.", f"The command “{name}” works."), *(f"- {d}: {self._how(d)}" for d in s.do)]
        return "\n".join(rows + [tr(f"Внимание: «{x}» раньше было встроенной командой, теперь вызывает эту.", f"Note: “{x}” used to be a built-in command, now it runs this one.") for x in hidden])

    def tools(self) -> list:
        from claude_agent_sdk import tool
        many = {"type": "array", "items": {"type": "string"}}
        text = lambda s: {"content": [{"type": "text", "text": s}]}      # noqa: E731

        @tool("teach", tr("Научить помощника команде: новая добавляется, с тем же названием — заменяется. Работает сразу.", "Teach the assistant a command: a new one is added, one with the same name is replaced. It works right away."),
              {"type": "object", "required": ["name", "say", "do", "about"], "properties": {
                  "name": {"type": "string", "description": tr("До четырёх слов", "Up to four words")}, "say": {**many, "description": tr("Фразы, места: {слово}, {число}", "Phrases, slots: {word}, {number}")},
                  "do": {**many, "description": tr("Шаги: фраза, точное действие или run ./программа {слово}", "Steps: a phrase, an exact action or run ./program {word}")}, "about": {"type": "string", "description": tr("Что делает, одно предложение", "What it does, one sentence")},
                  "ask": {"type": "string", "description": tr("Вопрос перед необратимым действием", "The question before an action that can’t be undone")}, "where": {"type": "string", "description": tr("Класс окна, если только в одной программе", "The window class, if it is for one app only")}}})
        async def teach(a):
            return text(self._teach_tool(a))

        @tool("try_phrase", tr("Выполнить фразу так, будто её сказал пользователь: действие произойдёт на его экране. Вернёт, что получилось и что прозвучало бы вслух.",
                               "Run a phrase as if the user had said it: the action happens on their screen. Returns the result and what would have been said aloud."), {"phrase": str})
        async def try_phrase(a):
            return text(await self.d.rehearse(a["phrase"]))

        @tool("recent", tr("Что помощник слышал в последнее время, что сделал и на каких фразах споткнулся.", "What the assistant has heard lately, what it did and which phrases it stumbled on."), {})
        async def recent(a):
            return text(self.report())

        @tool("learned", tr("Все выученные команды.", "All learned commands."), {})
        async def learned(a):
            return text("\n".join(s.toml() for s in self.d.learned.items) or tr("Пока ничего не выучено.", "Nothing learned yet."))

        @tool("forget", tr("Забыть команду по названию.", "Forget a command by its name."), {"name": str})
        async def forget(a):
            if self.d.learned.error:
                return text(tr(f"В файле {self.d.learned.path} ошибка", f"There is an error in the file {self.d.learned.path}") + f": {self.d.learned.error}")
            if s := self.d.learned.get(a["name"]) or self.d.learned.find(a["name"]):
                self.d.learned.forget(s)
                return text(tr(f"Команда «{s.name}» забыта.", f"The command “{s.name}” is forgotten."))
            return text(tr("Такой команды нет.", "There is no such command."))

        @tool("restart", tr("Перезапустить помощника, чтобы подействовали новые настройки или правка самой программы. Случится, когда ты договоришь; разговор закончится.",
                            "Restart the assistant so that new settings or a change in the program take effect. It happens once you finish speaking; the conversation ends."), {})
        async def restart(a):
            self.d.restart_later()
            return text(tr("Перезапуск начнётся после твоего ответа. Скажи пользователю, что через пару секунд помощник снова будет слушать.", "The restart begins after your answer. Tell the user that the assistant will be listening again in a couple of seconds."))
        return [teach, try_phrase, recent, learned, forget, restart]
