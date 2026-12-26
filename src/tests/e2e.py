"""End-to-end test: a synthetic voice → the assistant → an invisible desktop.

    eval "$(tests/nest.sh env)"; .venv/bin/python tests/e2e.py quick|fast|pilot|claude|misc|ask|talk|learn|evo|live|live2
Time is counted from the last sound of the phrase to a visible change of the windows (checked every 4 ms).
AIR=1 is the real thing: phrases come out of the speakers and the laptop microphone listens (AIR=1.0 starts from this microphone level).
"""
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.abspath(os.environ.get("VIBEDIVE_APP", ROOT))  # optional checkout to test
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from voice_file import synth  # noqa: E402

from vibedive.desk import dispatch, hj  # noqa: E402
from vibedive.lang import LANG, tr  # noqa: E402

NAME = "vibedive-test"
RUN = f"{os.environ['XDG_RUNTIME_DIR']}/{NAME}"
STATE = f"/tmp/claude-1000/{NAME}-state"
MIC = f"{RUN}-mic"
SHOTS = os.environ.get("VIBEDIVE_SHOTS", "")
AIR = os.environ.get("AIR", "")
BORN = time.time()
SKILLS = tr("skills", "skills-en")
MAIL, INBOX = tr(("mail.html", "Тестовая почта"), ("mail.en.html", "Test mail"))


def fresh_browser() -> None:
    """A clean browser for every group (tabs of past groups take 100 MB each); refuses if memory is short."""
    subprocess.run([f"{HERE}/browser.sh", "stop"])
    if subprocess.run([f"{HERE}/nest.sh", "room"]).returncode:
        raise SystemExit(3)
    dispatch('hl.dsp.focus({ workspace = "1" })')          # workspaces are counted in order: with the first one empty, the second would become “first”
    subprocess.run([f"{HERE}/browser.sh", "start", f"file://{HERE}/{MAIL}"], env={**os.environ, **({} if LANG == "ru" else {"LANGUAGE": "en_US"})})


def open_mail() -> None:
    """Every group starts from the same page, whatever the previous one left behind."""
    subprocess.run(["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "1" })'], capture_output=True)
    for w in hj("clients") or []:
        if not w["class"].startswith("brave"):
            os.kill(w["pid"], signal.SIGTERM)
    if not state()[1].startswith(f"{INBOX} –"):
        subprocess.Popen([f"{HERE}/browser-open.sh", f"file://{HERE}/{MAIL}"])
    end = time.monotonic() + 8
    while time.monotonic() < end and not (state()[1].startswith(f"{INBOX} –") and state()[0].startswith("brave")):
        time.sleep(0.05)
    print("page:", state()[1])
    time.sleep(0.6)


def state() -> tuple:
    ws = hj("clients") or []
    a = hj("activewindow") or {}
    return (a.get("class", ""), a.get("title", ""), a.get("fullscreen", 0), tuple(a.get("size", ())), len(ws), (hj("activeworkspace") or {}).get("id"))


class Run:
    def __init__(self, cfg: str = "", top: str = ""):
        shutil.rmtree(STATE, ignore_errors=True)
        os.makedirs(f"{STATE}/{NAME}", exist_ok=True)
        for f in (MIC, MIC + ".log", f"{RUN}/ctl"):              # ctl: a crashed start leaves an ordinary file instead of the pipe, and the next start fails on it
            if os.path.exists(f):
                os.unlink(f)
        os.mkfifo(MIC)
        conf = f"{STATE}/config.toml"
        with open(conf, "w") as f:
            f.write(f'language = "{LANG}"\n' + top + f'[listen]\necho_cancel = false\n[claude]\nfolder = "{STATE}/work"\n' + cfg)
        os.makedirs(f"{STATE}/work", exist_ok=True)
        os.makedirs(f"{STATE}/bin", exist_ok=True)
        with open(f"{STATE}/bin/hex", "w") as f:           # the real Hex takes no part in the tests
            f.write(f"""#!/bin/sh
[ -e {STATE}/hexrec ] && r='"dictation"' || r=null
echo '{{"capture":{{"recording":'$r'}}}}'
""")
        with open(f"{STATE}/bin/notify-send", "w") as f:
            f.write(f'#!/bin/sh\nprintf "%s | " "$@" >> {STATE}/notes.txt; echo >> {STATE}/notes.txt\n')
        os.chmod(f"{STATE}/bin/notify-send", 0o755)
        os.chmod(f"{STATE}/bin/hex", 0o755)
        env = {**os.environ, "PATH": f"{STATE}/bin:{os.environ['PATH']}", "VIBEDIVE_NAME": NAME, "XDG_STATE_HOME": STATE, "VIBEDIVE_CONFIG": conf, "VIBEDIVE_DEBUG": "1",
               "VIBEDIVE_SESSIONS_IN": STATE,              # do not see or touch the user's real sessions
               "VIBEDIVE_MIC_CMD": f"{sys.executable} {HERE}/fake_mic.py {MIC}",
               "VIBEDIVE_SPEAKER_CMD": f"{sys.executable} {HERE}/fake_speaker.py {STATE}/voice.pcm {{rate}}",
               "VIBEDIVE_BROWSER": f"{HERE}/browser-open.sh"}
        env.pop("VIBEDIVE_LANG", None)                      # the assistant takes the language from the settings, as it does for a person
        if AIR:
            del env["VIBEDIVE_MIC_CMD"]
        self.t0 = time.monotonic()
        self.p = subprocess.Popen([f"{APP}/.venv/bin/python", "-m", "vibedive", "start"], cwd=APP, env=env, stdin=subprocess.DEVNULL,
                                  stdout=open(f"{STATE}/out.txt", "w"), stderr=subprocess.STDOUT)
        self.log = f"{STATE}/{NAME}/vibedive.log"

    def text(self) -> str:
        return open(self.log, encoding="utf-8").read() if os.path.exists(self.log) else ""

    def wait(self, pat: str, timeout: float = 20, start: int = 0) -> re.Match | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if m := re.search(pat, self.text()[start:]):
                return m
            if self.p.poll() is not None:
                return None
            time.sleep(0.02)
        return None

    def ctl(self, s: str) -> None:
        with open(f"{RUN}/ctl", "w") as f:
            f.write(s + "\n")

    def say(self, phrase: str, want: str = "", timeout: float = 5, settle: float = 0.5) -> None:
        """want is a regular expression for “class | title | workspaces…” or for the log (with the prefix log:)."""
        path = synth([phrase], f"{HERE}/wav")[0]
        before, n0 = state(), len(self.text())
        if AIR:
            subprocess.run(["pw-play", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", path])
            t_end = time.monotonic()
        else:
            t_end = self._feed(phrase, path)
        if not t_end:
            return
        hit, now = None, before
        while time.monotonic() - t_end < timeout:
            if want.startswith("log:"):
                if re.search(want[4:], self.text()[n0:]):
                    hit = time.monotonic()
                    break
            else:
                now = state()
                if now != before and (not want or re.search(want, " | ".join(map(str, now)), re.I)):
                    hit = time.monotonic()
                    break
            time.sleep(0.004)
        took = f"{(hit - t_end) * 1000:6.0f} ms" if hit else "   —     "
        print(f"{'✓' if hit else '✗'} {took} «{phrase}» → {str(now[1])[:60] if not want.startswith('log:') else want[4:]}", flush=True)
        if not hit:
            print("    before:", before[:3], "\n    " + "\n    ".join(self.text()[n0:].splitlines()[-9:]))
        time.sleep(settle)

    def _feed(self, phrase: str, path: str) -> float:
        """A phrase into the fake microphone. Returns the time of its last sound."""
        with open(MIC + ".log") as f:
            f.seek(0, 2)
            for i in range(60):                            # the microphone is off: do not wait forever
                try:
                    m = os.open(MIC, os.O_WRONLY | os.O_NONBLOCK)
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                print(f"✗    —      “{phrase}”: the microphone is off\n    " + "\n    ".join(self.text().splitlines()[-6:]), flush=True)
                return 0.0
            os.write(m, (path + "\n").encode())
            os.close(m)
            line = ""
            while " " not in line or not line.startswith("end"):
                line = f.readline() or line
                time.sleep(0.002)
        return float(line.split()[1])

    def until(self, title: str, fn, timeout: float) -> bool:
        t = time.monotonic()
        while not (got := fn()) and time.monotonic() - t < timeout:
            time.sleep(0.05)
        print(f"{'✓' if got else '✗'} {time.monotonic() - t:5.1f} s  {title}: {got}", flush=True)
        return bool(got)

    def shot(self, name: str, geom: str = "260,20 760x420") -> None:
        if SHOTS:
            subprocess.run(["/usr/bin/grim", "-g", geom, f"{SHOTS}/{name}.png"])

    def rss(self) -> str:
        out, mine = [], {str(self.p.pid)}
        for pid, ppid, args in (ln.split(None, 2) for ln in subprocess.run(["ps", "-eo", "pid,ppid,args", "--sort=start_time"], capture_output=True, text=True).stdout.splitlines()[1:]):
            if (pid in mine or ppid in mine) and "fake_" not in args:
                mine.add(pid)
                try:
                    m = re.search(r"^Pss:\s+(\d+)", open(f"/proc/{pid}/smaps_rollup").read(), re.M)
                    out.append(f"{os.path.basename(args.split()[0])} {int(m[1]) // 1024} МБ")
                except (OSError, TypeError):
                    pass
        return ", ".join(out)

    def stop(self) -> None:
        t = time.monotonic()
        self.p.send_signal(signal.SIGTERM)
        try:
            self.p.wait(8)
            print("✓" if time.monotonic() - t < 5 and self.p.returncode == 0 else "✗", f"closed in {time.monotonic() - t:.1f} s, code {self.p.returncode}")
        except subprocess.TimeoutExpired:
            print("✗ did not close by itself")
            self.p.kill()
        err = [ln for ln in self.text().splitlines() if re.search(r" E |Traceback|Error", ln)]
        out = open(f"{STATE}/out.txt").read().strip()
        print("errors:", err or "none", ("| output: " + out[-600:]) if out else "")
        os.unlink(MIC)


def ready(r: Run, pilot: bool = False) -> bool:
    if not r.wait(tr("слух готов", "hearing is ready")):
        print("did not start:", r.text()[-800:], open(f"{STATE}/out.txt").read()[-1500:])
        return False
    print(f"hearing is ready in {time.monotonic() - r.t0:.1f} s")
    if pilot:
        print("the pilot is ready" if r.wait(tr("пилот готов", "pilot is ready"), 25) else "the pilot is not ready", f"in {time.monotonic() - r.t0:.1f} s")
    time.sleep(0.4)
    return True


def quick(r: Run) -> None:
    r.say("Нажми написать.", "compose")
    r.say("Новая вкладка.", "новая вкладка")
    r.say("Закрой вкладку.", "почта")
    r.say("Открой калькулятор.", "calculator")
    r.say("Перейди на второй стол.", r"\| 2$")
    r.say("Вернись на первый стол.", r"\| 1$")
    r.say("Закрой калькулятор.", "почта")
    r.say("Открой калькулятор и разверни на весь экран.", r"calculator.*\| 2 \|")
    r.say("Закрой окно.", "почта")
    r.say("Открой письмо от мамы.", "open Мама")
    r.say("Нажми на настройки.", "settings")


def fast(r: Run) -> None:
    r.say("Создай новое письмо.", "compose")
    r.say("Хочу поменять параметры.", "settings")
    r.say("Выброси этот черновик.", "log:вопрос:", 5, 0.6)
    r.say("Нет.", "log:Не стал|Отменено", 5)
    r.say("Включи что-нибудь спокойное для работы.", "YouTube", 10, 1.0)
    r.say("Включи джаз.", "log:решение: play", 6, 2.5)
    r.say("Слушай, а ты вчера ходил в кино?", "log:решение", 8, 1.0)
    open_mail()
    r.say("Создай новое письмо.", "compose", 6)
    r.say("Выброси этот черновик.", "log:вопрос:", 6, 0.3)       # close with an unanswered question


def claude(r: Run) -> None:
    r.say("Клод, сколько будет семнадцать умножить на двадцать три?", "log:Клод: первое слово", 15, 0.8)
    r.shot("card")
    time.sleep(1.5)
    r.say("Расскажи подробно, как устроен вулкан.", "log:фраза:", 15, 0.3)
    r.say("Ага.", "log:пропускаю", 5, 0)                  # while Claude is thinking
    r.until("Claude is telling the story", lambda: re.search(r"вулкан(.|\n)*голос: начал", r.text()), 15)
    time.sleep(1.6)
    r.shot("card2")
    r.say("Угу.", "log:пропускаю", 5, 2.5)
    r.shot("card3")
    r.say("Стоп.", "log:замолчал", 5, 0.8)
    r.say("Новая вкладка.", "новая вкладка", 5)
    r.say("Создай файл покупки, в нём молоко, хлеб и сыр. На экране не открывай.", "log:фраза:", 5, 0)
    r.until("Claude created the file", lambda: os.listdir(f"{STATE}/work"), 40)
    time.sleep(2)
    r.say("Быстрый режим.", "log:быстрый режим", 5)


def misc(r: Run) -> None:
    from vibedive.desk import Desk
    r.say("Покажи номера.", "log:номеров на экране", 5, 0.5)
    r.shot("marks", "0,0 1280x720")
    r.say("Нажми номер двенадцать.", "log:конца речи: ", 4)
    if os.environ.get("VIBEDIVE_TEST_TIMER"):             # the notification will come to the real screen
        r.say("Поставь таймер на три секунды.", "log:конца речи: Таймер", 4, 0.1)
        print("the timer went off:", bool(r.wait("таймер вышел", 6)))
        time.sleep(2.0)
    open(f"{STATE}/hexrec", "w").close()                 # “Hex is recording”
    r.say("Новая вкладка.", "log:диктовка в Hex", 5, 1.2)
    print("✓" if "Новая вкладка" not in state()[1] else "✗", "dictation was not taken for a command:", state()[1][:40])
    os.unlink(f"{STATE}/hexrec")
    r.say("Новая вкладка.", "новая вкладка", 5)
    r.say("Закрой вкладку.", "почта", 5)
    r.say("Что ты умеешь?", "log:голос: начал", 5, 0.5)
    keys = Desk().hands                                   # a “physical” Escape: it comes through Hyprland, not from the assistant
    n = len(r.text())
    keys.key(["Escape"]); time.sleep(0.15); keys.key(["Escape"])
    print("Esc×2 stopped the voice:", bool(r.wait("стоп", 2, n)))
    time.sleep(0.8)
    n = len(r.text())
    keys.key(["Escape"]); time.sleep(0.15); keys.key(["Escape"])
    print("Esc×2 again put it to sleep:", bool(r.wait("сплю", 2, n)))
    r.ctl("start"); time.sleep(0.6)
    r.say("Не слушай.", "log:сплю", 5)


def ask(r: Run) -> None:
    r.say("Клод, создай файл проба со словом тест. На экране не открывай.", "log:вопрос: Клод хочет", 30, 1.2)
    r.shot("permission")
    r.say("Да, можно.", "log:фраза:|голос:", 5, 0)
    r.until("the file appeared after “yes”", lambda: os.listdir(f"{STATE}/work"), 20)
    time.sleep(3)
    print("✓" if len(re.findall("вопрос:", r.text())) == 1 else "✗", "“go ahead” after “yes” was not taken for a new request")
    r.say("Спроси меня через варианты, какой цвет я хочу: чёрный, белый или серый.", "log:вопрос: .*(цвет|Цвет)", 25, 1.2)
    r.shot("options")
    r.say("Второй.", "log:ответ Клода: .*бел", 15, 1.0)
    print("Claude answered:", r.p.poll() is None and (re.findall(r"ответ Клода: (.*)", r.text()) or ["—"])[-1][:120])
    r.say("Продолжи в терминале.", "kitty", 8, 1.5)
    r.shot("terminal", "0,0 1280x720")
    for w in hj("clients"):
        if w["class"] == "kitty":
            os.kill(w["pid"], signal.SIGTERM)


def talk(r: Run) -> None:
    """Memory of a conversation after sleep, another model on the go. Projects by name are in try_open.py."""
    r.say("Клод.", "log:голос: начал", 20, 1.0)
    r.say("Я загадал слово ананас. Ответь просто: хорошо.", "log:ответ Клода: ", 30, 1.5)
    r.ctl("sleep")
    r.until("fell asleep", lambda: "сплю" in r.text(), 5)
    time.sleep(1.5)
    r.ctl("start")
    time.sleep(0.5)
    r.say("Клод, какое слово я загадал?", "log:ответ Клода: .*нанас", 30, 1.5)
    r.say("Думай быстрее.", "log:голос: начал", 10, 1.5)
    r.say("Повтори это слово ещё раз.", "log:ответ Клода: .*нанас(.|\\n)*ответ Клода: .*нанас|ответ Клода: .*нанас", 30, 1.0)


def pilot(r: Run) -> None:
    r.say("Найди письма от мамы.", "search=|open Мама", 12)
    r.say("Создай новое письмо.", "compose")
    r.shot("pill")
    r.say("Напиши Диме, что я опоздаю на десять минут, тема встреча.", "log:вопрос:", 20, 0.6)
    r.shot("ask")
    r.say("Да.", "SENT", 8)
    r.say("Сколько тут писем от банков?", "log:пилот: |голос: начал", 12, 2.5)
    r.say("Открой письмо от мамы.", "open Мама", 8, 1.0)
    r.say("Нет, от Димы.", "open Дима", 12, 1.0)


def learned() -> str:
    path = f"{STATE}/{SKILLS}/commands.toml"
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def learn(r: Run) -> None:
    """Lessons by voice: a command of one's own, corrections, a habit, the list, forgetting."""
    r.say("Запомни, когда я скажу рабочий режим, открой калькулятор и перейди на второй стол.", "log:вопрос: На «рабочий режим»", 6, 0.8)
    r.shot("learn-ask")
    r.say("Да.", "log:выучено: рабочий режим", 5, 1.2)
    r.say("Рабочий режим.", r"\| 2$", 6)
    r.say("Вернись на первый стол.", r"\| 1$")
    r.say("Закрой калькулятор.", "почта")
    r.say("Чёрный экран.", "log:решение|пилот", 8, 1.5)
    r.say("Я имел в виду, открой терминал.", "kitty", 6, 0.3)
    r.until("asked whether to remember the correction", lambda: "вопрос: Запомнить: «ч" in r.text(), 5)
    time.sleep(0.8)
    r.say("Да.", "log:выучено: ч", 5, 1.2)
    r.say("Закрой терминал.", "почта")
    r.say("Чёрный экран.", "kitty", 4)
    r.say("Да.", "log:фраза: Да", 3, 1.0)                    # nothing was asked
    print("✓" if re.search(r"фраза: Да\.?\n(?!.*решение)", r.text()) else "✗", "a lone “yes” leads to nothing")
    r.say("Не то.", "log:вопрос: Что нужно было сделать", 5, 0.8)
    r.say("Закрой терминал.", "почта", 5, 0.3)
    r.until("offered to remember this too", lambda: len(re.findall("вопрос: Запомнить: «ч", r.text())) == 2, 5)
    time.sleep(0.8)
    r.say("Нет.", "log:фраза|замолчал|сплю", 3, 0.8)
    open_mail()
    r.say("Создай новое письмо.", "compose", 5, 1.5)
    r.say("Обнови страницу.", "log:конца речи: Обновляю", 5, 1.0)
    r.say("Создай новое письмо.", "log:привычка: создай новое письмо", 5, 1.5)
    r.shot("habit")
    n = len(r.text())
    r.say("Создай новое письмо.", "log:конца речи: Создай новое письмо", 5, 1.0)
    print("✓" if "решение:" not in r.text()[n:] else "✗", "the third time goes without a model")
    r.say("Что ты выучила?", "log:голос: начал", 5, 1.0)
    r.shot("list")
    r.say("Забудь команду рабочий режим.", "log:вопрос: Забыть команду", 6, 0.8)
    r.say("Да.", "log:забыто: рабочий режим", 5, 1.0)
    print("✓" if "рабочий режим" not in learned() and "создай новое письмо" in learned() else "✗", "the command file:\n    " + learned().replace("\n", "\n    "))


def evo(r: Run) -> None:
    """Evolution mode: Claude writes a command, and it works at once."""
    r.say("Режим эволюции.", "log:режим: Эволюция", 5, 2.5)
    r.shot("evo")
    r.say("Сделай команду, которая говорит, сколько свободного места на диске.", "log:фраза:", 5, 0)
    r.until("Claude taught it", lambda: "do = [\"run " in learned(), 120)
    r.until("finished speaking", lambda: re.search(r"выучено(.|\n)*Клод: первое слово", r.text()), 60)
    time.sleep(1.0)
    r.shot("evo-done")
    r.say("Быстрый режим.", "log:быстрый режим", 5, 1.5)
    print("    " + learned().replace("\n", "\n    "))
    say = re.search(r'say = \["([^"{]+)"', learned())
    r.say((say[1] if say else "сколько места на диске").capitalize() + ".", "log:голос: начал", 8, 3.0)
    r.say("Режим эволюции.", "log:режим: Эволюция", 5, 1.5)
    r.say("Забудь команду про место на диске.", "log:фраза:", 5, 0)
    r.until("Claude forgot the command", lambda: "[[command]]" not in learned(), 60)
    r.until("finished speaking", lambda: len(re.findall("Клод: первое слово", r.text())) >= 2, 30)
    r.say("Быстрый режим.", "log:быстрый режим", 5, 1.0)
    print("history:", subprocess.run(["git", "-C", f"{STATE}/{SKILLS}", "log", "--format=%s"], capture_output=True, text=True).stdout.splitlines())


def terminal() -> dict:
    """The real Claude Code in a terminal. The model is set by a launch option: the /model command would change it for the user for good.
    Of the user's mods only effort-band is on (it keeps the effort in the session itself): mark-inbox would take their drawings."""
    settings = json.dumps({"env": {"CLAUDE_CODE_PLUGIN_DIRS": os.path.expanduser("~/.claude/mods/effort-band")}})
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    old = {w["address"] for w in hj("clients") or []}
    subprocess.Popen(["kitty", "--directory", f"{STATE}/work", "claude", "--model", "haiku", "--settings", settings], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + 25
    while time.monotonic() < end:
        new = [w for w in hj("clients") or [] if w["address"] not in old and "Claude" in w["title"]]
        if new:
            time.sleep(1.5)
            return new[0]
        time.sleep(0.1)
    raise SystemExit("Claude Code did not start in the terminal")


def heard() -> list[str]:
    """What the sessions in the terminals received."""
    out = []
    for f in sorted(glob.glob(os.path.expanduser(f"~/.claude/projects/{re.sub('[^a-zA-Z0-9]', '-', STATE + '/work')}/*.jsonl")), key=os.path.getmtime):
        if os.path.getmtime(f) > BORN:
            rows = [json.loads(ln) for ln in open(f, encoding="utf-8") if '"promptSource"' in ln]
            out += [r["message"]["content"] if isinstance(r["message"]["content"], str) else r["message"]["content"][0].get("text", "") for r in rows if r.get("type") == "user"]
    return out


def tell(r: Run, phrase: str, want: str = "Клод: первое слово", timeout: float = 30) -> None:
    """Say something to a session and wait. If some mod asks before sending, the answer is “yes”."""
    n0 = len(r.text())
    r.say(phrase, "log:фраза:", 5, 0)
    if r.wait("Отправить\\?|" + want, timeout, n0) and re.search("Отправить\\?", r.text()[n0:]):
        time.sleep(2.5)
        r.say("Да.", "log:голос: замолчал|" + want, 5, 0)
    r.until("session: " + want, lambda: bool(re.search(want, r.text()[n0:])), timeout)
    time.sleep(1.0)


def live(r: Run) -> None:
    """A conversation with a session open in a terminal."""
    from vibedive.desk import Hands
    a = terminal()
    r.say("Продолжи эту сессию.", "log:продолжаю сессию: открытую", 5, 1.5)
    Hands().type_in(a["address"], "мой черновик")
    tell(r, "Запомни слово арбуз и ответь одним словом.")
    r.until("the label with the name", lambda: (re.findall(r"подпись: (.+)", r.text()) or [""])[-1], 5)
    r.shot("live-draft", "0,0 1280x720")
    print("✓" if heard() and not any("черновик" in x for x in heard()) else "✗", "the session received:", heard())
    tell(r, "Спроси меня с вариантами, чёрный или белый.", r"он на экране\.\n")
    time.sleep(1.5)
    r.shot("live-question", "0,0 1280x720")
    r.say("Второй.", "log:Клод: первое слово", 20, 1.5)
    r.shot("live-chosen", "0,0 1280x720")


def live2(r: Run) -> None:
    """A session on another workspace, “stop”, the list of open ones."""
    a = terminal()
    r.say("Продолжи эту сессию.", "log:продолжаю сессию: открытую", 5, 1.5)
    n0 = len(r.text())
    tell(r, "Напиши рассказ на триста слов.", "голос: замолчал|Клод: первое слово", 8)
    time.sleep(1.0)
    r.say("Стоп.", "log:стоп|остановка|Клод: первое слово", 5, 1.5)
    print("    " + "\n    ".join(x for x in r.text()[n0:].splitlines() if "слух" not in x))
    r.say("Быстрый режим.", "log:быстрый режим", 5, 1.0)
    from vibedive import sessions                         # the list starts with the latest: the first must finish before the second is opened
    r.until("the first session is free", lambda: all(x.status == "idle" for x in sessions.opened() if x.cwd.startswith(STATE)), 30)
    subprocess.run(["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "2" })'], capture_output=True)
    terminal()
    r.say("Какие сессии открыты?", "log:вопрос: Какую продолжить", 5, 2.5)
    r.shot("live-list")
    r.say("Давай вторую сессию.", "log:продолжаю сессию", 6, 2.0)
    r.until("showed the window from the other workspace", lambda: (hj("activewindow") or {}).get("address") == a["address"], 3)
    print("    received:", heard())


GROUPS = {"quick": (quick, False), "fast": (fast, True), "pilot": (pilot, True), "claude": (claude, False), "misc": (misc, False), "ask": (ask, False), "talk": (talk, False),
          "learn": (learn, True), "evo": (evo, False), "live": (live, False), "live2": (live2, False)}
CFG = {"ask": 'mode = "default"\nmodel = "sonnet"\n', "talk": 'model = "haiku"\n', "evo": 'model = "sonnet"\n'}

if __name__ == "__main__":
    fn, need = GROUPS[sys.argv[1]]
    synth([m for m in re.findall(r'r\.say\("([^"]+)"', open(__file__, encoding="utf-8").read())], f"{HERE}/wav")
    fresh_browser()
    open_mail()
    r = Run(CFG.get(sys.argv[1], ""))
    try:
        if ready(r, need):
            fn(r)
            print("memory:", r.rss())
    finally:
        r.stop()
        subprocess.run([f"{HERE}/browser.sh", "stop"])
