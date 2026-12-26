"""What apps, sites, folders and projects are called."""

import re

from . import regional

# The key is the beginning of the .desktop name or of the window class.
APP_ALIASES = {
    "brave-origin": ["browser", "web browser", "brave", "internet"],
    "brave-browser": ["browser", "web browser", "brave", "internet"],
    "google-chrome": ["browser", "web browser", "chrome", "google chrome", "internet"],
    "chromium": ["browser", "web browser", "chromium", "internet"],
    "kitty": ["terminal", "console", "command line", "shell", "kitty"],
    "files": ["files", "file manager", "file explorer", "explorer", "finder"],
    "org.gnome.Nautilus": ["files", "file manager", "file explorer", "explorer", "finder"],
    "org.gnome.Calculator": ["calculator", "calc"],
    "org.gnome.TextEditor": ["text editor", "notepad", "editor"],
    "org.gnome.DiskUtility": ["disks"],
    "org.gnome.Loupe": ["image viewer", "photo viewer"],
    "org.gnome.Papers": ["document viewer", "pdf viewer", "pdf reader"],
    "org.pulseaudio.pavucontrol": ["sound settings", "audio settings", "volume control", "mixer"],
    "org.gnome.seahorse.Application": ["passwords and keys"],
    "blueman-manager": ["bluetooth", "bluetooth settings"],
    "nm-connection-editor": ["network settings", "network"],
    "btop": ["system monitor", "task manager", "activity monitor"],
    "mpv": ["media player", "video player", "player", "mpv"],
    "wallpaper-editor": ["wallpaper", "wallpapers", "wallpaper editor"],
    "ai.storyteller.wordcraft": ["word", "wordcraft"],
    "ai.storyteller.gridcraft": ["excel", "spreadsheets", "gridcraft"],
    "ai.storyteller.deckcraft": ["powerpoint", "presentations", "slides", "deckcraft"],
    "ai.storyteller.photocraft": ["photoshop", "photo editor", "photocraft"],
    "ai.storyteller.craft-anything": ["craft", "craft anything"],
    "libreoffice-writer": ["word", "writer"],
    "libreoffice-calc": ["excel", "spreadsheets"],
    "libreoffice-impress": ["powerpoint", "presentations"],
    "antigravity": ["antigravity", "anti gravity"],
    "timeshift-gtk": ["backups", "timeshift", "time shift"],
    "org.kde.ark": ["archive manager", "archiver"],
    "scrcpy": ["phone screen"],
    "anomaly.hex": ["hex"],
    "org.telegram.desktop": ["telegram"],
    "obsidian": ["obsidian", "notes"],
    "discord": ["discord"],
    "steam": ["steam"],
    "spotify": ["spotify"],
    "firefox": ["firefox", "fire fox"],
    "code": ["vs code", "vscode", "visual studio code", "visual studio"],
}
SITES = [
    ("https://www.youtube.com", "YouTube", ["youtube"]),
    ("https://www.google.com", "Google", ["google", "google search"]),
    ("https://mail.google.com", "Gmail", ["gmail", "mail", "email", "emails", "inbox", "google mail"]),
    ("https://github.com", "GitHub", ["github", "git hub"]),
    ("https://www.facebook.com", "Facebook", ["facebook"]),
    ("https://www.instagram.com", "Instagram", ["instagram", "insta"]),
    ("https://www.tiktok.com", "TikTok", ["tiktok", "tik tok"]),
    ("https://x.com", "X", ["twitter", "x"]),
    ("https://www.linkedin.com", "LinkedIn", ["linkedin", "linked in"]),
    ("https://en.wikipedia.org", "Wikipedia", ["wikipedia", "wiki"]),
    ("https://www.google.com/maps", "Google Maps", ["maps", "google maps", "map"]),
    ("https://translate.google.com", "Google Translate", ["translator", "google translate", "translate"]),
    ("https://chatgpt.com", "ChatGPT", ["chatgpt", "chat gpt"]),
    ("https://claude.ai", "claude.ai", ["claude ai", "claude website", "claude dot ai"]),
    ("https://gemini.google.com", "Gemini", ["gemini"]),
    ("https://www.netflix.com", "Netflix", ["netflix"]),
    ("https://www.twitch.tv", "Twitch", ["twitch"]),
    ("https://open.spotify.com", "Spotify", ["spotify"]),
    ("https://www.reddit.com", "Reddit", ["reddit"]),
    ("https://web.telegram.org/k/", "Telegram", ["telegram"]),
    ("https://web.whatsapp.com", "WhatsApp", ["whatsapp", "whats app"]),
    ("https://discord.com/app", "Discord", ["discord"]),
    ("https://app.slack.com", "Slack", ["slack"]),
    ("https://www.notion.so", "Notion", ["notion"]),
    ("https://www.pinterest.com", "Pinterest", ["pinterest"]),
    ("https://stackoverflow.com", "Stack Overflow", ["stack overflow"]),
    ("https://news.ycombinator.com", "Hacker News", ["hacker news"]),
    ("https://www.amazon.com", "Amazon", ["amazon"]),
    ("https://www.ebay.com", "eBay", ["ebay", "e bay"]),
    ("https://aliexpress.com", "AliExpress", ["aliexpress", "ali express"]),
    ("https://drive.google.com", "Google Drive", ["google drive"]),
    ("https://docs.google.com/document", "Google Docs", ["google docs", "google documents"]),
    ("https://sheets.google.com", "Google Sheets", ["google sheets", "google spreadsheets"]),
    ("https://calendar.google.com", "Google Calendar", ["calendar", "google calendar"]),
    ("https://photos.google.com", "Google Photos", ["google photos"]),
    ("https://www.google.com/search?q=weather", "Weather", ["weather", "weather forecast", "forecast"]),
    ("https://www.google.com/search?q=usd+exchange+rate", "Exchange rate", ["exchange rate", "exchange rates", "currency rates", "dollar rate"]),
]
# Sites with their own search: key → (what people say in “search … for …”, the home page, the address of the search)
SEARCH = {
    "youtube": (r"youtube", "https://www.youtube.com", "https://www.youtube.com/results?search_query={}"),
    "maps": (r"(?:the )?(?:google )?maps?", "https://www.google.com/maps", "https://www.google.com/maps/search/{}"),
    "wiki": (r"wikipedia|wiki", "https://en.wikipedia.org", "https://en.wikipedia.org/w/index.php?search={}"),
    "github": (r"github", "https://github.com", "https://github.com/search?q={}"),
    "amazon": (r"amazon", "https://www.amazon.com", "https://www.amazon.com/s?k={}"),
    "ebay": (r"e ?bay", "https://www.ebay.com", "https://www.ebay.com/sch/i.html?_nkw={}"),
    "aliexpress": (r"ali ?express", "https://aliexpress.com", "https://www.aliexpress.com/wholesale?SearchText={}"),
    "netflix": (r"netflix", "https://www.netflix.com", "https://www.netflix.com/search?q={}"),
    "spotify": (r"spotify", "https://open.spotify.com", "https://open.spotify.com/search/{}"),
    "reddit": (r"reddit", "https://www.reddit.com", "https://www.reddit.com/search/?q={}"),
    "images": (r"(?:google )?images", "https://images.google.com", "https://www.google.com/search?udm=2&q={}"),
    "google": (r"google|(?:the )?(?:internet|web|browser)|online", "https://www.google.com", "https://www.google.com/search?q={}"),
}
SITES.extend(regional.SITES)
SEARCH.update(regional.SEARCH)
FOLDERS = [                        # the name of the folder in user-dirs.dirs
    ("DOWNLOAD", ["downloads", "downloads folder"]), ("DOCUMENTS", ["documents", "documents folder"]),
    ("PICTURES", ["pictures", "photos", "images", "pictures folder"]),
    ("PICTURES/Screenshots", ["screenshots", "screenshots folder"]), ("PICTURES/Скриншоты", ["screenshots", "screenshots folder"]), ("VIDEOS", ["videos", "videos folder"]),
    ("MUSIC", ["music folder"]), ("PROJECTS", ["projects", "projects folder"]), ("", ["home folder", "home directory", "home", "files", "file manager"]),
]

# ── Claude Code projects and sessions ──
SAID: dict[str, str] = {}                                  # how the names of folders are said, when it is not the way they are written
CLOD = re.compile(r"[ksg]l(?:ou|au|o|u|a|afe)[tn]")        # claude, cloud, clod, clawed: after sessions.fold()
PROJECT_JUNK = re.compile(r"\b(?:projects?|folders?|the|my|our|a|in|on|of|for|called|named)\b")      # extra words in the name of a project
SESSION_JUNK = re.compile(r"^(?:(?:that|which|where|what|we|i|you|was|were|is|did|had|made|doing|working|worked|discussed|talked|talking|about|on|with|in|of|from|for|called|named|"
                          r"titled|the|a|my|our|this|project|claude) )+")      # and in the name of a session
