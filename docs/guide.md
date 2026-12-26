# VibeDive: the guide

What you can say, how to teach VibeDive new commands, and what to do if it doesn't hear you. Installation is in the [README](../README.md#install).

- [The basics](#the-basics)
- [Take your time: right Alt](#take-your-time-right-alt)
- [Point at the screen: right Ctrl](#point-at-the-screen-right-ctrl)
- [Talking to Claude](#talking-to-claude)
- [Continuing a Claude Code session](#continuing-a-claude-code-session)
- [Teaching it](#teaching-it)
- [If it doesn't hear you](#if-it-doesnt-hear-you)
- [What goes where](#what-goes-where)
- [Testing](#testing)

## The basics

- **Hold Alt+Space and talk**, then let go. You can start talking right after pressing.
- **Press Alt+Space briefly** and the microphone stays on, no need to hold the key. Press again to turn it off. After two minutes without a request it turns itself off.
- A small black pill at the top of the screen shows what VibeDive hears, does and asks.
- **Esc twice** or “stop” stops what it is doing. Esc twice more turns it off.
- If you lock the screen or close the lid, VibeDive stops listening and clicking. Claude finishes what it has started, and the result comes as a notification.

You don't have to memorize the phrases: these are examples, and VibeDive understands many ways to say the same thing.

| Say | What happens |
|---|---|
| “Open the browser”, “workspace two”, “close the window” | Done at once, without the network |
| “Move Telegram to this workspace”, “move the browser to workspace two” | Moves the app's window, wherever it is |
| “Volume 40”, “louder”, “brightness 60”, “next track” | Sound, brightness, music |
| “New tab”, “go back”, “reload the page”, “scroll down” | Browser |
| “Set a timer for five minutes”, “how much time is left on the timer”, “cancel the timer” | The timer keeps going even while the laptop sleeps |
| “Click compose”, “open the email from Mom” | Presses a button or a link on the screen |
| “Show numbers”, then “click number five” | Numbers everything that can be clicked |
| “Go to the site Wikipedia”, “open the website temp mail” | Opens a site by name, you don't need to know the address |
| “Open Amazon and find running shoes” | Opens the search on that site right away |
| “Play some calm music”, “play jazz” | Opens a suitable video on YouTube |
| “Type I'll be there in an hour” | Types into the current field |
| “Type hello and press enter” | Several steps in one phrase |
| “Write to Mom that I'll be late” | Goes through the steps itself and asks before sending |
| “Find my chat with Alikhan”, then “that one, the first” | Types the name into the search and opens the one you mean. You can add details while it works: it takes them as the answer instead of asking |
| “What does this say?” | Looks at the screen and answers |
| “Claude, …” | Starts a conversation with Claude Code |

VibeDive asks before actions it recognizes as sensitive. Detection can miss a button or misunderstand your voice. Supervise sends, payments, deletions and terminal commands.

## Take your time: right Alt

While VibeDive is on, press right Alt briefly. It listens and takes notes but does nothing, however long you pause. Press again and it carries out everything you said as one request.

- The pill shows “Taking notes” and the text so far.
- It doesn't interrupt VibeDive: if it is talking, it finishes while you collect your thoughts. You can turn the microphone off and on, and nothing is lost.
- You can circle places on the screen at the same time (right Ctrl): the marks go together with the words.
- Changed your mind? Esc twice, and what you said is forgotten.
- After 10 minutes of silence, or when the screen is locked, VibeDive goes to sleep. It won't carry out the request, but it shows the text in a notification.

## Point at the screen: right Ctrl

While VibeDive is on, press right Ctrl briefly and draw over the screen. Circle a place and say what to do with it.

| Circle and say | What happens |
|---|---|
| “Click here”, “what is this?”, “translate this” | Does it, or answers about what you circled |
| “Move the red one to where the blue arrow points” | You can name colours: each has its own number |
| “Claude, fix the spacing here” | A screenshot with your marks goes to Claude together with the request |
| The same while talking to an open session | The request and the screenshot arrive in its window |

- Tools: pencil, box, arrow (keys 1–3) and five colours (5–9). Ctrl+Z removes the last mark.
- You can speak first and draw afterwards: VibeDive waits up to 8 seconds.
- The marks go away after the phrase. To remove them without a request, press right Ctrl again, Esc, or say “stop”.
- It also works while you hold Alt+Space: hold, press right Ctrl, circle, speak, let go.
- When VibeDive is off, right Ctrl is an ordinary key. Ctrl+C and other shortcuts with it don't start drawing.

## Talking to Claude

| Say | What happens |
|---|---|
| “Claude, fix the tests” | Starts a conversation, or continues the current one |
| “Open the project VibeDive”, “open Claude VibeDive” | A new Claude Code session in that project's folder: a terminal window opens and your voice is connected to it. You can add a request: “open the project VibeDive and fix the button” |
| “Open the session about wallpapers” | That session in a terminal window, from where you left off |
| “Continue the last conversation”, “start over” | The previous conversation; a new one |
| “Think harder”, “answer faster”, “switch to Opus” | How Claude thinks |
| “Continue in the terminal” | Opens this conversation in ordinary Claude Code |
| “Quick mode” | Ends the conversation |

## Continuing a Claude Code session

This works with a session that is open in a terminal or saved earlier.

| Say | What happens |
|---|---|
| “Continue this session” | You talk to the one on the screen. Your words are typed in its window, and the beginning of the answer is read aloud |
| “Continue this session and fix the button” | The same, with a request right away |
| “Continue the left session”, “continue the session on the right” | If there are several on the screen |
| “Go back to the session about stickers”, “continue the project VibeDive” | Finds it by name or project, open or saved |
| “Continue the last session”, “which sessions are open?” | The latest one; a list to choose from |
| “Read on” | Reads the rest of a long answer |
| “Leave this session” | Finish; the next “Claude” starts from a clean slate |

The pill shows who you are talking to: “project · session name”. A draft in the window, the clipboard and the active window stay as they are. If the session asks something, say the number of the option or answer in words. Its model and effort can only be changed in its own window.

## Teaching it

**By voice, in a few seconds:**

| Say | What happens |
|---|---|
| “When I say *work mode*, open Telegram and YouTube” | A new command made of several actions |
| “Not that” | Asks what you wanted, does it and offers to remember |
| “I meant open WhatsApp” | The same, but with the right command straight away |
| “Remember this as *morning*”, “remember the last three commands as *morning*” | Saves what you have just done |
| “What have you learned?”, “forget the command *morning*” | A list; deleting |

**Evolution mode: new features together with Claude.** Say “evolution mode” and explain what is missing: “tell me the weather in any city”, “make a command that says how much free disk space I have”. One phrase works too: “learn to tell me the dollar rate”. Claude writes the command, checks it, and it works right away. You can also say “look into what went wrong”: it goes through the phrases that failed and suggests what to fix. To finish: “quick mode”.

**By itself.** If a free-form request is solved the same way twice, VibeDive remembers it and from then on does it at once, without a model. For actions of several steps it asks first. To turn this off: `[learn] habits = false`.

Everything it has learned is in `~/.config/vibedive/skills-en/commands.toml`. You can read and edit the file, changes work right away, and older versions are kept in git in the same folder. The list in a terminal: `vibedive commands`. Programs written by Claude run with your user's rights, so take a look at them if a command does something important.

## If it doesn't hear you

Run `vibedive check`. The microphone line shows its level and the background noise.

- **✗ at the microphone**: it is off, silent or overloaded. `vibedive install` finds the right level.
- **✓, but commands don't work**: open `vibedive log`. The line “phrase: …” shows what VibeDive heard. If there are no such lines, speak closer to the laptop or hold Alt+Space.
- **It keeps mishearing the same word**: say “not that” and teach it your phrase, or add your own name for an app or a site under `[names]` in the settings.

At 100% many laptop microphones are overloaded, and speech gets lost in the noise. If VibeDive notices this, it turns the level down and shows a notification. This is a system-wide sound setting. `vibedive uninstall` puts the old level back.

## What goes where

- Sound never leaves the computer.
- Google gets the text of the phrase and short names of the buttons in the active window. Simple commands are not sent. To turn it off: `[gemini] enabled = false`; to send only the phrase: `screen = "off"`.
- If the microphone stays on, this applies to **everything it hears**, including other people's conversations: the model decides from the text whether you were talking to VibeDive. While you hold the key, nothing extra is sent.
- In `buttons` and `all` modes, names and descriptions of learned commands also go to Google with the phrase: this is how VibeDive recognizes a request said in other words.
- “Go to the site …” with an unknown name goes through a DuckDuckGo search.
- By default `~/.local/state/vibedive/vibedive.log` and `diary-en.jsonl` next to it record phrases. Evolution can send recent diary entries to Claude. Set `log_phrases = false` at the top of the configuration and run `vibedive restart` to log phrase lengths instead and disable diary reads, writes and in-memory history. Old files stay on disk. This does not disable active conversations, saved commands or requests to online services.
- Claude gets the phrases, a screenshot and button names when a task needs more than one command.
- A phrase with marks doesn't go to Google: Claude gets it together with the screenshot. If the request is for Claude Code, the screenshots are kept in `~/.cache/mark/sent` for 7 days.
- The Gemini key is in the `src/.env` file.

## Testing

From `src/`, run unit tests first. The voice tests require the corresponding models and a hidden Hyprland desktop. They may use your Claude account.

```bash
tests/run.sh                                     # unit tests for both languages, sequentially
tests/nest.sh start; eval "$(tests/nest.sh env)"
.venv/bin/python tests/try_en.py quick           # English; also: fast, pilot, claude, misc, learn, evo
.venv/bin/python tests/e2e.py quick              # Russian; the other groups are listed in the file
tests/nest.sh stop
```

One group takes up to 1.5 GB, so run them one at a time. If memory is short, a group refuses to start.
