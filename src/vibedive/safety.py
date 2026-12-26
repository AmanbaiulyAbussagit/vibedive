"""What must not be done silently: sending, deleting, paying, commands in a terminal, passwords."""

from __future__ import annotations

import re

from .lang import tr

RISKS = [
    ("pay", r"оплат|купить|покупк|оформить заказ|заказать|перевести деньг|подтвердить (?:плат|оплат|заказ|перевод)|пополнить|\bpay\b|\bbuy\b|checkout|place (?:the |your )?order|order now|purchase|transfer|donate|top up|send money|confirm (?:the )?(?:payment|order)"),
    ("delete", r"удал|стереть|очистить (?:все|корзин|истори)|уничтож|форматир|сбросить (?:настройк|все|данн)|\bdelete\b|\bremove\b|\berase\b|discard|\bwipe\b|\breset\b|uninstall|empty (?:the )?(?:trash|bin)|clear (?:all|history|data|brows)"),
    ("send", r"отправ|опубликов|разместить|поделиться|\bsend\b|\bsubmit\b|\bpublish\b|\bpost\b|\btweet\b|\bshare\b"),
    ("account", r"выйти из (?:аккаунт|системы|профил)|\blog ?out\b|\bsign ?out\b|отписаться|unsubscribe|подписать договор|отозвать|деактивир|\bmerge\b|слить (?:ветк|запрос)|\bdeploy\b|deactivate|\brevoke\b"),
]
SHELLS = re.compile(r"kitty|alacritty|^foot|ghostty|wezterm|konsole|terminal|ptyxis|kgx|gnome\.console|xterm|rxvt|^st(?:-|$)|tilix|^rio$|^warp|blackbox")
CHATS = re.compile(r"telegram|whatsapp|discord|slack|signal|viber|messenger|element|vesktop|вконтакте", re.I)
SEARCHY = r"поиск|найти|искать|search|find|адрес|address|url|запрос|query|фильтр|filter"
MESSAGE = r"сообщени|message|коммент|comment|ответ|reply|напишите|write|чат|chat|письм|мысл|what.s happening"


def risk_of(label: str) -> str:
    """The kind of risk from the label of a button, or ''."""
    low = (label or "").lower().replace("ё", "е")
    if len(low) > 90:                      # the long text of an email or a link is not a button
        return ""
    return next((k for k, p in RISKS if re.search(p, low)), "")


def question(kind: str, label: str, what: str = "") -> str:
    what = re.sub(r"[.?](?=[»”\"]$)", "", what.strip(" .?"))      # “…at five.”? — the full stop inside the quotes is not needed
    if what:
        return what[0].upper() + what[1:] + "?"
    return tr(f"Нажать «{label}»?", f"Click “{label}”?")


def is_terminal(app: str) -> bool:
    return bool(SHELLS.search(app.lower()))


def enter_risk(app: str, field_name: str, typed: str, terminal: bool, blind: bool = False) -> str:
    """Is Enter dangerous: a command in a terminal, a message in a chat. blind: it is not known where the cursor is, the app does not say."""
    typed = typed.strip()[:120]
    if terminal:
        return tr("Выполнить в терминале", "Run in the terminal") + f": {typed}" if typed else tr("Нажать Enter в терминале", "Press Enter in the terminal")
    if blind and not field_name:
        return tr(f"Нажать Enter после «{typed}»", f"Press Enter after “{typed}”") if typed else ""
    low = (field_name or "").lower().replace("ё", "е")
    if re.search(SEARCHY, low):
        return ""
    if re.search(MESSAGE, low):
        return tr("Отправить", "Send") + f": {typed}" if typed else tr("Отправить", "Send it")
    return ""
