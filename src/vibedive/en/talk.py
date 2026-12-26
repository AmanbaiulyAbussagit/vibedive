"""Conversation: what Claude is called, how to point, how to show that you are listening, and the requests in the middle of a conversation that the assistant carries out itself.
The patterns are compared with a phrase without punctuation, apostrophes and capitals (norm)."""

import re

# Claude was called with a request and not for a session: we can connect without waiting for the end of the phrase
_SOFT = r"(?:(?:please|can you|could you|would you|will you|lets|i want to|i want you to|id like to|id like you to|now|and|so) )*"
CALL = r"(?:(?:hey|hi|ok|listen|ask|tell|so|well) )?(?:claude|clawed)\b"
CALLED = re.compile(CALL + rf" (?!{_SOFT}\w*$)(?!{_SOFT}(?:continue|resume|return|go|get|come|reconnect|connect|attach|join|switch|carry|keep|pick|open|show|which|choose|what (?:sessions?|conversations?|chats?))\b)")
NAME = re.compile(r"^\s*(?:(?:hey|hi|ok|okay)[\s,]+)?(?:(?:claude|claud|clawed)\b|cloud(?=[,.!]))[\s,.!]*", re.I)      # “Claude, take a look” → “take a look”
_NOD = (r"(?:uh+ ?h?uh|mm+ hm+|mhm+|hm+|mm+|aha|ah|oh|yeah|yep|yup|yes|ok|right|sure|i see|got it|gotcha|understood|good|great|cool|nice|interesting|fine|all ?right|wow|well|makes sense|really|exactly|indeed"
        r"|(?:ah|a|uh|oh) sir|(?:(?:a|and|and my|im my) )?(?:mama|mamma|mom)|and my mother)")                    # this is how “uh-huh” and “mm-hmm” are heard
NODS = re.compile(rf"{_NOD}(?: {_NOD})?")
FILLERS = ["One second.", "One moment.", "Just a moment."]
HELP = ("Just speak in plain words: open the browser, find cats on YouTube, click compose, scroll down, make it louder. "
        "For bigger jobs, call Claude: say “Claude” and what you need. "
        "To open a project, name it: “open the project VibeDive”. To carry on a conversation from the terminal, say “continue this session”. "
        "To teach me something new, say “evolution mode”, or “learn to” and what. To stop me, say “stop” or press Escape twice.")
CANCEL = "cancel"                                          # “cancel” in the middle of a phrase is not a stop yet: it may be “cancel the timer”
INSTEAD = re.compile(r"(?:oh )?(?:no|nope|not (?:that|this|there|it|like that|the)|wrong|wait|hold on|stop|cancel|never ?mind)\b")      # drop what was started and do something new
INSIDE = re.compile(r"\b(?:chat|conversation|dm|message|e?mail|letter|contact|group|channel)s?\b")      # it is inside an app, not a website
WHICH = re.compile(r"(?:^|[.!?:;]\s+|(?:tell me|say),?\s+)(?:(?:and|so|ok|in|on|at|to|for|from|with|by|of)\s+)*"
                   r"(?:which|what|who|whose|whom|where|when|how|why)\b|\bor\b(?! not)", re.I)      # the answer is neither “yes” nor “no”
AMENDS = re.compile(r"(?:oh |yeah |well )?(?:no|nope|not (?:that|this|the|those|these|there|it|on|in|to))\b")      # a correction to the previous request
_ASK = r"(?:(?:please|now|ok|can you|could you|would you|lets|i want to|i want you to|id like to) )*"
ANEW = re.compile(rf"{_ASK}(?:(?:(?:start|begin|open|have|make|create) )?(?:a |the )?(?:brand )?(?:new|fresh|clean) (?:session|conversation|chat|start|slate|thread)|"
                  r"(?:start|begin)(?: everything)?(?: all)? (?:over|again|anew|afresh|from scratch|from the beginning|from a clean slate)(?: again)?|"
                  r"forget (?:everything|it all|all (?:of )?(?:it|that)))(?: please)?")
TERMINAL = re.compile(rf"{_ASK}(?:open|show|move|continue|resume|carry on|take|put|switch|keep going|go on)(?: with)?(?: (?:this|it|that|our|the))?(?: (?:conversation|session|chat|talk))?(?: over)? (?:in|to|into|from) (?:the |a |my )?terminal(?: please)?")
READ_ON = re.compile(rf"{_ASK}(?:(?:read|tell|say|give|show)(?: (?:me|it|out|on|aloud))* (?:the rest|the remainder|more|on|further|to the end|till the end|everything|it all|all|all of it|in full|the (?:whole|full|entire) (?:thing|answer))|read on|"
                     r"(?:keep|continue|go on|carry on)(?: reading)?|(?:and )?whats (?:the rest|next|there|further)|(?:and )?the rest)(?: (?:please|of it|of the answer|of that|aloud|out loud))*")
DEEPER = re.compile(rf"{_ASK}think(?: (?:about (?:it|this|that)|it over|it through))?(?: a (?:bit|little|lot))? (?:harder|hard|deeper|deeply|longer|better|more|carefully|thoroughly|more (?:deeply|carefully|thoroughly))(?: about (?:it|this|that))?(?: please)?|"
                    r"(?:turn on|enable|use) (?:deep|extended|deeper) thinking")
FASTER = re.compile(rf"{_ASK}(?:think|answer|respond|reply)(?: a (?:bit|little|lot))? (?:faster|quicker|less|sooner|more quickly|quickly|shorter|more briefly)(?: please)?")
MODEL = re.compile(rf"{_ASK}(?:switch|change|go|move|use|turn on|set|run)(?: (?:the|your))?(?: model)?(?: (?:over|back))?(?: (?:to|on|with))?(?: the)?(?: model)? (opus|sonnet|sonic|haiku|hiku|fable)s?(?: model)?(?: please)?")
MODELS = {"sonic": "sonnet", "hiku": "haiku"}              # misheard words
