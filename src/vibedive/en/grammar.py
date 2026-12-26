"""Commands: the words and the rules. Parsing itself is in vibedive/grammar.py."""

from __future__ import annotations

import re

from .. import sessions
from ..cmd import Cmd, M
from ..names import SEARCH, first_hit, is_browser
from . import NUM_RE as N
from . import ORD_RE as O
from . import number, sim, tokens

FILLERS = set("please well so ok hey hi um uh er erm hmm mm now just kindly quickly alright vibedive then actually maybe oh".split())
PREAMBLE = {}                                             # “could you please open…”: the request itself begins further on
for _p in ("can you", "could you", "would you", "will you", "i want you to", "i want to", "i wanna", "i need you to", "i need to", "i would like you to", "i would like to",
           "id like you to", "id like to", "i like to", "let me", "let us", "lets", "go ahead and", "you can", "you should", "you need to", "help me", "try to", "time to", "want to"):
    PREAMBLE.setdefault(_p.split()[0], []).append(_p.split())
for _v in PREAMBLE.values():
    _v.sort(key=len, reverse=True)
POLITE = {"please", "kindly"}                             # in the middle of a command: “open, please, the terminal”
TAIL_FILLERS = set("please thanks ok um uh now quickly immediately vibedive".split())
QUIT = {(*v.split(), "vibedive") for v in ("quit", "exit", "close", "stop", "shut down", "turn off", "kill", "end")}      # here the name at the end is not a form of address
TAILS = [x.split() for x in ("if you dont mind", "if you can", "right now", "right away", "real quick", "thank you", "for now", "for today", "for me", "would you", "can you", "will you")]
VERBATIM = set("type write dictate search google remind find look".split())      # the person's own words follow: nothing is dropped from them
CONNECT = {"and", "then", "after", "that", "also", "afterwards"}
THAT = "that"                                              # it does not separate commands by itself: “after that open…”, but “reload that page”
SIGHS = set("no nope oh ah oops ow damn shit wait well yes yeah right alright great good perfect nice stop cancel hello ugh hmm hm".split())
CLAUDE = {"claude", "cloud", "clawed", "clod", "claudes", "klaude", "clode", "cloude"}

# Words that can begin a new command after “and” or a comma
STARTS = set("""open launch start run go switch jump move close quit exit kill minimize maximize restore unminimize hide show press hit click tap push select choose pick
type write enter input dictate find search google look scroll swipe page make set put turn increase decrease raise lower reduce louder quieter softer brighter darker dimmer dim mute unmute
pause play resume continue stop next previous skip rewind fast forward copy paste cut delete remove erase clear undo redo save refresh reload back zoom lock take grab capture screenshot
send submit reply answer create add new download upload translate read tell explain check buy order subscribe share compare count calculate fill ask say help remind timer wait bring pull
drag change replace fix draw like mark uncheck tick pin unpin enable disable connect disconnect restart reboot shut suspend sign log join leave call watch listen volume brightness
repeat double right visit navigate return reset float focus reopen keep crank full fullscreen workspace desktop tab number numbers down up cancel forget remember learn wake give get""".split())
# Those of them that are hardly ever in the middle of a phrase: a new command begins with them even without “and”
BARE = set("open launch close minimize maximize scroll search click press type mute unmute pause".split())
SOON = {"opens": "open", "opened": "open", "opening": "open", "closes": "close", "closed": "close", "closing": "close", "clothes": "close", "scrolls": "scroll", "scrolled": "scroll",
        "scrolling": "scroll", "switched": "switch", "switches": "switch", "launches": "launch", "launched": "launch", "minimized": "minimize", "minimizes": "minimize",
        "maximized": "maximize", "maximizes": "maximize", "presses": "press", "pressed": "press", "clicks": "click", "clicked": "click", "types": "type", "typed": "type",
        "plays": "play", "played": "play", "paused": "pause", "pauses": "pause", "muted": "mute", "turned": "turn", "turns": "turn", "moved": "move", "sets": "set", "searched": "search"}
STARTS |= set(SOON)
VERBS = ["open", "close", "launch", "minimize", "maximize", "switch", "scroll", "restore", "reload", "refresh", "next", "previous", "resume"]
AND, ASK, LINKS, NOT, DROP = "and", {"ask", "tell"}, {"and", "then", "also"}, {"not", "dont", "never"}, {"to"}
INSIDE = set("and to the a an not dont never that on in of for from my your this how or with can you i we it is be as at by into click press".split())      # a verb after these is a part of the phrase
OPTION = "(?:option|number|variant|choice|item)"
# “let's go with the second one” is the second and not the first
CHOICE_JUNK = re.compile(r"^(?:(?:lets|i|ill|id|we|want|would|like|prefer|take|choose|pick|go|with|use|say|maybe|probably|please|um|uh|the|just) )+(?=\S)|(?<!number)(?<!option)(?<!variant)(?<!choice) one$")
AFTER_TEXT = {"key", "send", "tab", "click", "win", "ws"}      # what usually follows “type …”

YES = set("yes yeah yep yup yea aye sure ok confirm confirmed affirmative absolutely definitely certainly correct allow approve approved proceed agreed exactly".split())
NO = set("no nope nah not dont never cancel stop deny denied reject decline refuse negative wait".split())
YES_SAID = re.compile(r"(?:do it|do that|go ahead|go for it|send it|delete it|of course|why not|please do|you (?:can|may)|sounds good|thats right|right|fine|all right|alright|by all means)(?: (?:please|now|then|thanks|thank you))*")
NO_SAID = re.compile(r"(?:hold on|leave it|forget it|never ?mind|not now|skip it|absolutely not|definitely not|of course not|better not|no way)(?: .*)?")
# An unfinished phrase: a conjunction, a preposition, an article or a verb without its object at the end
HANG = set("and but or that to the a an at with from for of about into then after if when because so my your open write find search press click type set play turn move go in on is are".split())

LETTERS = {"ay": "a", "bee": "b", "be": "b", "see": "c", "sea": "c", "dee": "d", "ee": "e", "eff": "f", "ef": "f", "gee": "g", "aitch": "h", "eye": "i", "jay": "j", "kay": "k", "el": "l", "ell": "l",
           "em": "m", "en": "n", "oh": "o", "pee": "p", "pea": "p", "queue": "q", "cue": "q", "are": "r", "ar": "r", "ess": "s", "tea": "t", "tee": "t", "you": "u", "vee": "v", "we": "v",
           "double you": "w", "ex": "x", "why": "y", "zee": "z", "zed": "z"}
KEYS = {"enter": "Return", "return": "Return", "escape": "Escape", "tab": "Tab", "space": "space", "space bar": "space", "spacebar": "space", "backspace": "BackSpace", "back space": "BackSpace",
        "delete": "Delete", "home": "Home", "end": "End", "page up": "Prior", "page down": "Next", "plus": "plus", "minus": "minus", "insert": "Insert",
        **{f"{a}{d}{b}": k for d, k in (("up", "Up"), ("down", "Down"), ("left", "Left"), ("right", "Right")) for a, b in (("", ""), ("arrow ", ""), ("", " arrow"))},
        "print screen": "Print", "printscreen": "Print"}
MODS = {"control": "ctrl", "alt": "alt", "option": "alt", "shift": "shift", "super": "logo", "windows": "logo", "win": "logo", "meta": "logo", "command": "logo"}
SITE = "|".join(v[0] for v in SEARCH.values())
# “type in the search Alikhan”, “find Alikhan here” are about what is on the screen: the pilot looks for the field or the list
FIELD = r"(?:(?:\w+ )?(?:field|box|bar|form|input)|search|chat)"
HERE = (r"(?:here|in (?:(?:the|this|my|our|that) )?(?:(?:search )?(?:box|bar|field)|search|chats?|conversations?|messages|contacts|list|inbox|e?mails?|page|file|folder|document|window)"
        r"|on (?:(?:the|this) )?(?:page|screen|tab))")

THE = r"(?:(?:the|this|that|these|my|our|a|an|o|current|active|whole|entire) )*"
GO = r"(?:go|switch|jump|change|get|take me|bring me|open|show|show me|return|head|move)(?: back)?(?: over)?(?: to)?"
WS = r"(?:workspaces?|desktops?|virtual desktops?)"
ON_DESK = rf"(?:on|in|at) (?:(?:a|an|the) )?(?:(?P<new>new|empty|blank|separate|fresh|another|clean) {WS}|(?P<o>{O}) {WS}|{WS} (?:number )?(?P<wn>{N}))"      # “… on a new workspace”
CLICK = r"(?:click|press|tap|hit|push|select|choose|pick)"
OPEN, CLOSE = r"(?:open|launch|start|run|load)", r"(?:close|quit|kill|exit)"
OPENS = r"(?:open(?: up)?|launch|start(?: up)?|run|load|show(?: me)?|bring up|pull up|go to|visit|navigate to|take me to|fire up|turn on|get me)"
_OUT = r"(?:speakers?|headphones|music|song|video|sound|audio|system|media|laptop|computer|pc)"
VOL = rf"(?:your )?(?:(?:{_OUT} )?volume(?: (?:on|of|from|for|in) {THE}{_OUT})?|sound|music|audio|speakers?)"      # “the volume on my speakers”, “speaker volume”
SND = r"(?:volume|sounds?|audio|speakers?)"
HEAR = r"(?:cant|can not|cannot|can (?:barely|hardly)|(?:barely|hardly)(?: can)?) hear (?:you|it|this|that|anything|the (?:music|song|video|sound))(?: (?:well|very well|at all|right now))*"
TOO = r"(?:(?:its|it is|this is|thats|that is|youre|you are|{THE}{VOL} is) )?(?:(?:way|much|just|still|a bit|a little) )*too".replace("{THE}", THE).replace("{VOL}", VOL)
MED = r"(?:video|music|song|playback|track|movie|podcast|film|player|audio|clip|episode)"
BIT = r"(?:(?:a|little|bit|lot|much|slightly|way|some|tad|even|just|more) )*"
PCT = r"(?: percent| %| points)?"
MORE = rf"(?P<y>(?: (?:a|little|bit|lot|slightly|more|much|tad|by|another))*)(?: (?P<n>{N}){PCT})?"      # “… a little”, “… by 20 percent”
LEVEL = rf"(?:(?P<n>{N}){PCT}|(?P<x>max|maximum|full|half|min|minimum))"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?)"
DUR = rf"(?:half (?:an |a )?(?:hour|minute)|(?:an?|{N}|a couple(?: of)?|a few)(?: and a half)? {_UNIT}(?: and a half| and a quarter|(?: and)? {N} {_UNIT})*)"
WHEN = (r"(?:(?:when(?:ever)?|if|once|(?:every|each|any) ?time(?: that)?|as soon as) i (?:say|tell you|ask you|ask|said|give you)(?: (?:you|the|a|word|words|phrase|command|for))*"
        r"|(?:on|by|for) (?:the )?(?:words?|phrase|command))")
GLUE = set("then you should must have need to please do it means that just will would i want lets".split())
INNER = {"to", "then", "it", "do"}                        # these also occur inside the job and not only between the phrase and the job
UNSURE = r"(?:that|which|where|what|how|with the|first|second|third|last|previous|other|one|i|we)\b"      # “the site I visited yesterday” is for the model

# ── Claude Code sessions: “continue this session”, “go back to the session about stickers” ──
_SESS = r"(?:[sc]essions?|sesh)"
_CL = r"(?:claude(?: code)? )?"
_CODE = r"(?:(?: with| of| in)?(?: claude)(?: code)?)?"
_CHAT = r"(?:conversation|chat|dialogu?e?|discussion|talk)"            # may also be about people: without “this” or “last” they do not count
_WANT = r"(?:(?:i|we|want|wanna|would|like|id|to|lets|let|us|me|can|could|you|please|now|need|gonna|again|ok|hey) )*"
KEEP = r"(?:continue|resume|return|go back|get back|come back|reconnect|connect|attach|join|switch|carry on|keep going|pick up|keep working|keep talking)"
_GO = rf"(?:{KEEP}|go|open(?: up)?|show(?: me)?|choose|pick|take|enter|work|talk|speak|chat)"
_IN = r"(?:(?:back|up|over|working|talking|speaking|chatting) )*(?:(?:to|with|in|into|on|at|from) )?"
_THIS = r"(?:(?:this|that|the|my|our|current|open|opened|same|very|particular|specific|running|one) )+"
_PLACE = (r"(?:(?:on|in) (?:(?:the|my|this|that|current) )*(?:screen|display|monitor|desktop|workspace|terminal|window)|in front of (?:me|you|us)|(?:right |over )?(?:here|there)|right now"
          r"|opened|open|running|now)")
_HERE = rf"(?: (?:(?:that|which|thats|whats|its|is|are|i|you|we|have|has|see|can|currently|already|just|right|the|one) )*{_PLACE}(?: {_PLACE})*)"
_END = r"(?: (?:by voice|out loud|aloud|with me|working|please|now))*"
SESSIONS = [(do, re.compile(p)) for do, p in (
    ("list", rf"(?:what|which|how many)(?: (?:other|open|active|claude|code))* {_SESS}{_CODE}(?: (?:do|i|we|have|are|is|there|open|opened|running|active|now|right now|can|continue|currently))*"),
    ("list", rf"(?:(?:show|list|name|give|choose|pick|select|see)(?: (?:me|all|my|the|a|open|active|list|of))* {_CL}|(?:the )?list of (?:the |my )?{_CL}){_SESS}{_CODE}"),
    ("last", rf"{_WANT}{_GO} {_IN}(?:{_THIS})?(?:last|previous|latest|recent|most recent|yesterdays|earlier) {_CL}(?:(?P<s>{_SESS})|{_CHAT}){_CODE}{_END}"),
    ("other", rf"{_WANT}(?:{_GO} {_IN})?(?:the |an? )?(?:another|other|different|next) {_CL}{_SESS}{_CODE}"),
    ("screen", rf"{_WANT}{_GO} {_IN}(?:{_THIS})?(?P<l>left|right|top|bottom|upper|lower) {_CL}{_SESS}{_CODE}{_END}"),
    ("screen", rf"{_WANT}{_GO} {_IN}(?:{_THIS})?{_CL}{_SESS}{_CODE}(?: that is| thats| which is)? (?:on|at|to) the (?P<l>left|right|top|bottom){_END}"),
    ("screen", rf"{_WANT}{_GO} {_IN}{_THIS}{_CL}{_SESS}{_CODE}(?:{_HERE})?{_END}"),
    ("screen", rf"{_WANT}{_GO} {_IN}(?:{_THIS}claude(?: code)?(?:{_HERE})?|claude(?: code)?{_HERE}){_END}"),
    # “open the terminal” is an app, “continue in the terminal” means moving the conversation there (talk.TERMINAL)
    ("screen", rf"{_WANT}{_GO} {_IN}(?:the |my |our )?(?:this|that|current|same|very|particular|specific|running) terminal(?:{_HERE})?{_END}"),
    ("screen", rf"{_WANT}{KEEP} {_IN}(?:(?:this|that|our|the current) {_CHAT}{_CODE}(?:{_HERE})?|(?:the )?{_CHAT}{_CODE}{_HERE}){_END}"),
    ("called", rf"{_WANT}(?:continue|resume|carry on|keep going|pick up)(?: (?:with )?(?:this|that|it|everything|what))?(?! in (?:the |my |a )?terminal$)(?:{_HERE})?"),
    ("tell", rf"(?:tell|ask|write|message|answer|reply|say)(?: to)? (?:{_THIS}(?:{_CL}{_SESS}|claude(?: code)?)(?:{_HERE})?|claude(?: code)?{_HERE})(?: (?:to|that))?(?: (?:it|he|she) (?:should|must|needs to))? (?P<t>.+)"),
    ("named", rf"{_WANT}(?P<v>{_GO}) {_IN}(?:{_THIS})?{_CL}{_SESS}{_CODE} (?P<x>(?:about|on|called|named|titled|where|with|for|from|in|that|which) .+)"),
    ("named", rf"{_WANT}(?P<v>{_GO}) {_IN}(?:the|my|our) (?P<x>(?!new|fresh|clean)\S+(?: \S+){{0,5}}?) {_CL}{_SESS}{_CODE}{_END}"),
    ("named", rf"{_WANT}(?P<v>{KEEP}) {_IN}(?:{_THIS})?{_CHAT}{_CODE} (?P<x>(?:about|on|where|called|named|titled) .+)"),
    ("named", rf"{_WANT}(?P<v>{KEEP}) {_IN}(?:{_THIS})?(?P<p>project) (?P<x>.+)"),
    ("named", rf"{_WANT}(?P<v>{KEEP}) {_IN}(?:{_THIS})?(?P<x>.+?) (?P<p>project)"),
    ("named", rf"{_WANT}(?P<v>(?:continue|resume|keep) working|carry on working|continue work) on (?P<x>.+)"),
    ("called named", rf"{_WANT}(?P<v>{KEEP}) {_IN}(?P<x>about .+)"),
    ("named", rf"{_WANT}(?P<v>{_GO}) {_IN}(?:{_THIS})?{_CL}{_SESS}{_CODE} (?P<x>.+)"),                      # “open the session double click on a file name”
)]


def side(w: str) -> str:
    return {"upper": "top", "lower": "bottom"}.get(w, w)


# ── projects: “open the vibedive project”, “new session in dev” ──
_NEWS = rf"(?:new|fresh|clean) {_CL}{_SESS}{_CODE}"
_BEGIN = r"(?:open(?: up)?|launch|start(?: up)?|run|load|go to|switch to|begin|pick|choose|take|work on|lets work on|get to work on)"
_CLOD = r"(?:(?:and|now|here|there|ok) )*(?:(?:claude|cloud|clod|clawed) )?"      # a call that recognition may have distorted
_OF = r"(?:(?:in|on|for|of|with|at|inside|the|my|our|this) )*"
PROJECTS = [(do, re.compile(p)) for do, p in (
    ("new", rf"{_CLOD}{_WANT}(?:(?P<v>{_BEGIN}|create|make) )?(?:me )?(?:a |the )?{_NEWS} {_OF}(?P<p>project|folder) (?P<x>.+)"),
    ("new", rf"{_CLOD}{_WANT}(?:(?P<v>{_BEGIN}|create|make) )?(?:me )?(?:a |the )?{_NEWS} {_OF}(?P<x>.+?) (?P<p>project|folder)"),
    ("new", rf"{_CLOD}{_WANT}(?:(?P<v>{_BEGIN}|create|make) )?(?:me )?(?:a |the )?{_NEWS} {_OF}(?P<x>.+)"),
    ("new", rf"{_CLOD}{_WANT}(?P<v>{_BEGIN}) {_OF}(?P<x>.+?)(?: (?P<p>project))? (?:in|with|as) (?:a |the )?{_NEWS}"),
    ("latest", rf"{_CLOD}{_WANT}(?:{_BEGIN}|{KEEP}) {_IN}(?:{_THIS})?(?:last|latest|previous|recent|most recent) {_CL}{_SESS}{_CODE} {_OF}(?P<x>.+?) (?P<p>project)"),
    ("latest", rf"{_CLOD}{_WANT}(?:{_BEGIN}|{KEEP}) {_IN}(?:{_THIS})?(?:last|latest|previous|recent|most recent) {_CL}{_SESS}{_CODE} {_OF}(?P<p>project )?(?P<x>.+)"),
    ("open", rf"{_CLOD}{_WANT}(?P<v>{_BEGIN}) {_OF}(?P<p>project)(?: called| named| about)? (?P<x>.+)"),
    ("open", rf"{_CLOD}{_WANT}(?P<v>{_BEGIN}) {_OF}(?P<x>.+?) (?P<p>project)"),
    ("name", rf"{_CLOD}{_WANT}(?P<p>project) (?P<x>.+)"),
    ("name", rf"{_CLOD}{_WANT}(?:the |my )?(?P<x>.+?) (?P<p>project)"),
    ("name", rf"{_WANT}(?:(?P<v>{_BEGIN}) {_OF})?(?P<x>.+)"),
)]
ITS_SESSION = re.compile(rf"(?:the )?{_CL}{_SESS}{_CODE} (.+)")
IN_SESSION = re.compile(rf"(?P<x>.+?) (?:project )?(?:and )?(?:the )?{_CL}{_SESS}{_CODE} (?P<y>.+)")      # “project dev, session about nectarlink”
IN_PROJECT = re.compile(r"(?P<y>.+) (?:in|from|of) (?=.*\bproject\b)(?:the |my )?(?:project )?(?P<x>.+?)(?: project)?")
AS_NEW = re.compile(rf"(?:(?:in|with|and|as) )?(?:a |the )?(?:{_NEWS}|(?:new )?(?:terminal|window))(?: please)?")
TAIL_NEW = re.compile(r"(?: in (?:a |the )?(?:new )?(?:terminal|window)| (?:please|and))+$")

# these words go on describing the session and do not begin a request to it
DESCRIBE = re.compile(r"(?:that|which|where|who|about|on|with|in|of|from|for|left|right|top|bottom|called|named|titled|by|at|the|a)")
DO_MORE = set("tell ask let fix finish give start continue find now do make run check explain add update write implement refactor test commit push deploy build review summarize improve use try see".split())


def seconds(text: str) -> int:
    """“an hour and a half” → 5400, “1 hour 20 minutes” → 4800, “a couple of minutes” → 120."""
    size = lambda u: 3600 if u.startswith("h") else 60 if u.startswith("m") else 1      # noqa: E731
    if m := re.fullmatch(r"half (?:an |a )?(hour|minute)", text):
        return size(m[1]) // 2
    total = last = 0
    for m in re.finditer(rf"(?P<n>{N}|an?|a couple(?: of)?|a few)?(?P<h> and a half)? ?(?P<u>{_UNIT})|and a (?P<part>half|quarter)", text):
        if m["part"]:
            total += last / (2 if m["part"] == "half" else 4)
            continue
        n = (m["n"] or "a").removesuffix(" of")
        n = {"a": 1, "an": 1, "a couple": 2, "a few": 3}.get(n) or number(n) or 1
        last = size(m["u"])
        total += (n + (0.5 if m["h"] else 0)) * last
    return int(total)


def bare(label: str) -> str:
    """“the send button” → send: what the person called the button, without articles and the word “button”."""
    x = re.sub(r"^(?:(?:on|the|a|an|this|that|my) )+(?=\S)", "", label.strip(), flags=re.I)
    x = re.sub(r"^(?:button|link|icon|checkbox|field|option|menu item|item|tab|section)(?: called| named| labeled| labelled| that says)? (?=\S)", "", x, flags=re.I)
    return re.sub(r"(?<=\S) (?:button|link|icon|check ?box|field|option|menu item|section|box)$", "", x, flags=re.I).strip(" \"“”'")


class Rules:
    # ── rules ──────────────────────────────────────────────────────────────
    def _build(self) -> None:
        r = self._r
        C = Cmd

        # controlling the assistant itself
        r(r"(?:(?:ok|no|claude|oh|just) )?(?:stop|cancel|enough|abort|halt|freeze|never ?mind|hold on|wait)(?: (?:it|that|this|everything|stop|enough|cancel|now|a (?:second|minute|moment)))*|thats enough|forget it",
          lambda m: C("ctl", {"do": "stop"}, "Stopped", early=False))
        r(r"(?:(?:be|keep|stay) )?quiet|shut up|hush|silence|stop (?:talking|speaking|reading)|dont (?:talk|speak)", lambda m: C("ctl", {"do": "hush"}, "Quiet", early=False))
        r(r"(?:stop listening|dont listen|go to sleep|sleep|rest|good ?bye|bye(?: bye)?|see you(?: later)?|good ?night|(?:thats|that is|that will be) (?:all|it)|(?:were|we are|im|i am) (?:all )?done"
          r"|(?:turn|switch) off (?:the |your )?mic(?:rophone)?|(?:turn|switch) (?:the |your )?mic(?:rophone)? off|mute (?:the |your )?mic(?:rophone)?)", lambda m: C("ctl", {"do": "sleep"}, "Going to sleep", early=False))
        r(r"(?:quit|exit|close|stop|shut down|turn off|kill|end) (?:vibedive|yourself)|(?:shut|turn) (?:yourself|vibedive) (?:down|off)", lambda m: C("ctl", {"do": "quit"}, "Shutting down", early=False))
        r(r"(?:fast|normal|regular|quick|command) mode|exit"
          r"|(?:exit|leave|quit|close|end|stop|finish|turn off|switch off|disconnect(?: from)?|get out of|hang up(?: on)?|bye|good ?bye|thanks|thank you|enough|(?:im )?done with|(?:stop|finish) talking (?:to|with))(?: the| this| my)?(?: (?:conversation|chat|session|talk) with)? claude(?: mode)?"
          r"|claude (?:bye|good ?bye|exit|quit|thanks|thank you|thats all|thats enough|enough|leave|disconnect|done|were done)(?: bye| good ?bye| for now)?"
          rf"|(?:end|finish|stop|close|exit|leave) (?:the |this |our )?{_CHAT}(?: with claude)?"
          r"|(?:exit|leave|quit|close|end|stop|finish|turn off|cancel) (?:the )?(?:evolution|learning|teaching|training)(?: mode)?|(?:evolution|learning|teaching|training)(?: mode)?(?: is)? (?:done|over|finished|complete|completed|off)"
          r"|(?:go |switch |get )?back to (?:the )?(?:fast|normal|regular|command) mode",
          lambda m: C("ctl", {"do": "fast"}, "Quick mode", early=False))
        r(rf"(?:leave|exit|quit|disconnect|detach|close|end|finish|get out)(?: from| of| with)?(?: (?:the|this|that|our|current))* {_CL}{_SESS}{_CODE}", lambda m: C("ctl", {"do": "leave"}, "Quick mode", early=False))
        r(r"claude mode|(?:turn on|enable|open|start|launch|call|get|bring up|switch to|go to|enter|activate|connect(?: me)? (?:to|with))(?: the)? claude(?: mode)?|(?:talk|speak|chat) (?:to|with) claude"
          r"|(?:hello |hi |hey )?claude(?: (?:are )?(?:you (?:there|here)|hello|hi|hey))?", lambda m: C("ctl", {"do": "claude"}, "Claude is listening", early=False))
        r(r"repeat(?: (?:that|it|yourself|(?:the )?(?:last )?answer|what you (?:just )?said))?|say (?:that|it) again|what did you (?:just )?say|(?:sorry )?i (?:didnt|did not|couldnt) (?:hear|catch|get)(?: (?:that|you|it))?|pardon(?: me)?|come again|what was that",
          lambda m: C("ctl", {"do": "resay"}, "Repeating", early=False))
        r(r"(?:(?:do|try) (?:it|that|this) )?(?:again|once more|one more time)|repeat (?:the )?(?:last )?(?:command|action)|same again", lambda m: C("ctl", {"do": "again"}, "Once more", early=False))
        r(r"what can (?:you do|i say)|help(?: me)?|(?:show(?: me)? |open )?(?:the )?help|what are your commands|what do you do|(?:what|which) commands are there|show commands", lambda m: C("ctl", {"do": "help"}, "Help", early=False))
        r(r"(?:show|display|turn on|enable|give me|put|add)(?: me)?(?: (?:the|on))* (?:numbers|labels|hints|marks|tags)(?: (?:on|for|over) (?:the )?(?:screen|buttons|everything|elements))?|number (?:the |all )*(?:buttons|elements|everything|links)|numbers(?: on)?",
          lambda m: C("ctl", {"do": "numbers"}, "Numbers on screen"))
        r(r"(?:hide|remove|clear|turn off|disable)(?: the)? (?:numbers|labels|hints|marks|tags)|numbers off", lambda m: C("ctl", {"do": "unnumbers"}, "Numbers hidden"))
        r(rf"(?:(?:{CLICK}|open|go to|take)(?: on)? )?(?:the )?number (?P<n>{N})", lambda m: C("pick", {"n": int(m.num())}, f"Number {int(m.num())}", early=False))

        # workspaces
        r(rf"(?:{GO} )?{THE}(?:{WS}|screen|space) (?:number )?(?P<n>{N})|(?:{GO} )?{THE}(?P<o>{O}) {WS}", self._ws)
        r(rf"(?:{GO} )?{THE}(?P<d>next|right|other|previous|prev|left|new|empty|blank|fresh) {WS}|(?:{GO} )?{THE}{WS} (?:on|to) the (?P<e>left|right)|(?:create|make|add) {THE}(?P<d2>new|empty|blank|fresh) {WS}", self._ws_rel)
        r(rf"(?:move|send|take|put|shift|throw|bring)(?: (?:it|this|that|{THE}window)) (?:to|on|onto|into|in) {THE}(?:{WS} (?:number )?(?P<n>{N})|(?P<o>{O}) {WS}|(?P<x>new|empty|next|previous) {WS})", self._win_move)
        r(rf"(?:move|send|take|put|shift|throw|bring|drag|pull|get) (?P<app>.+?) (?:(?P<here>(?:over )?here|to me|(?:over )?(?:to|on|onto) (?:this|the current|my) {WS})"
          rf"|(?:to|on|onto|into|in) {THE}(?:{WS} (?:number )?(?P<n>{N})|(?P<o>{O}) {WS}|(?P<x>new|empty|next|previous) {WS}))", self._win_move)

        # windows
        r(rf"(?:close|quit|kill|exit|shut)(?: down)? (?:{THE}(?:window|app|application|program)|it|this|that)", lambda m: C("win", {"do": "close"}, "Closing the window", early=False))
        r(rf"(?:(?:open|create|make|start|launch|give me|add|get)(?: up)?(?: me)? )?(?:a |one )?(?:new|another|one more|second)(?: (?P<x>(?!full|private|incognito)\S+(?: \S+)??))? window(?: (?:of|for|in|with) (?P<x2>\S+(?: \S+)??))?(?: {ON_DESK})?", self._window)
        r(rf"minimize(?: (?:it|this|that|everything|{THE}(?:window|app|application|program)))?|hide (?:it|this|{THE}(?:window|app|application|program))", lambda m: C("win", {"do": "minimize"}, "Minimizing"))
        r(rf"(?:restore|unminimize|un ?hide)(?: (?:it|{THE}(?:(?:last|minimized|hidden) )*window))?|(?:bring back|get back|show) {THE}(?:(?:last|minimized|hidden) )*window|bring (?:it|{THE}window) back", lambda m: C("win", {"do": "restore"}, "Restoring the window"))
        r(rf"(?:(?:make|put|play|open|show|expand) )?{THE}(?:video|movie|clip|film)(?: (?:to|in|on))? full ?screen|full ?screen {THE}(?:video|movie|clip|film)", lambda m: C("key", {"keys": ["f"]}, "Full-screen video"))
        r(rf"(?:(?:make|put|set|turn|open|show|go|enter|switch|expand|toggle)(?: (?:it|this|that|{THE}(?:window|browser|app|program)))?(?: (?:to|in|into|on))? )?(?:the )?full ?screen(?: mode)?(?: (?:it|this|{THE}window))?"
          rf"|maximize(?: (?:it|this|that|{THE}(?:window|app|browser|program)))?|(?:expand|enlarge) (?:it|{THE}window)|make (?:it|{THE}window) (?:bigger|larger)", lambda m: C("win", {"do": "fullscreen"}, "Full screen"))
        r(rf"(?:exit|leave|quit|close|stop|turn off|disable|get out of|end|cancel)(?: from)? {THE}full ?screen(?: mode)?|(?:make )?(?:it|{THE}window) (?:normal|smaller)|unmaximize(?: (?:it|{THE}window))?|(?:normal|regular) window",
          lambda m: C("win", {"do": "unfullscreen"}, "Normal window"))
        r(rf"(?:make |set |turn )?{THE}(?:(?:window|it) )?(?:float|floating)(?: window)?|float (?:it|this|{THE}window)|(?:un)?pin {THE}window", lambda m: C("win", {"do": "float"}, "Floating window"))
        r(rf"(?:{GO} )?{THE}(?P<d>next|other|previous|prev|last) window|switch windows?", lambda m: C("win", {"do": "prev" if m.g("d") in ("previous", "prev", "last") else "next"}, "Another window"))
        r(rf"(?:(?:{GO}|focus(?: on)?|select|activate) )?{THE}(?:window (?:(?:on|to|at) )?(?:the )?(?P<d>left|right|top|bottom|above|below)|(?P<d2>left|right|top|bottom|upper|lower) window)|focus (?P<d3>left|right|up|down)", self._win_dir)

        # tabs and pages
        r(r"(?:(?:open|create|make|add|start|give me)(?: up)?(?: me)? )?(?:a |an )?(?:new|another|empty|blank|one more|fresh) tab", lambda m: C("tab", {"do": "new"}, "New tab"))
        r(rf"(?:close|kill|shut|quit)(?: down)? (?:{THE}(?:last )?tab|(?:the )?(?:last )?(?P<n>{N}) tabs)", lambda m: C("tab", {"do": "close", "n": int(m.num() or 1)}, "Closing the tab", early=False))
        r(rf"(?:reopen|restore|bring back|recover|get back|undo clos(?:e|ing)) {THE}(?:(?:last|recently|just|closed) )*tab(?: back| again)?|open {THE}(?:(?:last|recently|just) )*closed tab(?: again)?|bring {THE}tab back", lambda m: C("tab", {"do": "reopen"}, "Reopening the tab"))
        r(rf"(?:{GO} )?{THE}(?P<d>next|right|other|previous|prev|left) tab|(?:{GO} )?{THE}tab (?:on|to) the (?P<e>left|right)|switch tabs?", lambda m: C("tab", {"do": "prev" if (m.g("d") or m.g("e")) in ("previous", "prev", "left") else "next"}, "Another tab"))
        r(rf"(?:{GO} )?{THE}(?P<o>{O}) tab|(?:{GO} )?{THE}tab (?:number )?(?P<n>{N})", lambda m: C("tab", {"do": "n", "n": int(m.num("o") or m.num("n") or 1)}, "Last tab" if m.num("o") == -1 else f"Tab {int(m.num('o') or m.num('n') or 1)}"))
        r(rf"(?:refresh|reload)(?: (?:it|this|that|{THE}(?:page|tab|site|website)))?|update {THE}page", lambda m: C("tab", {"do": "reload"}, "Refreshing"))
        r(r"(?:(?:go|take me|move|step|get|navigate) )?back(?: (?:a|one) (?:page|step))?(?: to the (?:previous|last) page)?|(?:go to |open )?(?:the )?previous page", lambda m: C("tab", {"do": "back"}, "Back"))
        r(r"(?:(?:go|move|step|navigate) )?forward(?: (?:a|one) (?:page|step))?", lambda m: C("tab", {"do": "forward"}, "Forward"))
        r(rf"(?:(?:{GO}|focus(?: on)?|{CLICK}(?: on)?) )?{THE}(?:address|url|location) bar", lambda m: C("tab", {"do": "addr"}, "Address bar"))
        r(rf"(?:find|search|look)(?: for)?(?: (?:the )?(?:word|text|phrase))? (?P<q>.+?) (?:on|in|within) (?:the |this )?(?:current )?page|(?:find|search|look)(?: (?:on|in))? (?:the |this )?(?:current )?page(?: for(?: (?:the )?(?:word|text|phrase))?)?(?: (?P<q2>.+))?",
          lambda m: C("find", {"q": m.raw("q") if m.g("q") else m.raw("q2") if m.g("q2") else ""}, "Searching the page", closed=False))
        r(rf"zoom in|(?:make|set) {THE}(?:text|font|page|letters) (?:bigger|larger)|(?:bigger|larger) (?:text|font|letters)|(?:increase|enlarge) {THE}(?:text|font|zoom|scale|page)(?: size)?|(?:text|font) (?:bigger|larger)", lambda m: C("key", {"keys": ["ctrl", "plus"]}, "Zooming in"))
        r(rf"zoom out|(?:make|set) {THE}(?:text|font|page|letters) smaller|smaller (?:text|font|letters)|(?:decrease|reduce) {THE}(?:text|font|zoom|scale|page)(?: size)?|(?:text|font) smaller", lambda m: C("key", {"keys": ["ctrl", "minus"]}, "Zooming out"))
        r(rf"(?:reset|normal|default|original|actual) {THE}(?:zoom|scale|size)(?: level)?|reset zoom", lambda m: C("key", {"keys": ["ctrl", "0"]}, "Normal zoom"))

        # scrolling
        r(r"(?:(?:scroll|go|jump|move|get|take me|swipe)(?: back)?(?: (?:up|down|all the way|right))* )?(?:to )?(?:the )?(?:very )?(?P<e>top|bottom|beginning|start|end)(?: of (?:the |this )?(?:page|list|screen|document|website|site|chat))?|(?:(?:scroll|go) )?all the way (?P<e2>up|down)", self._edge)
        r(r"(?:(?:keep|continue) scrolling|scroll|swipe|go|page)(?: (?:the|this) (?:page|screen|list))?(?P<x>(?: (?:a|the|little|bit|lot|just|more|further|some|far|much|slightly|again|page))*)(?: (?P<d>down|up|left|right|lower|higher))?(?P<y>(?: (?:a|little|bit|lot|just|more|further|some|far|much|slightly|again|page))*)", self._scroll)
        r(r"(?P<x>(?:(?:a|little|bit|lot|just|more|further|slightly|much) )*)(?P<d>down|up|lower|higher)(?P<y>(?: (?:a|little|bit|lot|more|further|slightly))*)", self._scroll)

        # volume, music, brightness
        r(rf"(?:(?:(?:make|turn|get|play) (?:(?:it|this|{THE}{VOL}) )?)?{BIT}louder|(?:turn|crank|pump|bring) up(?: {THE}{VOL})?|(?:turn|crank|pump|bring|put) (?:it|this|{THE}{VOL}) up|(?:increase|raise|boost|up) {THE}{VOL}(?: level)?|{THE}{VOL} (?:up|increase)|more volume|(?:speak|talk) {BIT}(?:up|louder|loudly)|(?:i )?{HEAR}|{TOO} quiet){MORE}", lambda m: self._vol(m, 1))
        r(rf"(?:(?:(?:make|turn|get|play) (?:(?:it|this|{THE}{VOL}) )?)?{BIT}(?:quieter|softer)|(?:turn|bring|keep) down(?: {THE}{VOL})?|(?:turn|bring|put|keep) (?:it|this|{THE}{VOL}) down|(?:decrease|reduce|lower|drop|cut down) {THE}{VOL}(?: level)?|{THE}{VOL} (?:down|decrease)|less volume|(?:speak|talk) {BIT}(?:quieter|softer|quietly|softly)|{TOO} loud){MORE}", lambda m: self._vol(m, -1))
        r(rf"(?:(?:set|put|turn|make|change|bring|lower|raise|increase|decrease|reduce) (?:(?:up|down) )?)?{THE}{VOL}(?: level)?(?: (?:up|down))?(?: (?:to|at|on))?(?: the)? {LEVEL}|(?P<x2>max|maximum|full|half|minimum) volume|(?:turn|crank|bring|put) (?:it|{THE}{VOL}) all the way (?P<x3>up|down)", lambda m: C("vol", {"set": self._level(m)}, f"Volume {self._level(m)}%"))
        r(rf"mute(?: (?:it|this|that|{THE}(?:{VOL}|video|tab|computer|laptop)))?|(?:turn off|switch off|shut off|shut down|cut|kill|silence) {THE}{SND}|(?:turn|switch) {THE}{SND} off|(?:set|put|switch|turn) (?:it|{THE}{VOL}) (?:to|on) (?:mute|silent)|{SND} off|no sound", lambda m: C("vol", {"mute": True}, "Sound off"))
        r(rf"un ?mute(?: (?:it|this|that|{THE}(?:{VOL}|video|tab|computer|laptop)))?|(?:turn|switch) (?:back )?on {THE}{SND}|(?:turn|switch) {THE}{SND} (?:back )?on|{SND} on", lambda m: C("vol", {"mute": False}, "Sound on"))
        r(rf"pause(?: (?:it|this|that|{THE}{MED}))?|(?:stop|turn off|switch off|kill|shut off) {THE}{MED}|(?:stop|quit) playing(?: {THE}{MED})?|turn {THE}{MED} off|put (?:it|{THE}{MED}) on pause", lambda m: C("media", {"do": "pause"}, "Paused"))
        r(rf"(?:play|resume|unpause|continue(?: playing)?|keep playing|start playing)(?: (?:it|this|that|{THE}{MED}))?(?: again)?|turn on {THE}music|turn {THE}music (?:back )?on", lambda m: C("media", {"do": "play"}, "Playing"))
        r(rf"(?P<f>fast forward|(?:skip|jump|go) (?:ahead|forward)|forward|skip|jump)(?: (?:it|{THE}{MED}))?(?: by)?(?: (?P<n1>{DUR}))?(?: (?:ahead|forward))?|(?P<b>rewind|(?:skip|jump|go) back(?:wards?)?)(?: (?:it|{THE}{MED}))?(?: by)?(?: (?P<n2>{DUR}))?(?: back)?", self._seek)
        r(rf"(?:(?:play|skip to|go to|switch to|put on) )?{THE}(?P<d>next|previous|prev|last|another|different|other) (?:track|song|music|tune|video|clip|episode)|(?:play )?(?:the )?next one|play next|skip(?: (?:it|this|that|{THE}(?:track|song|video|clip|episode|one)))?",
          lambda m: C("media", {"do": "prev" if m.g("d") in ("previous", "prev", "last") else "next"}, "Previous track" if m.g("d") in ("previous", "prev", "last") else "Next track"))
        r(rf"(?:(?:(?:make|turn|get) (?:(?:it|{THE}(?:screen|display)) )?)?{BIT}brighter|(?:turn|crank|bring) up {THE}(?:screen )?brightness|(?:turn|bring|put) {THE}(?:screen )?brightness up|(?:increase|raise|boost) {THE}(?:screen )?brightness|{THE}(?:screen )?brightness up){MORE}", lambda m: self._bright(m, 1))
        r(rf"(?:(?:(?:make|turn|get) (?:(?:it|{THE}(?:screen|display)) )?)?{BIT}(?:darker|dimmer)|dim(?: (?:it|{THE}(?:screen|display)))?|(?:turn|bring) down {THE}(?:screen )?brightness|(?:turn|bring|put) {THE}(?:screen )?brightness down|(?:decrease|reduce|lower|drop) {THE}(?:screen )?brightness|{THE}(?:screen )?brightness down){MORE}", lambda m: self._bright(m, -1))
        r(rf"(?:(?:set|put|turn|make|change|bring|lower|raise|increase|decrease|reduce) (?:(?:up|down) )?)?{THE}(?:screen )?brightness(?: level)?(?: (?:up|down))?(?: (?:to|at|on))?(?: the)? {LEVEL}|(?P<x2>max|maximum|full|half|minimum) brightness|(?:turn|bring|put) {THE}(?:screen )?brightness all the way (?P<x3>up|down)", lambda m: C("bright", {"set": self._level(m)}, f"Brightness {self._level(m)}%"))

        # system
        r(rf"lock(?: (?:it|up|{THE}(?:screen|computer|laptop|pc|machine|desktop)))?", lambda m: C("sys", {"do": "lock"}, "Locking the screen", early=False))
        r(r"(?:(?:take|make|grab|capture|get|do)(?: me)? )?(?:a |the |our )?screen ?(?:shot|grab|capture)(?: of (?:the |my )?(?:whole |entire |full )?(?:screen|desktop))?|capture (?:the |my )?screen", lambda m: C("sys", {"do": "shot"}, "Screenshot"))
        r(r"(?:(?:take|make|grab|capture) )?(?:an? |the )?(?:(?:area|region|partial) screenshot|screenshot (?:of )?(?:an? |the |this )?(?:area|region|part|selection|piece)(?: of (?:the |my )?screen)?)", lambda m: C("sys", {"do": "shot-area"}, "Select an area"))
        r(r"(?:do you know )?what(?: time is it|s the time| is the time| time it is)(?: now| right now)?|(?:(?:tell me|say|check|whats) )?(?:the )?(?:current )?time|what time", lambda m: C("sys", {"do": "time"}, "Time"))
        r(r"what(?:s| is) (?:the |todays )?(?:date|day)(?: (?:is it|today|of the week|now))*|what (?:day|date)(?: of the (?:week|month))? is (?:it|today)(?: today| now)?|(?:todays |the |tell me the )?date(?: today)?|whats today", lambda m: C("sys", {"do": "date"}, "Date"))
        r(r"(?:(?:what(?:s| is)|check|show|tell me|hows|how is)(?: me)? )?(?:the |my )?(?:battery|charge)(?: (?:level|status|charge|percentage|percent|life|left|remaining|doing|at))*|how much (?:battery|charge|power|juice)(?: (?:is|do|i|we|have|left|remaining|there|got|does|the|my|it|laptop|computer))*", lambda m: C("sys", {"do": "battery"}, "Battery"))
        r(r"(?:(?:switch|change|set|turn|use|put)(?: (?:the|my|to|on|keyboard|layout|language|input))* )?(?P<l>russian|english|french|german|spanish|italian|portuguese|polish|kazakh)(?: (?:layout|keyboard|language|input))+|(?:switch|change|set)(?: (?:the|my|keyboard|layout|language|input))* to (?P<l2>russian|english|french|german|spanish|italian|portuguese|polish|kazakh)|(?:switch|change|toggle|next)(?: (?:the|my))?(?: (?:keyboard|layout|language|input))+", self._layout)
        r(rf"(?P<v>turn on|turn off|enable|disable|switch on|switch off) {THE}(?P<w>wi ?fi|bluetooth)|(?:turn|switch) {THE}(?P<w2>wi ?fi|bluetooth) (?:back )?(?P<v2>on|off)|(?P<w3>wi ?fi|bluetooth) (?P<v3>on|off)", self._radio)
        r(rf"(?P<v>shut ?down|power off|turn off|switch off|power down|restart|reboot|suspend) {THE}(?:computer|laptop|pc|machine|system)|(?:shut|turn|switch|power) {THE}(?:computer|laptop|pc|machine|system) (?P<v2>off|down)|(?P<v3>shut ?down|power off|reboot|suspend)|(?P<z>sleep mode|(?:put|send) {THE}(?:computer|laptop|pc|machine) to sleep)", self._power)
        r(rf"(?P<left>how (?:much|long)(?: \w+){{0,6}} (?:timer|countdown|reminder)(?: \w+){{0,3}}|how (?:much|long)(?: (?:time|more|longer|is|do i have|have i got))* (?:left|remaining)|time left)|(?:cancel|stop|delete|remove|clear|turn off|kill|reset|dismiss)(?P<all> all)?(?: of)? {THE}(?:last )?(?:timers?|reminders?|alarms?|countdown)|turn {THE}(?:timer|alarm) off", self._timers)
        r(rf"(?:(?:set|start|create|make|put|begin|run|give me|add)(?: me)?(?: up)? )?(?:another )?{THE}(?:(?:timer|countdown|alarm) (?:for |of |from |in )?(?P<d>{DUR})|(?P<d2>{DUR}) (?:timer|countdown))", lambda m: C("timer", {"s": seconds(m.g("d") or m.g("d2")), "text": ""}, "Timer"))
        r(rf"(?:remind|alert|notify|wake|tell) me(?: up)? (?:in|after) (?P<d>{DUR})(?: (?:to|that|about))?(?: (?P<t>.+))?|remind me (?:(?:to|that|about) )?(?P<t2>.+?) (?:in|after) (?P<d2>{DUR})|(?:set|create|make|add) (?:a )?reminder (?:in|for|after) (?P<d3>{DUR})(?: (?:to|that|about))?(?: (?P<t3>.+))?", self._remind)

        # keys and editing text
        r(r"select (?:all|everything)(?: (?:of )?(?:it|the text|text|this))?|select (?:the )?(?:whole |entire )text", lambda m: C("key", {"keys": ["ctrl", "a"]}, "Selecting all"))
        r(rf"copy(?: (?:it|this|that|all|everything|all of it|{THE}(?:selected )?(?:text|selection)|all (?:the )?text))?", lambda m: C("copy", {"all": bool(re.search(r"\b(?:all|everything)\b", m.m.group()))}, "Copying"))
        r(rf"paste(?: (?:it|this|that|here|in|{THE}(?:text|clipboard)|from (?:the )?clipboard|what i copied))*", lambda m: C("paste", {}, "Pasting"))
        r(rf"cut(?: (?:it|this|that|{THE}(?:selected )?(?:text|selection)))?", lambda m: C("key", {"keys": ["ctrl", "x"]}, "Cutting"))
        r(rf"undo(?: (?:it|this|that|{THE}(?:last )?(?:action|change|step|edit)))?|(?:put|take|change) (?:it|that) back", lambda m: C("key", {"keys": ["ctrl", "z"]}, "Undoing"))
        r(rf"redo(?: (?:it|this|that|{THE}(?:last )?(?:action|change|step|edit)))?", lambda m: C("key", {"keys": ["ctrl", "shift", "z"]}, "Redoing"))
        r(rf"save(?: (?:it|this|that|all|everything|changes|{THE}(?:file|document|changes)))?", lambda m: C("key", {"keys": ["ctrl", "s"]}, "Saving"))
        r(rf"(?:delete|erase|remove|backspace) {THE}(?:(?:last|previous) )?(?:(?P<n>{N}) )?words?", lambda m: C("key", {"keys": ["ctrl", "BackSpace"], "times": int(m.num() or 1)}, "Deleting a word"))
        r(rf"(?:delete|erase|remove|backspace) {THE}(?:(?:last|previous) )?(?:(?P<n>{N}) )?(?:characters?|letters?|symbols?)|erase", lambda m: C("key", {"keys": ["BackSpace"], "times": int(m.num() or 1)}, "Deleting"))
        r(rf"(?:clear|empty|wipe|erase|delete)(?: out)? (?:{THE}(?:text|field|input|text field|text box|box)|everything|all(?: (?:of )?(?:the |this )?(?:text|it))?|(?:what|all|everything) i (?:wrote|typed))|clear it(?: all)?", lambda m: C("clear", {}, "Clearing the field", early=False))
        r(r"(?:(?:add|insert|start|go to|make) )?(?:a |the )?(?:new|next|another) (?:line|paragraph)|line break|newline", lambda m: C("key", {"keys": ["shift", "Return"]}, "New line"))
        r(rf"(?:send|submit)(?: (?:it|this|that|{THE}(?:message|email|mail|reply|answer|letter|form)))?", lambda m: C("send", {}, "Sending", early=False))
        r(rf"(?:(?:press|hit|push|tap|use)(?: {THE}(?:keys?|button|combination|shortcut|hotkey))? )?(?:the )?(?P<k>[\w+ ]+?)(?: (?:keys?|button))?(?: (?:(?P<n>{N}) times|(?P<twice>twice)))?", self._keys)

        # typing and searching
        r(rf"(?:type(?: (?:in|out))?|dictate)(?: (?:the )?(?:text|words?|phrase|following))? (?P<t>.+)", self._type)
        r(r"write(?: (?:down|here|(?:the )?(?:text|words?|phrase)))? (?P<t>.+)", self._write)
        r(rf"(?:search|look|find|check|google)(?: (?:on|in))? (?P<w>{SITE}) for (?P<q>.+)|(?:search|look up)(?: on)? (?P<w2>youtube) (?P<q2>.+)", self._search)
        r(rf"(?P<v>search(?: for)?|google|look up|look for|look|find(?: me)?) (?P<q>.+?) (?:on|in|at|using|with) (?P<w>{SITE})", self._search)
        r(rf"(?P<v>search|open the search)(?: (?:on|in))? (?P<w>{SITE})", self._search)
        r(r"(?P<v>search(?: for)?|google|look up|look for|find(?: me)?) (?P<q>.+)", self._search)
        r(r"(?P<v>play|put on|turn on|start(?: playing)?|listen to|hear|watch)(?: me)? (?P<q>.+)", self._play_free)

        # open / switch / close by name, click by label
        r(r"(?:go|switch|get|return|jump|take me|bring me|change|come)(?: (?:back|over))* to (?P<x>.+)", self._switch)
        r(rf"{OPENS}(?: {THE}(?:app|application|program|website|site|web page|page|folder)(?: called| named)?)? (?P<x>.+)", self._open)
        r(rf"(?:close|quit|kill|exit|shut down|shut|turn off|stop|end|terminate)(?: {THE}(?:app|application|program|window|website|site))? (?P<x>.+)", self._close)
        r(r"double ?(?:click|tap|press)(?: on)?(?: (?P<l>.+))?|(?:click|press|tap) twice(?: on)?(?: (?P<l2>.+))?|(?:click|press|tap)(?: on)? (?P<l3>.+?) twice", lambda m: self._click(m, "double"))
        r(r"right ?(?:click|tap)(?: on)?(?: (?P<l>.+))?|(?:open |show )?(?:the |a )?context menu(?: (?:of|for|on) (?P<l2>.+))?", lambda m: self._click(m, "right"))
        r(rf"{CLICK}(?: (?:here|there|it|this|that|the mouse|now))?", lambda m: C("click", {"label": "", "btn": "left"}, "Click", early=False) if m.m.group() in ("click", "tap") or " " in m.m.group() else None)
        r(rf"(?:{CLICK}(?: (?:on|in|at))?|(?:check|tick|uncheck|untick|toggle)(?= .* (?:box|checkbox|option)$)) (?P<l>.+)", lambda m: self._click(m, "left"))

    # ── builders ──────────────────────────────────────────────────────────
    @staticmethod
    def _ws(m: M):
        n = m.num("n") if m.g("n") else m.num("o")
        if not n or n != int(n) or not (1 <= n <= 20 or n == -1):
            return None
        return Cmd("ws", {"do": "n", "n": int(n)}, f"Workspace {int(n)}" if n > 0 else "Last workspace")

    @staticmethod
    def _ws_rel(m: M):
        d = m.g("d") or m.g("e") or m.g("d2")
        do = "prev" if d in ("previous", "prev", "left") else "new" if d in ("new", "empty", "blank", "fresh") else "next"
        return Cmd("ws", {"do": do}, {"prev": "Previous workspace", "new": "New workspace", "next": "Next workspace"}[do])

    def _win_move(self, m: M):
        n = "here" if m.g("here") else {"new": "new", "empty": "new", "next": "next", "previous": "prev"}.get(m.g("x")) or int((m.num("n") if m.g("n") else m.num("o")) or 0)
        if not n or not m.g("app"):
            return Cmd("win", {"do": "move", "to": n}, "Moving the window") if n else None
        if re.fullmatch(rf"it|this|that|{THE}(?:window|file)", m.g("app")):
            return Cmd("win", {"do": "move", "to": n}, "Moving the window") if m.g("app") != "file" and n != "here" else None
        t, s = self.names.find(self._strip(m.g("app")), ("app",))
        return Cmd("win", {"do": "move", "to": n, "id": t.id, "title": t.title}, f"Moving {t.title}", early=False) if t and s >= 0.75 else None

    @staticmethod
    def _on_desk(m) -> dict:
        """“on a new workspace”, “on the third workspace” → where to go first."""
        g = m.groupdict()
        n = number(g.get("o") or g.get("wn"))
        return {"ws": "new"} if g.get("new") else {"ws": int(n)} if n else {}

    def _window(self, m: M):
        a, title = self._on_desk(m.m), ""
        if x := m.g("x") or m.g("x2"):
            t, s = self.names.find(self._strip(x), ("app",))
            if not t or s < 0.7:
                return None
            a, title = {**a, "id": t.id}, " of " + t.title
        return Cmd("window", a, f"New window{title}" + (" on a new workspace" if a.get("ws") == "new" else ""), early=False)

    @staticmethod
    def _win_dir(m: M):
        d = m.g("d") or m.g("d2") or m.g("d3")
        return Cmd("win", {"do": "focus", "dir": {"left": "l", "right": "r", "top": "u", "above": "u", "upper": "u", "up": "u"}.get(d, "d")}, "Another window")

    @staticmethod
    def _edge(m: M):
        e = m.g("e") or m.g("e2")
        if re.fullmatch(r"(?:the )?(?:top|bottom|beginning|start|end)", m.m.group()):
            return None
        top = e in ("top", "beginning", "start", "up")
        return Cmd("scroll", {"to": "top" if top else "bottom"}, "To the top" if top else "To the bottom")

    @staticmethod
    def _scroll(m: M):
        t, d, x = m.m.group(), m.g("d") or "down", (m.g("x") + " " + m.g("y")).strip()
        if t.split()[0] in ("go", "page") and d not in ("down", "up", "lower", "higher") or t in ("go", "page"):
            return None
        n = 2 if re.search("little|bit|slightly", x) else 16 if re.search(r"\b(?:lot|far|much)\b", x) else 6
        if d in ("left", "right"):
            return Cmd("scroll", {"dx": n if d == "right" else -n}, "Scrolling")
        up = d in ("up", "higher")
        return Cmd("scroll", {"dy": -n if up else n}, "Scrolling up" if up else "Scrolling down")

    @staticmethod
    def _level(m: M) -> int:
        return {"max": 100, "maximum": 100, "full": 100, "min": 5, "minimum": 5, "half": 50, "up": 100, "down": 5}.get(m.g("x") or m.g("x2") or m.g("x3")) or max(0, min(100, int(m.num() or 0)))

    @staticmethod
    def _vol(m: M, sign: int):
        n = m.num() or (20 if re.search(r"\b(?:lot|much|way)\b", m.m.group()) else 5 if re.search("little|bit|slightly|tad", m.m.group()) else 10)
        return Cmd("vol", {"d": int(sign * n)}, "Louder" if sign > 0 else "Quieter")

    @staticmethod
    def _bright(m: M, sign: int):
        return Cmd("bright", {"d": int(sign * (m.num() or 10))}, "Brighter" if sign > 0 else "Dimmer")

    @staticmethod
    def _seek(m: M):
        d = m.g("n1") or m.g("n2")
        if not d and (m.g("f") in ("skip", "jump", "forward", "go forward", "go ahead") or m.g("b") in ("go back", "jump back", "go backwards")):
            return None                                          # “skip” is the next track, “go back” means back through the pages
        s = seconds(d) if d else 10
        return Cmd("media", {"do": "seek", "s": -s if m.g("b") else s}, "Rewinding" if m.g("b") else "Skipping ahead")

    @staticmethod
    def _layout(m: M):
        x = m.g("l") or m.g("l2")
        return Cmd("sys", {"do": "layout", "to": {"russian": "ru", "english": "en", "german": "de", "french": "fr", "spanish": "es", "italian": "it", "portuguese": "pt", "polish": "pl", "kazakh": "kz"}.get(x, "next")}, "Keyboard layout")

    @staticmethod
    def _radio(m: M):
        bt = (m.g("w") or m.g("w2") or m.g("w3")).startswith("b")
        on = (m.g("v") or m.g("v2") or m.g("v3")) in ("turn on", "enable", "switch on", "on")
        return Cmd("sys", {"do": "bt" if bt else "wifi", "on": on}, f"{'Bluetooth' if bt else 'Wi-Fi'} {'on' if on else 'off'}", early=False)

    @staticmethod
    def _power(m: M):
        v = m.g("v") or m.g("v3")
        do = "suspend" if m.g("z") or v == "suspend" else "reboot" if v in ("restart", "reboot") else "poweroff"
        q = {"suspend": "Put the laptop to sleep?", "reboot": "Restart the laptop?", "poweroff": "Shut down the laptop?"}[do]
        return Cmd("sys", {"do": do}, q[:-1], early=False, risk=q)

    def _timers(self, m: M):
        return Cmd("timer", {"do": "left"} if m.g("left") else {"do": "cancel", "all": bool(m.g("all"))}, "Timer", early=False)

    @staticmethod
    def _remind(m: M):
        k = next((k for k in ("t", "t2", "t3") if m.g(k)), "")
        return Cmd("timer", {"s": seconds(m.g("d") or m.g("d2") or m.g("d3")), "text": m.raw(k) if k else ""}, "Reminder", closed=False, early=False)

    @staticmethod
    def _keys(m: M):
        words, mods, i = m.g("k").split(), [], 0
        while i < len(words) and words[i] in MODS:
            mods.append(MODS[words[i]])
            i += 1
            if i < len(words) and words[i] in ("plus", "+", "and") and i + 1 < len(words):
                i += 1
        tail = " ".join(words[i:])
        verb = bool(re.match("press|hit|push|tap|use", m.m.group()))
        key = KEYS.get(tail)
        if key is None and re.fullmatch(r"f ?(?:\d{1,2}|\w+)", tail) and (n := number(tail.split()[-1].lstrip("f"))):
            key = f"F{int(n)}" if 1 <= n <= 12 else None
        if key is None and mods:
            key = LETTERS.get(tail) or (tail if re.fullmatch("[a-z0-9]", tail) else str(number(tail)) if number(tail) is not None and 0 <= number(tail) <= 9 else None)
        if key is None and mods and not tail and verb:             # “press shift”
            key, mods = {"ctrl": "Control_L", "alt": "Alt_L", "shift": "Shift_L", "logo": "Super_L"}[mods[-1]], mods[:-1]
        if key is None or (not verb and not mods and key in ("Up", "Down", "Left", "Right", "plus", "minus", "Home", "End", "Insert", "Tab", "Delete")):
            return None
        keys = [*mods, key]
        return Cmd("key", {"keys": keys, "times": 2 if m.g("twice") else max(1, min(int(m.num() or 1), 50))}, "Pressing " + "+".join(keys), early=False)

    @staticmethod
    def _type(m: M):
        t = m.g("t")
        if re.match(rf"(?:type|dictate) (?:in|into) (?:(?:the|this|my) )?{FIELD} \S", m.m.group()) or re.match(r"(?:in|into|to|on) (?:the|a|this|my|that)\b", t) or re.search(r" (?:in|into|to) (?:the |this |my )?(?:\w+ ){0,2}(?:field|box|bar|chat|form|input|search)$", t):
            return None                                          # “type hello in the search box”, “type in the search Alikhan”: the field has to be found first
        return Cmd("type", {"text": m.raw("t")}, "Typing", closed=False, early=False)

    @staticmethod
    def _write(m: M):
        raw, first = m.raw("t"), m.g("t").split()
        # “write a letter…”, “write to Dima…”: this is not typing but a task
        if re.match(r"(?:a|an|the|me|to|him|her|them|us|my|our|his|their|some|something|back|about|in|on|for|email|letter|message|code|program|script|function|post|article|comment|review|essay|text|mom|mum|dad|everyone|another|this|that|and|it|up)$", first[0]):
            return None
        if raw[:1].isupper() and not re.match(r"i(?:m|ll|ve|d)?$", first[0]) and len(first) > 1:      # “write Dima I'm late”
            return None
        return Cmd("type", {"text": raw}, "Typing", closed=False, early=False)

    def _search(self, m: M):
        t, s = self.names.find(m.m.group(), ("site",)) if m.m.group().startswith("google") else (None, 0)
        if t and s >= 0.95:                                      # “google maps” is a site and not a query
            return Cmd("open", {"kind": "site", "id": t.id, "title": t.title}, f"Opening {t.title}")
        k = "q" if m.g("q") else "q2" if m.g("q2") else ""
        q, w, v = m.raw(k) if k else "", m.g("w") or m.g("w2"), m.g("v")
        where = next((k for k, s in SEARCH.items() if w and re.fullmatch(s[0], w)), "google")
        if not w and v != "google" and re.match(r"(?:files?|folders?|emails?|messages?|contacts?|chats?|buttons?|links?|where|here|in|on|it|him|her|them|this|that)\b", m.g(k)):
            return None
        if not w and re.match("find|look for", v) and re.match(r"(?:the|my|our|his|a way|someone|out)\b", m.g(k)):      # “find the settings” is on the screen
            return None
        if not w and v != "google" and k and self._on_screen(m.g(k)):
            return None
        if not q:
            return Cmd("open", {"name": where, "kind": "search"}, "Opening", closed=False) if w else None
        return Cmd("search", {"q": q, "where": where}, f"Searching: {q}", closed=False, early=True)

    def _on_screen(self, q: str) -> bool:
        """“… here”, “… in this chat”, “… in Telegram”: search there, not on the web."""
        if re.match("(?:how|why|when|who|what) ", q):
            return False
        if re.search(rf"\S {HERE}$", q):
            return True
        app = re.search(r"\S (?:in|on) (\w+)$", q)
        return bool(app) and self.names.find(app[1], ("app",))[1] >= 0.88

    @staticmethod
    def _play_free(m: M):
        v, q = m.g("v"), m.g("q")
        if re.match(r"(?:(?:the|this|that|my|our|a|an) )*(?:next|previous|last|first|second|third|other|same|it|games?|favorite|one)\b(?! about| of| by| with| for| called)|(?:(?:the|a|an|this) )?(?:video|film|movie|song|music|clip)$|(?:my|this|that|it|our|with|again|back|over|dead|on|off)\b", q):
            return None
        if v not in ("play", "listen to", "watch", "start playing") and not re.search(r"\b(?:music|songs?|playlist|podcast|videos?|movie|radio|jazz|something)\b|\bon youtube$", q) \
                and not (v == "hear" and re.search(r"\w by \w", q)) and not (v == "put on" and q.startswith("some ")):
            return None                                          # “turn on the light”, “start a new project”, “let me hear your opinion”
        q = play_query(m.raw("q"), v == "watch")
        return Cmd("play", {"q": q}, f"Playing: {q}", closed=False, early=False, soft=True)

    def _strip(self, x: str) -> str:
        x = re.sub(r"^(?:(?:my|the|this|that|a|an|another|new|one more|up) )+(?=\S)", "", x)
        return re.sub(r"(?<=\S) (?:app|application|program|website|web site|site|window)$", "", x)

    def _switch(self, m: M):
        t, s = self.names.find(self._strip(m.g("x")))
        if t and s >= 0.84:
            return Cmd("open", {"kind": t.kind, "id": t.id, "title": t.title, "back": True}, f"Opening {t.title}")
        return None

    def _open(self, m: M):
        whole, at = m.g("x"), {}
        if d := re.fullmatch(rf"(.+?) {ON_DESK}", whole):           # “open telegram on a new workspace”
            whole, at = d[1], self._on_desk(d)
        x = self._strip(whole)
        if d := re.fullmatch(r"(.+?) (?:in|with|using) (?:the )?(\S+(?: \S+)?)", x):      # “open whatsapp in brave”
            b, s = self.names.find(d[2], ("app",))
            t, s2 = self.names.find(d[1], ("site",))
            if b and is_browser(b.id) and s >= 0.7 and t and s2 >= 0.84:
                return Cmd("open", {"browser": b.id, "kind": "site", "id": t.id, "title": t.title, **at}, f"Opening {t.title}")
        host = re.sub(r"\s*(?:\bdot\b|\.)\s*", ".", m.raw("x").lower())      # “example dot com”, “example.com”
        if url := re.fullmatch(r"(?:the )?(?:(?:web)?site )?(?:www\.)?([\w-]+(?:\.[\w-]+)*)\.(com|org|net|io|ai|dev|app|ru|kz|co|me|tv|uk|de|edu|gov|info|xyz)", host):
            t, s = self.names.find(url[1], ("site",))
            if t and s >= 0.84 and "." not in url[1]:
                return Cmd("open", {"kind": "site", "id": t.id, "title": t.title, **at}, f"Opening {t.title}")
            return Cmd("open", {"kind": "site", "id": f"https://{url[1]}.{url[2]}", "title": f"{url[1]}.{url[2]}", **at}, f"Opening {url[1]}.{url[2]}")
        said = f" {m.m.group()} "
        kinds = ("folder",) if " folder " in said else ("site",) if re.search(r" (?:web ?)?site ", said) else ("app", "site", "folder")
        t, s = self.names.find(x, kinds)
        if not (t and s >= 0.84) and kinds == ("folder",):
            t, s = self.names.find(x.removesuffix(" folder"), kinds)
        new = bool(re.match(r"(?:(?:me|a|an|the) )*(?:new|another|one more|second)\b", whole))
        if t and s >= 0.84:
            return Cmd("open", {"kind": t.kind, "id": t.id, "title": t.title, **({"new": True} if new else {}), **at}, f"Opening {t.title}", closed=s >= 0.9)
        if kinds == ("app", "site", "folder") and not re.match("show|bring|pull", m.m.group()) and (p := sessions.named_project(x)):
            return self._sess("new", m.text, path=p.path)
        if kinds == ("site",) and len(x.split()) <= 6 and not re.match(UNSURE, x):
            return self.site(m.raw("x", x), at)
        if len(x.split()) <= 6 and not re.match(O + r"\b", x):      # it may be a label on the screen
            label = bare(m.raw("x"))
            if re.fullmatch(r"(?i)it|this|that|them|these|those|(?:the |this |that )?(?:link|file|button|page|one|item)", label):
                return None                                      # what exactly can only be seen on the screen
            return Cmd("click", {"label": label, "btn": "open"}, f"Opening “{label}”", closed=False, early=False, soft=True)
        return None

    @staticmethod
    def site(name: str, at: dict = {}) -> Cmd:
        """A site by its name when we do not know its address."""
        q = f"website {name}" if re.match(r"(?:with|for|about|on) ", name) else name      # “open a site about recipes”
        return Cmd("open", {"kind": "site", "id": first_hit(q), "title": name, **at}, f"Opening the site {name}", closed=False)

    def _close(self, m: M):
        t, s = self.names.find(self._strip(m.g("x")), ("app", "site"))
        if t and s >= 0.86:
            return Cmd("close", {"kind": t.kind, "id": t.id, "title": t.title}, f"Closing {t.title}", early=False)
        return None

    @staticmethod
    def _click(m: M, btn: str):
        name = next((k for k in ("l", "l2", "l3") if m.g(k)), "")
        label = bare(m.raw(name)) if name else ""
        if not label:
            return Cmd("click", {"label": "", "btn": btn}, "Click", early=False)
        low = re.sub(r"^(?:(?:on|the|a|an) )+", "", m.g(name))
        if re.match(rf"(?:{O}|next|previous|other|any|all|every)\b", low) and not re.fullmatch("next|previous|all|other", low) or len(low.split()) > 7 or re.match("and ", low):
            return None                                          # “the first video” is for the model
        return Cmd("click", {"label": label, "btn": btn}, f"Clicking “{label}”", closed=False, early=False, soft=True)

    # ── teaching: the whole phrase ──────────────────────────────────────────────
    def _build_lessons(self) -> None:
        def r(pattern: str, fn) -> None:
            self.lessons.append((re.compile(pattern), fn))
        L = lambda do, **a: Cmd("learn", {"do": do, **a}, "Learning", closed=do in ("list", "wrong"), early=False)      # noqa: E731

        NEW = r"(?:something new|(?:a |some )?new (?:commands?|requests?|features?|words?|skills?|things?|tricks?))"
        r(r"(?:(?:turn on|enable|open|start|begin|enter|go to|switch to|activate|launch|run) )?(?:the )?(?:evolution|evolve|learning|teaching|training|improvement)(?: mode)?|(?:lets |time to )?evolve"
          rf"|{_WANT}(?:teach|train|improve|upgrade) you(?: {NEW})?|{_WANT}(?:learn|teach you|show you) {NEW}|improve yourself|(?:teach|train) yourself(?: {NEW})?",
          lambda m: Cmd("ctl", {"do": "evo"}, "Evolution mode", early=False))
        r(rf"(?:(?:remember|learn|save|lets agree|agree|make it so|make sure|add|create)(?: (?:that|so|this|a|new|the|command|please))* )?{WHEN} (?P<t>.+)", self._teach)
        r(r"(?:(?:remember|add|create|save|make)(?: (?:a|the))?(?: new)? |(?:a )?new )(?:voice )?(?:command|phrase) (?:called |named )?(?P<t>.+)", lambda m: self._teach(m, True))
        LAST = rf"(?:(?:this|that|the last|my last) (?:command|action|step|phrase|request)|(?:these|those) (?:commands|actions|steps)|what (?:i|you|we)(?: just)? did|(?:the |my )?last (?P<n>{N}) (?:commands?|actions?|steps?|phrases?|things))"
        AS = r"(?:as|under(?: the name)?|with the (?:words?|phrase|name)|by the (?:words?|phrase|name))(?: (?:a |the )?(?:command|phrase|words?))?"
        name = lambda m: L("name", say=m.raw("x") if m.g("x") else "", n=int(m.num() or 1))      # noqa: E731
        r(rf"(?:remember|learn|save|store) {LAST}(?: {AS} (?P<x>.+))?", name)
        r(rf"(?:remember|learn) (?:this|that|it)(?: {AS} (?P<x>.+))?", name)      # “save this as a pdf” is about a file and not about a command
        r(rf"(?:call|name) (?:{LAST}|this|that|it) (?P<x>.+)", name)
        r(r"(?:no |well |actually )*(?:(?:what )?i (?:just )?mean[t]?(?: to say| was)?)(?: (?:that|for you to|you to|to))? (?P<y>.+)|(?:no )?i (?:said|asked|wanted|told you)(?: (?:that|for you to|you to|to|for))? (?P<y2>.+)"
          r"|(?:this|that|it|this phrase|this command|these words) (?:means?|should mean|should have been|was supposed to be|stands for) (?P<y3>.+)|you should have (?P<y4>.+)", self._fix)
        r(r"(?:(?:no|well|hey|ugh) )*(?:(?:thats|this is|that is|that was|it was|its) )?(?:not (?:that|it|this|right|correct|what i (?:said|meant|wanted|asked)(?: for)?)|wrong|incorrect|a mistake)(?: (?:one|thing|command|action))?|you (?:got (?:it|that|me) wrong|misunderstood(?: me)?|misheard(?: me)?|were wrong|made a mistake)|you didnt understand(?: me)?",
          lambda m: L("wrong"))
        r(r"(?:forget|delete|remove|erase|unlearn)(?: (?:the|my|this|that|last|learned))* (?:command|phrase|skill|habit|shortcut)(?: (?:called |named )?(?P<x>.+))?|forget (?:this|that|it|the last (?:one|thing)|what you(?: just)? learned)|unlearn (?P<x2>.+)|forget (?:about )?(?P<x3>.+)",
          self._forget)
        r(r"(?:what|which)(?: (?:new|learned|custom|other))* (?:commands|skills|phrases)(?: (?:do|did|have|has|you|i|we|know|learned|learn|remember|taught|teach|there|are|can|already))*|what (?:have you|did you) (?:already )?(?:learn(?:ed)?|remember(?:ed)?)(?: (?:already|so far))?"
          r"|(?:show|list|name|read)(?: me)?(?: (?:my|the|all|learned|new|custom|your))+ (?:commands|skills|phrases)", lambda m: L("list"))
        r(rf"(?:learn|teach yourself)(?: how)? to (?P<t>.+)|{_WANT}(?:want|need|like) you to (?:be able to|learn(?: how)? to|know how to) (?P<t2>.+)"
          r"|(?:add|make|create|invent|build)(?: me| yourself)?(?: (?:a|an|the|new|another|voice))* (?:command|feature|function|skill|ability)(?: (?P<t3>.+))?|(?:improve|upgrade|update)(?: the)? (?:command|feature|function|skill)(?: (?P<t4>.+))?",
          lambda m: Cmd("evo", {"text": m.text.strip(), "sure": bool(re.match("learn|teach", m.m.group()))}, "Evolution", closed=False, early=False))

    def _query_ends(self, toks, b: int, text: str) -> bool:
        """Has the query ended before the word b: “search for cats and open the first one”, but “how to save and close a file” is one query."""
        if not (toks[b].brk or toks[b].norm in CONNECT) or not self._starts(toks, b):
            return False
        rest = " ".join(t.norm for t in toks[self._skip(toks, b):])
        return bool(re.match(rf"(?:open|click|play|select|choose|watch|show)(?: on)? (?:the |any |me )*(?:{O}|top|next|one|result|random)\b|press ", rest)) or self._tail_ok(toks, b, text)


_STOPS = re.compile(r"(?:(?:ok|no|hey|claude|please|just|oh|wait) )*(?:stop|cancel|enough|halt|wait|quiet|be quiet|shut up|abort|never ?mind|hold on|hush|silence|thats enough|stop talking|freeze)(?: (?:stop|it|that|this|now|please|claude|talking|already|enough|thanks|wait))*")
_LIKE_STOP = set("stop stopp sop stob stab step steps stock stuff staff stub stoop shop top sob stap strop stopped stopping start star stalk stoped stopa stops shut".split())


def play_query(text: str, video: bool = False) -> str:
    """What to look for on YouTube after a free-form request: “I want to listen to something calm” → “calm music”."""
    video = video or bool(re.search(r"\bwatch|\bvideos?\b|\bmovies?\b", text, re.I))
    q = re.sub(r"^(?:\W*\b(?:can|could|would|you|please|i'd|i|we|let's|want|wanna|like|need|to|just|claude|hey|ok|okay|well|so|now|me|play|put on|turn on|start|playing|listen to|listen|hear|watch|find|and|some|a|an|the)\b)+", "", text, flags=re.I)
    q, vague = re.subn(r"\b(?:something|anything|whatever)\b", " ", q, flags=re.I)
    q = re.sub(r"\b(?:please|(?:on|in|from) youtube|for me)\b", " ", q, flags=re.I)
    q = " ".join(q.split()).strip(" .,!?")
    if (vague or not q) and not re.search(r"music|songs?|videos?|clip|film|movie|cartoon|podcast|radio|playlist", q, re.I):
        words = q.split(" to ") if " to " in q else q.split(" for ")      # “calm to work with” → “calm music to work with”
        sep = " to " if " to " in q else " for "
        q = (words[0] + (" video" if video else " music") + (sep + sep.join(words[1:]) if len(words) > 1 else "")).strip()
    return q


def sounds_like_stop(w: str) -> bool:
    """“Stop” as it is heard: recognition spoils a short word more often than others."""
    return w in _LIKE_STOP


def is_stop(text: str, busy: bool = False) -> bool:
    """busy: the assistant is talking or working now: then a misheard word such as “stuff” means “stop” too."""
    w = [t.norm for t in tokens(text)]
    if not w or len(w) > 4:
        return False
    if _STOPS.fullmatch(" ".join(w)):
        return True
    return busy and len(w) <= 3 and (all(sounds_like_stop(x) for x in w) or len(w) == 1 and max(sim(w[0], x) for x in ("enough", "cancel", "quiet", "silence")) >= 0.8)


# ── the answer to a question of a Claude session ─────────────────────────────────────────────
_PICKED = re.compile(rf"(?:(?:lets|go|with|go with|pick|choose|select|take|say|maybe|probably|i think|id|ill|ill take|id say|i|want|like|would|press|option|number|variant|choice|answer|the|its|make it) )*(?P<n>{O}|{N})"
                     r"(?: (?:one|option|number|choice|please|then|variant|answer))*")
_ALIKE = {"to": "two", "too": "two", "tu": "two", "do": "two", "for": "four", "won": "one", "wan": "one", "tree": "three", "free": "three", "ate": "eight", "sex": "six", "fife": "five"}
NEVER = re.compile(r"(?:cancel|never ?mind|nothing|none(?: of (?:them|these|those|that|the above))?|neither|no need|not needed|dont(?: bother)?|skip|close|dismiss|forget)(?: (?:the question|it|that|this|them|about it|about that))*")


def picked(w: str) -> int:
    """“Let's go with the second one” → 2; not a number → 0. A number is expected, so “to” and “for” are two and four."""
    m = _PICKED.fullmatch(w) or _PICKED.fullmatch(re.sub(r"\w+$", lambda m: _ALIKE.get(m[0], m[0]), w))
    return int(number(m["n"]) or 0) if m else 0
