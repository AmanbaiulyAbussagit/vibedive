"""Labels on the screen: what to call an element of each kind and how the same button is labelled in apps in other languages."""

ROLE = {7: "check box", 8: "menu item", 11: "drop-down list", 26: "icon", 32: "list row", 33: "menu", 35: "menu item",
        37: "tab", 40: "password field", 43: "button", 44: "radio button", 45: "menu item", 51: "slider",
        52: "number field", 56: "cell", 60: "terminal", 61: "text", 62: "button", 79: "field", 88: "link", 90: "row",
        91: "item", 129: "button", 130: "switch", 29: "label", 73: "paragraph", 83: "heading", 116: "text", 27: "image"}

# An English word → how such a button is labelled in Russian apps: you can speak English to them too
OTHER = {"save": "сохранить", "send|submit": "отправить", "close": "закрыть", "cancel|dismiss": "отмена|отменить", "undo": "отменить", "search|find": "поиск|найти|искать",
         "settings?|preferences|options": "настройки|параметры", "(?:sign|log) ?in": "войти|вход", "next|continue": "далее|продолжить", "back|previous": "назад", "delete|remove": "удалить",
         "reply": "ответить", "compose|(?:new|write) (?:email|mail|message)|write": "написать", "download": "скачать|загрузить", "subscribe|follow": "подписаться", "like": "нравится",
         "share": "поделиться", "comments?": "комментарии|комментировать", "(?:main )?menu": "меню|главное меню", "home": "главная|домой", "(?:my )?profile|account": "профиль|аккаунт",
         "copy": "копировать|скопировать", "paste": "вставить", "cut": "вырезать", "edit": "изменить|правка|редактировать", "add": "добавить", "create|new": "создать|новый", "open": "открыть",
         "refresh|reload|update": "обновить", "play": "воспроизвести|играть", "pause": "пауза", "mute|unmute|sound|volume": "звук|выключить звук|включить звук",
         "full ?screen": "во весь экран|полный экран", "accept(?: all)?|agree": "принять|принять все|согласен", "decline|reject(?: all)?": "отклонить|отклонить все", "hide": "скрыть",
         "(?:show )?more": "ещё|показать ещё", "yes": "да", "no": "нет", "ok": "ок", "help": "помощь|справка", "(?:log|sign) ?out|exit|quit": "выйти|выход", "done|finish": "готово", "apply": "применить",
         "downloads?": "загрузки", "history": "история", "bookmarks?": "закладки", "notifications?": "уведомления", "file": "файл", "view": "вид", "insert": "вставка", "format": "формат",
         "tools": "инструменты|сервис", "window": "окно", "print": "печать", "select all": "выделить все", "all": "все", "today": "сегодня", "photos?": "фото", "music": "музыка", "videos?": "видео",
         "documents?": "документы", "messages?": "сообщения", "calls?": "звонки", "contacts?": "контакты", "chats?": "чаты", "archive": "архив", "forward": "переслать", "attach": "прикрепить",
         "inbox": "входящие", "sent": "отправленные", "drafts?": "черновики", "spam|junk": "спам", "trash|bin": "корзина", "favorites?": "избранное"}

# “the email from Anna”: the screen simply says “Anna”
OF = r"^(?:the |an? |my )?(?:(?:e ?)?mail|letter|messages?|chat|conversation|dialog|thread|file|folder|video|clip|channel|group|contact|section|article|page|post|product|item|song|track|button|link|tab|icon|card|picture|photo)(?: (?:from|with|about|by|of|called|named|for|titled|in|to))? (?:the )?"
