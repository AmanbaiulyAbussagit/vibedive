"""Region-specific aliases, separate from the general English vocabulary."""

SITES = [
    ("https://vk.com", "VK", ["vk", "vkontakte"]),
    ("https://ya.ru", "Yandex", ["yandex"]),
    ("https://music.yandex.ru", "Yandex Music", ["yandex music"]),
    ("https://www.kinopoisk.ru", "Kinopoisk", ["kinopoisk", "kino poisk"]),
    ("https://kaspi.kz/shop", "Kaspi", ["kaspi", "caspi", "kaspi shop"]),
    ("https://2gis.kz", "2GIS", ["2gis", "two gis", "2 gis", "double gis"]),
    ("https://www.olx.kz", "OLX", ["olx"]),
    ("https://www.wildberries.ru", "Wildberries", ["wildberries", "wild berries"]),
    ("https://www.ozon.ru", "Ozon", ["ozon"]),
    ("https://hh.kz", "hh.kz", ["headhunter", "head hunter"]),
]
SEARCH = {
    "2gis": (r"(?:2|two|double) gis", "https://2gis.kz", "https://2gis.kz/search/{}"),
    "kaspi": (r"[kc]aspi", "https://kaspi.kz/shop", "https://kaspi.kz/shop/search/?text={}"),
    "wildberries": (r"wild ?berries", "https://www.wildberries.ru", "https://www.wildberries.ru/catalog/0/search.aspx?search={}"),
    "ozon": (r"ozone?", "https://www.ozon.ru", "https://www.ozon.ru/search/?text={}"),
    "olx": (r"olx", "https://www.olx.kz", "https://www.olx.kz/list/q-{}/"),
    "kinopoisk": (r"kino ?poisk", "https://www.kinopoisk.ru", "https://www.kinopoisk.ru/index.php?kp_query={}"),
    "music": (r"yandex music", "https://music.yandex.ru", "https://music.yandex.ru/search?text={}"),
    "hh": (r"head ?hunter", "https://hh.kz", "https://hh.kz/search/vacancy?text={}"),
    "yandex": (r"yandex", "https://ya.ru", "https://ya.ru/search/?text={}"),
}
