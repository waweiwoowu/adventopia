"""What the bot says, in both languages, and the links to Google Maps."""

from html import escape
from urllib.parse import urlencode

from random_taiwalk.places import LINES, NIGHT_MARKET, Place, Places, Station, line_of

CHINESE, ENGLISH = "zh", "en"

SAYS = {
    CHINESE: {
        "minutes": "走路約 {} 分鐘",
        "unchecked": "營業時間沒有查，出發前請看 Google 地圖。",
        "again": "🎲 再抽一站",
        "others": "🔄 換別的景點",
        "food": "🍜 附近吃什麼",
        "first": "🎲 抽一站",
        "help": "大台北 {of} 個捷運與輕軌站，值得跑一趟的有 {worth} 個。我抽一站，附上走路 15 分鐘內的景點。"
        "🌙 是夜市。\n\n"
        "/draw 抽一站\n/lang switch to English\n\n"
        "我只記得這個聊天室最近抽過的 {remembered} 站，和你選的語言。",
        "sources": "資料來源：",
        "language": "好，之後用中文。",
        "draw": "抽一個捷運站",
        "lang": "中文 / English",
        "start": "說明與資料來源",
    },
    ENGLISH: {
        "minutes": "{} min walk",
        "unchecked": "Opening hours aren't checked: look at Google Maps before you go.",
        "again": "🎲 Another station",
        "others": "🔄 Other places",
        "food": "🍜 Food nearby",
        "first": "🎲 Draw a station",
        "help": "Greater Taipei has {of} metro and light rail stations, and {worth} are worth a trip. I draw one, with "
        "places within 15 minutes on foot. 🌙 is a night market.\n\n"
        "/draw a station\n/lang 換成中文\n\n"
        "I remember only the last {remembered} stations drawn in this chat, and the language you chose.",
        "sources": "Data: ",
        "language": "OK, English from now on.",
        "draw": "Draw a metro station",
        "lang": "English / 中文",
        "start": "Help, and where the data is from",
    },
}


def language(code: str | None) -> str:
    """The one for a person's Telegram, which gives a code such as zh-hant or en. Chinese if it gives none."""
    return CHINESE if not code or code.startswith("zh") else ENGLISH


def station(station: Station, walks: list[tuple[Place, int]], language: str) -> str:
    """A draw, in Telegram's HTML."""
    says = SAYS[language]
    chinese = language == CHINESE

    def named(chosen: str, name: str) -> str:
        """In English with the Chinese name after it, which is what the signs say."""
        return escape(chosen if chinese else f"{chosen} {name}", quote=False)

    lines = []
    for code in station.codes:
        sign, *names = LINES[line_of(code)]
        lines.append(f"{sign} {names[0 if chinese else 1]} {code}")
    places = []
    for place, minutes in walks:
        moon = "🌙 " if place.kind == NIGHT_MARKET else ""
        name = named(place.name if chinese else place.english, place.name)
        places.append(f'{moon}<a href="{escape(on_the_map(place))}">{name}</a> · {says["minutes"].format(minutes)}')
    title = f"🚇 <b>{named(station.name if chinese else station.english, station.name)}</b>"
    return "\n".join([title, *lines, "", *places, "", f"<i>{says['unchecked']}</i>"])


def about(places: Places, remembered: int, language: str) -> str:
    """The help, which also credits the data as its licences ask."""
    says = SAYS[language]
    help = says["help"].format(of=places.of, worth=len(places.stations), remembered=remembered)
    name = "name" if language == CHINESE else "english"
    credits = [f'<a href="{escape(s["url"])}">{escape(s[name])}</a> {s["date"]}' for s in places.sources]
    return "\n".join([help, "", says["sources"] + ("、" if language == CHINESE else ", ").join([*credits, "OSRM"])])


# Google's documented links, which need no key: developers.google.com/maps/documentation/urls


def _search(words: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": words})


def on_the_map(place: Place) -> str:
    return _search(f"{place.name} {place.town}")


def food(station: Station, language: str) -> str:
    """What there is to eat around the station."""
    lines = [line for line in map(line_of, station.codes) if line not in ("A", "V", "K")]
    rail = "捷運" if lines else LINES[line_of(station.codes[0])][1]
    return _search(f"{'美食' if language == CHINESE else 'restaurants'} {rail}{station.name.removesuffix('站')}站")
