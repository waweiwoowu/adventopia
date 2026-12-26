"""What the bot says, in both languages, and the links to maps and notices."""

import math
import re
from collections.abc import Sequence
from datetime import date, datetime
from html import escape, unescape
from urllib.parse import urlencode

from adventopia.draw import HIKES_REMEMBERED, REMEMBERED, Outing
from adventopia.hikes import End, Hike, Hikes, Point, Stop
from adventopia.outside import PARK_NOTICES, Notice
from adventopia.places import LINES, NIGHT_MARKET, Place, Places, Station, line_of
from adventopia.trip import Trip, Visit

CHINESE, ENGLISH = "zh", "en"

SAYS = {
    CHINESE: {
        "minutes": "走路約 {} 分鐘",
        "unchecked": "營業時間沒有查，出發前請看 Google 地圖。",
        "again": "🎲 再抽一站",
        "others": "🔄 換別的景點",
        "food": "🍜 附近吃什麼",
        "not_us": "🚫 不適合我們",
        "undo": "↩️ 已排除，復原",
        "exclude": "🚫 {}",
        "exclude_station": "🚫 整站：{}",
        "include": "↩️ 復原：{}",
        "return": "⬅️ 返回",
        "excluded": "好，這個聊天室不會再抽到「{}」。",
        "excluded_too": "這站也不會了：剩下的景點不值得專程跑一趟。",
        "included": "好，「{}」會再出現。",
        "none_left": "這站的景點你們都排除了。",
        "only_excluded": "現在能抽的，都是你們說不適合的。到它們的訊息按 ↩️，就會再出現。",
        "first": "🎲 抽一站",
        "help": "🎲 大台北 {of} 個捷運與輕軌站，值得跑一趟的有 {worth} 個。我抽一站，附上走路 15 分鐘內的景點。"
        "🌙 是夜市。\n"
        "⛰️ 台北市 {trails} 條登山步道裡的 {used} 條，排成 {hikes} 條捷運或公車到得了的路線。我抽一條，"
        "看氣象署的預報避開大雨，也算好最晚幾點起登，天黑前下得了山。\n"
        "🧭 半日遊：一站裡的一兩個景點，加上吃的，不排時間，只說幾點關門、幾點日落。\n"
        "🚫 按「不適合我們」，那一站、那個景點或那座山，這個聊天室就不會再抽到。按 ↩️ 復原。\n\n"
        "/draw 抽一站\n/hike 抽一座山\n/trip 抽半日遊\n/lang switch to English\n\n"
        "我只記得這個聊天室最近抽過的 {remembered} 站和 {hikes_remembered} 座山、你們說不適合的，還有你選的語言。",
        "sources": "資料來源：",
        "language": "好，之後用中文。",
        "draw": "抽一個捷運站",
        "hike": "抽一座山",
        "lang": "中文 / English",
        "start": "說明與資料來源",
        "first_hike": "⛰️ 抽一座山",
        "again_hike": "🎲 再抽一座山",
        "route": "🗺 看路線",
        "there": "🚇 怎麼去",
        "retry": "⛰️ 再試一次",
        "no_forecast": "現在讀不到氣象署的預報，不知道會不會下大雨，所以先不抽山。",
        "no_hike": "到後天都沒有合適的山：可能有雷雨或大雨，或步道剛有公告。",
        "today": "📅 <b>{day}</b>",
        "later": "📅 {why}，所以排在<b>{day}</b>",
        "on_today": "今天{}",
        "on_tomorrow": "明天{}",
        "on_both": "今明兩天都{}",
        "and": "，",
        "not_dark": "來不及在天黑前下山",
        "not_rain": "很可能下雨",
        "not_storm": "可能有雷雨或大雨",
        "not_warning": "有氣象署的警特報",
        "not_closed": "步道還沒開放",
        "by": "🕘 最晚 <b>{last}</b> 起登，",
        "between": "🕘 等雨過，<b>{first}</b> 到 <b>{last}</b> 之間起登，",
        "before_dark": "天黑前下山（日落 {sunset}）",
        "before_rain": "{down} 前下山：之後很可能下雨",
        "before_storm": "{down} 前下山：之後可能有雷雨或大雨",
        "before_warning": "{down} 前下山：之後有氣象署的警特報",
        "rain": "🌧 降雨機率 {}",
        "look_again": '（<a href="{}">預報</a>會變，當天再看一次）',
        "wet": "☔ 到後天都很可能下雨（沒有雷雨，也沒有大雨特報）。要去就帶雨具，石階和木棧道會滑。",
        "go": "去：{}",
        "walk": "走：{}",
        "back": "回：{}",
        "every": "約 {} 分鐘一班",
        "length": "{km} 公里 · 爬升 {up} 公尺 · 約 {time}，含休息",
        "alert": "⚠️ 氣象署：{}",
        "trail": '📋 步道是否開放沒有查，出發前請看<a href="{}">大地處的公告</a>',
        "unnamed": "（最近幾則沒提到這裡）。",
        "unread": "（我現在讀不到）。",
        "named": "。{day} 有一則提到這裡：{title}",
        "park": '有一段在陽明山國家公園，也請看<a href="{}">園方的公告</a>',
        "unnamed_park": "（近半年的沒提到這些步道）。",
        "trip": "抽半日遊",
        "first_trip": "🧭 抽半日遊",
        "again_trip": "🎲 再抽半日遊",
        "retry_trip": "🧭 再試一次",
        "half_day": "半日遊：{}",
        "too_late": "今天太晚了",
        "opens": "{} 才開",
        "closes": "{} 關門",
        "sunset": "日落 {}",
        "unknown": "查不到營業時間",
        "eat": "附近吃點東西",
        "loose": "順序隨意，先關的排在前面。",
        "googled": "營業時間與餐廳來自 Google Maps，出發前再看一次。",
        "no_trip": "抽了幾站，這段時間都沒有開著的景點。",
    },
    ENGLISH: {
        "minutes": "{} min walk",
        "unchecked": "Opening hours aren't checked: look at Google Maps before you go.",
        "again": "🎲 Another station",
        "others": "🔄 Other places",
        "food": "🍜 Food nearby",
        "not_us": "🚫 Not for us",
        "undo": "↩️ Excluded: undo",
        "exclude": "🚫 {}",
        "exclude_station": "🚫 The station: {}",
        "include": "↩️ Undo: {}",
        "return": "⬅️ Back",
        "excluded": "OK, this chat won't get {} again.",
        "excluded_too": " Nor this station: what's left there isn't worth a trip.",
        "included": "OK, {} can come up again.",
        "none_left": "None of this station's places are for you.",
        "only_excluded": "All that would do now is what you said isn't for you. Tap ↩️ on its message to get it back.",
        "first": "🎲 Draw a station",
        "help": "🎲 Greater Taipei has {of} metro and light rail stations, and {worth} are worth a trip. I draw one, "
        "with places within 15 minutes on foot. 🌙 is a night market.\n"
        "⛰️ {used} of Taipei's {trails} trails make {hikes} hikes that you reach by metro or bus. I draw one, keep it "
        "out of heavy rain by the weather office's forecast, and say when to start to be down before dark.\n"
        "🧭 Half a day out is one or two places at a station and something to eat, without a timetable: I only say "
        "what closes when, and when the sun sets.\n"
        "🚫 Tap “Not for us”, and this chat never gets that station, place or hike again. ↩️ undoes it.\n\n"
        "/draw a station\n/hike a hike\n/trip half a day out\n/lang 換成中文\n\n"
        "I remember only the last {remembered} stations and {hikes_remembered} hikes drawn in this chat, what "
        "isn't for it, and the language you chose.",
        "sources": "Data: ",
        "language": "OK, English from now on.",
        "draw": "Draw a metro station",
        "hike": "Draw a hike",
        "lang": "English / 中文",
        "start": "Help, and where the data is from",
        "first_hike": "⛰️ Draw a hike",
        "again_hike": "🎲 Another hike",
        "route": "🗺 The route",
        "there": "🚇 Getting there",
        "retry": "⛰️ Try again",
        "no_forecast": "I can't read the weather office's forecast right now. It could pour for all I know, so I draw "
        "no hike.",
        "no_hike": "No hike will do until the day after tomorrow: there may be thunder or heavy rain, or its trails "
        "have a new notice.",
        "today": "📅 <b>{day}</b>",
        "later": "📅 {why}, so it's for <b>{day}</b>",
        "on_today": "{} today",
        "on_tomorrow": "{} tomorrow",
        "on_both": "{} today and tomorrow",
        "and": ", and ",
        "not_dark": "it's too late to be down before dark",
        "not_rain": "rain is likely",
        "not_storm": "there may be thunder or heavy rain",
        "not_warning": "there's a weather warning",
        "not_closed": "the trail is still closed",
        "by": "🕘 Start walking by <b>{last}</b>, to be down ",
        "between": "🕘 Once the rain is over, start walking between <b>{first}</b> and <b>{last}</b>, to be down ",
        "before_dark": "before dark (sunset {sunset})",
        "before_rain": "by {down}: after that, rain is likely",
        "before_storm": "by {down}: after that, there may be thunder or heavy rain",
        "before_warning": "by {down}: after that, there's a weather warning",
        "rain": "🌧 Chance of rain {}",
        "look_again": ' (look at <a href="{}">the forecast</a> again that day)',
        "wet": "☔ Rain is likely until the day after tomorrow (no thunder, and no heavy rain warning). If you go, "
        "take rain gear: steps and boardwalks get slippery.",
        "go": "Go: {}",
        "walk": "Walk: {}",
        "back": "Back: {}",
        "every": "about every {} min",
        "length": "{km} km · {up} m up · about {time} with breaks",
        "alert": "⚠️ Weather office: {}",
        "trail": "📋 Nobody checked whether the trail is open: before you go, look at "
        '<a href="{}">the city\'s notices</a>',
        "unnamed": " (the latest few don't mention it).",
        "unread": " (I can't read them right now).",
        "named": ". One of {day} mentions it: {title}",
        "park": 'Part of it is in Yangmingshan National Park: look at <a href="{}">the park\'s notices</a> too',
        "unnamed_park": " (those of the last six months don't mention these trails).",
        "trip": "Draw half a day out",
        "first_trip": "🧭 Draw half a day out",
        "again_trip": "🎲 Another half day",
        "retry_trip": "🧭 Try again",
        "half_day": "Half a day at {}",
        "too_late": "It's too late today",
        "opens": "opens at {}",
        "closes": "closes at {}",
        "sunset": "sunset {}",
        "unknown": "hours unknown",
        "eat": "Something to eat nearby",
        "loose": "In any order: what closes first is at the top.",
        "googled": "Hours and restaurants are from Google Maps: look again before you go.",
        "no_trip": "I drew a few stations, and nothing there is open at that time.",
    },
}
ALERTS = {"陸上強風特報": "strong wind advisory", "濃霧特報": "dense fog advisory"}  # the others rule a hike out
WEATHER_OFFICE = "https://opendata.cwa.gov.tw"
FORECAST = "https://www.cwa.gov.tw/V8/{}/W/County/County.html?CID=63"  # Taipei's; C is the Chinese page, E the English
CITY = "https://www.geo.gov.taipei/"
CITY_NOTICES = f"{CITY}News.aspx?n=AFC545DE0EBF76A8&sms=78D644F2755ACCAA"
PARK_SITE = "https://www.ymsnp.gov.tw/ch"
UNDER_A_PICTURE = 1024


def language(code: str | None) -> str:
    """The one for a person's Telegram, which gives a code such as zh-hant or en. Chinese if it gives none."""
    return CHINESE if not code or code.startswith("zh") else ENGLISH


def station(station: Station, walks: list[tuple[Place, int]], language: str) -> str:
    """A draw, in Telegram's HTML."""
    says, lines = SAYS[language], _lines(station, language)
    places = []
    for place, minutes in walks:
        moon = "🌙 " if place.kind == NIGHT_MARKET else ""
        name = _link(on_the_map(place), _named(place, language))
        places.append(f"{moon}{name} · {says['minutes'].format(minutes)}")
    title = f"🚇 <b>{_named(station, language)}</b>"
    if not places:
        return "\n".join([title, *lines, "", says["none_left"]])
    return "\n".join([title, *lines, "", *places, "", f"<i>{says['unchecked']}</i>"])


def trip(trip: Trip, language: str) -> str:
    """Half a day out, in Telegram's HTML."""
    says, chinese = SAYS[language], language == CHINESE

    def when(visit: Visit) -> list[str]:
        clocks = (("opens", visit.opens), ("sunset", visit.sunset), ("closes", visit.closes))
        said = [says[what].format(f"<b>{clock:%H:%M}</b>") for what, clock in clocks if clock is not None]
        return said if visit.known or not trip.googled else [*said, says["unknown"]]

    ideas = []
    for place, minutes, visit in trip.sights:
        moon = "🌙 " if place.kind == NIGHT_MARKET else ""
        name = _link(on_the_map(place), _named(place, language))
        ideas.append((visit.until, " · ".join([f"{moon}{name}", says["minutes"].format(minutes), *when(visit)])))
    if trip.meal is not None:
        restaurant, visit = trip.meal
        kind = _safe(restaurant.kind if chinese else restaurant.kind_english)
        meal = [f"🍜 {_link(restaurant.link, _safe(restaurant.name))}", kind, *when(visit)]
        ideas.append((visit.until, " · ".join(meal)))
        ideas.sort(key=lambda idea: idea[0])  # it may close before the sights do
    elif not trip.market:
        ideas.append((datetime.max, f"🍜 {_link(food(trip.station, language), says['eat'])}"))

    day = _day(trip.start.date(), trip.today, language)
    title = says["half_day"].format(f"<b>{_named(trip.station, language)}</b>")
    parts = [
        [f"🧭 {title}", *_lines(trip.station, language)],
        [
            says["today"].format(day=day)
            if trip.start.date() == trip.today
            else says["later"].format(why=says["too_late"], day=day)
        ],
        [idea for _, idea in ideas],
        [says["loose"], f"<i>{says['googled' if trip.googled else 'unchecked']}</i>"],
    ]
    return "\n\n".join("\n".join(part) for part in parts)


def hike(outing: Outing, language: str) -> str:
    """A hike, in Telegram's HTML: what, when, how, and what nobody checked."""
    says, hike, window = SAYS[language], outing.hike, outing.window
    chinese = language == CHINESE

    chances = " · ".join(f"{start:%H}–{end:%H} {chance}%" for start, end, chance in window.rain)
    when = [
        says["later" if outing.skipped else "today"].format(
            why=_why(outing.skipped, language), day=_day(window.day, outing.today, language)
        ),
        says["between" if window.waits else "by"].format(first=f"{window.first:%H:%M}", last=f"{window.last:%H:%M}")
        + says[f"before_{window.before}"].format(sunset=f"{window.sunset:%H:%M}", down=f"{window.down:%H:%M}"),
        says["rain"].format(chances)
        + (says["look_again"].format(FORECAST.format("C" if chinese else "E")) if outing.skipped else ""),
    ]
    if outing.wet:
        when.append(says["wet"])
    for alert in outing.alerts:
        words = alert.name if chinese else f"{ALERTS.get(alert.name, '')} {alert.name}".strip()
        when.append(says["alert"].format(_safe(words)))

    names = [_link(_pin(stop.at), _named(stop, language)) for stop in hike.via if stop.name]
    time = _time(hike.minutes, chinese)
    how = [
        says["go"].format(_ride(hike.start, language, there=True)),
        says["walk"].format(" → ".join(names)),
        says["back"].format(_ride(hike.end, language, there=False)),
        says["length"].format(km=f"{hike.metres / 1000:.1f}", up=round(hike.up, -1), time=time),
    ]
    if hike.note:
        how.append(f"⚠️ {_safe(hike.note if chinese else hike.note_english)}")

    def told(notices: Sequence[Notice] | None, site: str, page: str, unnamed: str) -> str:
        if not notices:
            return says["unread" if notices is None else unnamed]
        newest = notices[0]
        link = newest.link if newest.link.startswith(site) else page
        posted = f"{newest.date.month}/{newest.date.day}" if chinese else f"{newest.date.day} {newest.date:%b}"
        return says["named"].format(day=posted, title=_link(link, _safe(newest.title)))

    open_ = [says["trail"].format(_safe(CITY_NOTICES)) + told(outing.notices, CITY, CITY_NOTICES, "unnamed")]
    if hike.park:
        open_.append(says["park"].format(PARK_NOTICES) + told(outing.park, PARK_NOTICES, PARK_NOTICES, "unnamed_park"))

    title = f"⛰️ <b>{_named(hike, language)}</b>"
    parts = [[title, _safe(hike.why if chinese else hike.why_english)], when, how, open_]
    return "\n\n".join("\n".join(part) for part in parts)


def fits_under_a_picture(text: str) -> bool:
    """Telegram takes 1,024 characters there, without the tags, and 4,096 in a message without a picture. An emoji may
    count as two."""
    return len(unescape(re.sub(r"<[^>]+>", "", text)).encode("utf-16-le")) // 2 <= UNDER_A_PICTURE


def about(places: Places, hikes: Hikes, language: str) -> str:
    """The help, which also credits the data as its licences ask."""
    says = SAYS[language]
    help = says["help"].format(
        of=places.of,
        worth=len(places.stations),
        trails=hikes.of,
        used=len({trail for hike in hikes.hikes.values() for trail in hike.trails}),
        hikes=len(hikes.hikes),
        remembered=REMEMBERED,
        hikes_remembered=HIKES_REMEMBERED,
    )
    chinese = language == CHINESE
    sources = {source["url"]: source for source in (*places.sources, *hikes.sources)}  # both have the map
    credits = [
        f"{_link(source['url'], _safe(source['name' if chinese else 'english']))} {source['date']}"
        for source in sources.values()
    ]
    credits += [
        _link(WEATHER_OFFICE, "中央氣象署" if chinese else "Central Weather Administration"),
        _link(PARK_SITE, "陽明山國家公園管理處" if chinese else "Yangmingshan National Park Headquarters"),
        "OSRM",
        "Google Maps",
    ]
    return "\n".join([help, "", says["sources"] + ("、" if chinese else ", ").join(credits)])


def name(thing: Station | Place | Hike, language: str) -> str:
    """For a button, which has little room: the message has the other name."""
    return thing.name if language == CHINESE else thing.english


def _safe(text: str) -> str:
    return escape(text, quote=False)


def _link(url: str, text: str) -> str:
    return f'<a href="{escape(url)}">{text}</a>'


def _named(thing: Station | Place | Hike | Stop, language: str) -> str:
    return _both(thing.name, thing.english, language)


def _both(name: str, english: str, language: str) -> str:
    """In English with the Chinese name after it, which is what the signs say."""
    return _safe(name if language == CHINESE or name == english else f"{english} {name}")


def _lines(station: Station, language: str) -> list[str]:
    signs = [(LINES[line_of(code)], code) for code in station.codes]
    return [f"{sign} {chinese if language == CHINESE else english} {code}" for (sign, chinese, english), code in signs]


def _ride(end: End, language: str, there: bool) -> str:
    """The metro station, and the bus between it and the trail if it takes one."""
    signs = "".join(dict.fromkeys(LINES[line_of(code)][0] for code in end.codes))
    metro = f"{signs} <b>{_both(end.station, end.station_english, language)}</b> {' '.join(end.codes)}"
    if not end.lines:
        return metro
    says, comma = SAYS[language], "、" if language == CHINESE else ", "
    buses = f"🚌 {comma.join(_both(name, english, language) for name, english in end.lines)}"
    stop = _link(_pin(end.at), _both(end.name, end.english, language))
    way = [metro, buses, stop] if there else [stop, buses, metro]
    return f"{' → '.join(way)} · {says['every'].format(end.every)}"


def _day(day: date, today: date, language: str) -> str:
    ahead = (day - today).days
    if language == CHINESE:
        return f"{('今天', '明天', '後天')[ahead]} {day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"
    return f"{('Today, ', 'tomorrow, ', '')[ahead]}{day:%A} {day.day} {day:%B}"


def _why(skipped: Sequence[str], language: str) -> str:
    """Why it isn't sooner: what is wrong with today, and with tomorrow."""
    says = SAYS[language]
    reasons = [says[f"not_{why}"] for why in skipped]
    if len(reasons) == 2 and reasons[0] == reasons[1]:
        why = says["on_both"].format(reasons[0])
    else:
        days = ("on_today", "on_tomorrow")[: len(reasons)]
        why = says["and"].join(says[day].format(why) for day, why in zip(days, reasons, strict=True))
    return why[:1].upper() + why[1:]


def _time(minutes: int, chinese: bool) -> str:
    hours, rest = divmod(minutes, 60)
    parts = [f"{hours} 小時" if chinese else f"{hours} h"] if hours else []
    parts += [f"{rest} 分" if chinese else f"{rest} min"] if rest else []
    return " ".join(parts)


# Google's documented links, which need no key: developers.google.com/maps/documentation/urls


def _search(words: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": words})


def _pin(at: Point) -> str:
    return _search(f"{at[0]},{at[1]}")


def on_the_map(place: Place) -> str:
    return _search(f"{place.name} {place.town}")


def food(station: Station, language: str) -> str:
    """What there is to eat around the station."""
    lines = [line for line in map(line_of, station.codes) if line not in ("A", "V", "K")]
    rail = "捷運" if lines else LINES[line_of(station.codes[0])][1]
    return _search(f"{'美食' if language == CHINESE else 'restaurants'} {rail}{station.name.removesuffix('站')}站")


def way_there(hike: Hike) -> str:
    """From wherever they are to where the walk starts, by metro and bus."""
    at = f"{hike.start.at[0]},{hike.start.at[1]}"
    return "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": at, "travelmode": "transit"})


def route(hike: Hike) -> str:
    """The walk, drawn on OpenStreetMap by BRouter. Its "shortest" follows the trails as places/hikes.py measured them,
    while Google's walk leaves them on ten of the hikes: it doesn't know those paths."""
    points = [hike.start.at, *(stop.at for stop in hike.via), hike.end.at]
    south, north = min(lat for lat, _ in points), max(lat for lat, _ in points)
    west, east = min(lon for _, lon in points), max(lon for _, lon in points)
    # The closest zoom at which all of it fits on a phone: at zoom 0, the world's 360 degrees are 256 pixels.
    wide, high = (east - west) / 300, (north - south) / math.cos(math.radians(north)) / 450
    zoom = min(16, math.floor(math.log2(360 / 256 / max(wide, high))))
    way = ";".join(f"{lon},{lat}" for lat, lon in points)
    view = f"{zoom}/{(south + north) / 2:.4f}/{(west + east) / 2:.4f}/standard"
    return f"https://brouter.de/brouter-web/#map={view}&lonlats={way}&profile=shortest"
