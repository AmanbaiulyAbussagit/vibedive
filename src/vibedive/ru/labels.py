"""Labels on the screen: what to call a kind of element and how the same button is labeled in English programs."""

ROLE = {7: "флажок", 8: "пункт меню", 11: "список", 26: "значок", 32: "строка списка", 33: "меню", 35: "пункт меню",
        37: "вкладка", 40: "поле пароля", 43: "кнопка", 44: "переключатель", 45: "пункт меню", 51: "ползунок",
        52: "число", 56: "ячейка", 60: "терминал", 61: "текст", 62: "кнопка", 79: "поле", 88: "ссылка", 90: "строка",
        91: "пункт", 129: "кнопка", 130: "переключатель", 29: "надпись", 73: "абзац", 83: "заголовок", 116: "текст", 27: "картинка"}

# A Russian word → what such a button is called in English programs
OTHER = {r"сохран\w+": "save", r"отправ\w+": "send|submit", r"закры\w+": "close", r"отмен\w+": "cancel|undo", r"поиск\w*|искать|найти": "search",
         r"настройк\w+": "settings|preferences", r"войти|вход": "sign in|log in|login", r"далее|дальше|продолжить": "next|continue",
         r"назад": "back|previous", r"удал\w+": "delete|remove", r"ответить|ответ": "reply", r"написать": "compose|new message",
         r"скача\w+|загрузить": "download", r"подписаться": "subscribe|follow", r"лайк|нравится": "like", r"поделиться": "share",
         r"комментари\w+": "comments", r"меню": "menu|main menu", r"главная|домой": "home", r"профиль": "profile|account",
         r"копировать|скопировать": "copy", r"вставить": "paste", r"изменить|редактировать|правка": "edit", r"добавить": "add",
         r"создать|новый|новая": "create|new", r"открыть": "open", r"обновить": "refresh|reload|update", r"воспроизвести|играть|пуск": "play",
         r"пауза": "pause", r"звук": "mute|unmute|volume", r"(?:на )?(?:весь|полный) экран": "full screen|fullscreen", r"принять|согласен": "accept|accept all|agree",
         r"отклонить": "decline|reject", r"скрыть": "hide", r"(?:показать )?еще": "show more|more", r"да": "yes", r"нет": "no", r"ок|окей": "ok",
         r"помощь|справка": "help", r"выход|выйти": "log out|sign out|exit|quit", r"готово": "done|finish", r"применить": "apply",
         r"загрузки": "downloads", r"история": "history", r"закладки": "bookmarks", r"уведомления": "notifications", r"файл": "file", r"вид": "view"}

# “письмо от Анны”: the screen simply says “Анна”
OF = r"^(?:письм|сообщени|чат|диалог|файл|папк|видео|ролик|канал|групп|контакт|раздел|стать|пост|товар|песн|трек|кнопк|ссылк|пункт|вкладк)\w*(?: (?:от|с|со|про|из|о|об|для|в))? "
