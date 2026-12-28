import logging
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from html import unescape
from itertools import product
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from adventopia import draw, plan, texts
from adventopia.__main__ import Discreet, owner_in
from adventopia.draw import Outing
from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY, Hike
from adventopia.hikes import load as load_hikes
from adventopia.metro import Metro, Ride, Way
from adventopia.outside import Closure, News, Notice
from adventopia.places import LINES, Place, Station, load
from adventopia.trip import Climb
from adventopia.when import TAIPEI, Alert
from tests.weather import MONDAY, forecast

MARKET = Place("1", "士林夜市", "Shilin Night Market", "night market", 3, "臺北市士林區", (25.088, 121.524))
CAFE = Place("2", "A&B <咖啡>", 'A&B "Café"', "house", 2, "臺北市士林區", (25.09, 121.526))
JIANTAN = Station("劍潭", "Jiantan", ("R15",), ((MARKET, 5), (CAFE, 15)))


def test_a_draw_in_chinese() -> None:
    lines = texts.station(JIANTAN, list(JIANTAN.walks), "zh").splitlines()
    assert lines[:3] == ["🚇 <b>劍潭</b>", "🔴 淡水信義線 R15", ""]
    assert lines[3].startswith("🌙 <a href=") and lines[3].endswith(">士林夜市</a> · 走路約 5 分鐘")
    assert lines[4].startswith("<a href=") and lines[4].endswith(">A&amp;B &lt;咖啡&gt;</a> · 走路約 15 分鐘")
    assert lines[5:] == ["", "<i>營業時間沒有查，出發前請看 Google 地圖。</i>"]


def test_a_draw_in_english_has_the_chinese_names_too() -> None:
    lines = texts.station(JIANTAN, list(JIANTAN.walks), "en").splitlines()
    assert lines[:2] == ["🚇 <b>Jiantan 劍潭</b>", "🔴 Tamsui-Xinyi Line R15"]
    assert lines[3].endswith(">Shilin Night Market 士林夜市</a> · 5 min walk")


def test_a_station_for_a_day() -> None:
    day = texts.the_day(date(2027, 1, 2), date(2026, 12, 28), "zh")
    lines = texts.station(JIANTAN, list(JIANTAN.walks), "zh", day).splitlines()
    assert lines[2:5] == ["", "📅 <b>1/2（六）</b>", ""] and "士林夜市" in lines[5]


def test_the_question_for_the_day() -> None:
    today, day = date(2026, 12, 28), date(2026, 12, 29)
    assert texts.which_day(JIANTAN, "zh") == "📅 <b>劍潭</b>，哪一天去？"
    assert (texts.which_day(None, "zh"), texts.which_day(None, "en")) == ("📅 哪一天去？", "📅 Which day?")
    assert texts.not_that_day(HIKES.hikes["hushan"], day, today, draw.NOTICED, "zh") == (
        "📅 明天 12/29（二）不適合<b>虎山</b>：步道剛有公告。換哪一天？"
    )
    assert texts.not_that_day(JIANTAN, day, today, "now", "en") == (
        "📅 Tomorrow, Tuesday 29 December won't do for <b>Jiantan 劍潭</b>: nothing there suits that time. "
        "Which other day?"
    )
    for why in ("dark", "rain", "storm", "warning", draw.CLOSED, draw.NOTICED, draw.UNREAD, "now"):
        assert all(texts.not_that_day(JIANTAN, day, today, why, language) for language in ("zh", "en"))
    assert texts.no_hike_then(day, today, "zh").startswith("📅 明天 12/29（二）沒有合適的山：")
    assert texts.no_hike_then(date(2027, 1, 2), today, "en").startswith("📅 Saturday 2 January: no hike will do.")


def test_the_plans_by_day() -> None:
    today, hushan = date(2026, 12, 28), HIKES.hikes["hushan"]
    tomorrow, day = date(2026, 12, 29), date(2027, 1, 2)
    those: list[tuple[str, date, Station | Hike | None]]
    those = [("s:R15:1+2", tomorrow, JIANTAN), ("i:hushan", day, hushan), ("o:R99:7:0", day, None)]
    assert texts.plans(those, 0, today, "zh").split("\n\n") == [
        "📌 <b>計畫</b>",
        "📅 <b>明天 12/29（二）</b>\n🧭 半日遊：劍潭",
        "📅 <b>1/2（六）</b>\n⛰️ 虎山\n❔ 資料裡已經沒有的點子",
        "<i>點一個計畫，看最新的預報、改計畫、取消，或記下去過了。</i>",
    ]
    english = texts.plans(those[:1], 3, today, "en").split("\n\n")
    assert english[1:3] == [
        "📅 <b>Tomorrow, Tuesday 29 December</b>\n🧭 Half a day at Jiantan 劍潭",
        "… and 3 more, for later days.",
    ]
    assert texts.plans([], 0, today, "zh").startswith("📌 還沒有計畫。")


def test_a_plan_whose_day_is_over_asks_whether_they_went() -> None:
    today, hushan = date(2026, 12, 28), HIKES.hikes["hushan"]
    yesterday, before = date(2026, 12, 27), date(2026, 12, 26)
    list_ = texts.plans([("i:hushan", before, hushan), ("o:R15:7:0", today, JIANTAN)], 0, today, "zh").split("\n\n")
    assert list_[1:3] == ["📅 <b>12/26（六）</b> · 去了嗎？\n⛰️ 虎山", "📅 <b>今天 12/28（一）</b>\n🚇 劍潭"]
    assert texts.did_you_go("j:hushan", yesterday, hushan, today, "zh") == (
        "⛰️ 半日遊：虎山\n\n📅 <b>昨天 12/27（日）</b>\n\n去了嗎？"
    )
    assert texts.did_you_go("o:R15:7:0", yesterday, JIANTAN, today, "en") == (
        "🚇 Jiantan 劍潭\n\n📅 <b>Yesterday, Sunday 27 December</b>\n\nDid you go?"
    )


def test_it_says_when_the_chat_was_there() -> None:
    been, hushan = date(2026, 12, 5), outing_of(replace(HIKES.hikes["hushan"], closed=None))
    chinese, english = "🏁 去過了，上次是 2026/12/5", "🏁 You've been here, last on 5 December 2026"
    for language, line in (("zh", chinese), ("en", english)):
        station = texts.station(JIANTAN, list(JIANTAN.walks), language, been=been).splitlines()
        assert station[1] == line and "R15" in station[2]
        for with_, without in (
            (texts.hike(hushan, language, been=been), texts.hike(hushan, language)),
            (texts.climb(Climb(hushan, None), language, been), texts.climb(Climb(hushan, None), language)),
        ):
            title, *others = without.splitlines()
            assert with_.splitlines() == [title, line, *others] and "🏁" not in without


def test_a_plan_on_a_button() -> None:
    hushan, day = HIKES.hikes["hushan"], date(2027, 1, 2)
    assert texts.on_a_plan("j:hushan", day, hushan, "zh") == "⛰️ 虎山 · 1/2"
    assert texts.on_a_plan("o:R15:7:0", day, JIANTAN, "en") == "🚇 Jiantan · 2 Jan"
    assert texts.on_a_plan("o:R99:7:0", day, None, "zh") == "❔ 資料裡已經沒有的點子 · 1/2"
    assert [texts.instead_of(what, "zh") for what in (JIANTAN, None)] == ["✅ 劍潭改成這個", "✅ 原本的計畫改成這個"]
    assert texts.instead_of(JIANTAN, "en") == "✅ This instead of Jiantan"
    assert texts.gone(day, date(2026, 12, 28), "zh") == "❔ 資料裡已經沒有的點子\n\n📅 <b>1/2（六）</b>"


@pytest.mark.parametrize("language", ["zh", "en"])
def test_the_longest_list_of_plans_fits_into_a_message(language: str) -> None:
    today = date(2026, 12, 28)
    longest = sorted(HIKES.hikes.values(), key=lambda hike: -len(hike.name + hike.english))[: plan.SHOWN]
    those = [(f"j:{hike.id}", today + timedelta(days=n + 1), hike) for n, hike in enumerate(longest)]
    assert len(those) == plan.SHOWN and len(texts.plans(those, 99, today, language)) <= 4096


def test_a_station_without_a_place() -> None:
    station = replace(JIANTAN, walks=())
    assert texts.station(station, [], "zh").splitlines()[2:] == ["", "走路 15 分鐘內沒有特別推薦的景點。"]
    assert texts.station(station, [], "en").endswith("There's no place that I'd recommend within 15 minutes on foot.")


def test_the_menu() -> None:
    assert [texts.sign(line, "zh") for line in LINES][:2] == ["🟤 文湖線", "🔴 淡水信義線"]
    assert texts.sign("O", "en") == "🟠 Zhonghe-Xinlu Line"
    assert texts.stations("O", "zh").startswith("<b>🟠 中和新蘆線</b>\n選一站。")
    assert (texts.on_a_button(JIANTAN, True, "zh"), texts.on_a_button(JIANTAN, False, "en")) == ("⛰️ 劍潭", "Jiantan")
    for stations in Metro(load().stations.values()).lines.values():  # no two buttons of a line say the same
        for language in ("zh", "en"):
            assert len({texts.on_a_button(one, False, language) for one in stations}) == len(stations)


def on_line(idea: str, language: str) -> str:
    """The message that LINE gets. The link must have %20 for a space: LINE would show a plus as one."""
    what: Any = load_hikes().hikes.get(idea.split(":")[1]) or load().stations[idea.split(":")[1]]
    walks = what.walks[:2] if idea[0] in "os" else ()
    before, _, text = texts.on_line(idea, date(2027, 1, 2), what, walks, language).partition("?text=")
    assert before == "https://line.me/R/share" and re.fullmatch(r"(?:[\w.~-]|%[0-9A-F]{2})+", text, re.ASCII)
    return unquote(text)


def test_a_hike_on_line() -> None:
    assert on_line("j:junjianyan", "zh").split("\n") == [
        "⛰️ 半日遊：軍艦岩–丹鳳山",
        "📅 1/2（六）",
        "",
        "整片裸露的砂岩，看得到關渡平原和大屯山。",
        "去：🔴 石牌 R19",
        "5.3 公里 · 爬升 220 公尺 · 約 2 小時 10 分，含休息",
        "🍜 下山後：新北投站附近吃點東西",
        "",
        "出發前再看一次天氣，和步道有沒有封閉。",
        "",
        "🚇 怎麼去 https://www.google.com/maps/dir/?api=1&destination=25.11461%2C121.51552&travelmode=transit",
    ]
    assert "🍜" not in on_line("i:junjianyan", "zh") and "⚠️" in on_line("i:yixuekeng", "en")


def test_a_station_on_line() -> None:
    station, half_day = (on_line(idea, "en").split("\n") for idea in ("o:R28:7:0", "s:R28:Q1+Q2"))
    assert station[:2] == ["🚇 Tamsui 淡水", "📅 Saturday 2 January"] and station[-1].startswith("Opening hours aren't")
    assert half_day[0] == "🧭 Half a day at Tamsui 淡水" and "🍜 Something to eat nearby" in half_day
    assert sum(line.endswith(" min walk") for line in station) == 2


def test_a_plan_on_line_is_as_true_on_any_later_day() -> None:
    soon = datetime.now(TAIPEI).date()
    for days, language in product(range(-1, 3), ("zh", "en")):
        text = unquote(texts.on_line("i:hushan", soon + timedelta(days), load_hikes().hikes["hushan"], (), language))
        assert not re.search("今天|明天|後天|昨天|[Tt]oday|[Tt]omorrow|[Yy]esterday", text), text


def test_whoever_is_not_on_the_whitelist_is_told_their_id() -> None:
    chinese, english = texts.stranger(6666, "zh"), texts.stranger(6666, "en")
    assert "你的 Telegram ID 是 <code>6666</code>。" in chinese and "Your Telegram id is <code>6666</code>." in english
    assert all(f'<a href="{texts.CODE}">' in text for text in (chinese, english))


def test_the_whitelist() -> None:
    lines = texts.members({1002: "Ben & <Co>", 1003: "", -2002: "爬山團"}, "a_bot", True, "zh").split("\n")
    assert lines[:6] == [
        "🔑 <b>白名單</b>",
        "",
        "Ben &amp; &lt;Co&gt; · <code>1002</code>",
        "<code>1003</code>",
        "👥 爬山團 · <code>-2002</code>",
        "",
    ]
    assert '<a href="https://t.me/a_bot">t.me/a_bot</a>' in lines[6] and lines[-1].endswith("點名字就能開關。")
    assert texts.members({1003: ""}, "a_bot", False, "zh").endswith("現在沒有設定金鑰，所以還沒有人用得到。")
    for nobody in ({}, {-2002: "爬山團"}):  # for whom one could turn Google on
        assert "Google" not in texts.members(nobody, "a_bot", False, "en")
    assert "Nobody but you can use me yet." in texts.members({}, "a_bot", True, "en")


def test_what_the_owner_is_told_about_somebody() -> None:
    said = texts.on_the_whitelist("is_in", 1002, "Ben", "a_bot", "zh")
    assert said == "✅ Ben · <code>1002</code> 可以用了，我也告訴對方了。"
    unseen = texts.on_the_whitelist("is_in_unseen", 1003, "", "a_bot", "en")
    assert unseen.startswith("✅ <code>1003</code> is on the whitelist, but") and 'href="https://t.me/a_bot"' in unseen


def test_the_longest_whitelist_fits_into_a_message() -> None:
    many = {10**15 + number: "陳" * 20 for number in range(50)}
    assert all(len(texts.members(many, "a" * 32, False, language)) <= 4096 for language in ("zh", "en"))


TOASTS = (
    "no_longer",
    "kept",
    "over",
    "over_did_you_go",
    "how_to_change",
    "changed",
    "changed_since",
    "cancelled",
    "noted",
)


def test_both_languages_say_the_same_things_and_fit_where_telegram_shows_them() -> None:
    chinese, english = texts.SAYS["zh"], texts.SAYS["en"]
    assert chinese.keys() == english.keys()
    told = [says[what] for says in texts.SAYS.values() for what in TOASTS]
    assert all(len(text) <= 200 for text in told)  # for whoever tapped


def query(link: str) -> str:
    url = urlsplit(link)
    assert (url.netloc, url.path) == ("www.google.com", "/maps/search/")
    given = parse_qs(url.query)
    assert given["api"] == ["1"]
    return given["query"][0]


@pytest.mark.parametrize(
    ("station", "language", "words"),
    [
        ("淡水", "zh", "美食 捷運淡水站"),
        ("台北車站", "en", "restaurants 捷運台北車站"),  # also on the Airport MRT
        ("林口", "zh", "美食 機場捷運林口站"),
        ("淡水漁人碼頭", "zh", "美食 淡海輕軌淡水漁人碼頭站"),
    ],
)
def test_food_is_looked_for_around_the_station(station: str, language: str, words: str) -> None:
    found = next(one for one in load().stations.values() if one.name == station)
    assert query(texts.food(found, language)) == words


def test_a_place_is_looked_for_in_its_district() -> None:
    assert query(texts.on_the_map(MARKET)) == "士林夜市 臺北市士林區"


# ---- Hikes ----

HIKES = load_hikes()
RAINY = range(0, 96, 3)
FINE = News(forecast(), (), (), (), (), ())


def outing(id: str, news: News, hour: int = 9) -> Outing:
    found = draw.hike([HIKES.hikes[id]], [], MONDAY.replace(hour=hour), news)
    assert found is not None
    return found


def bare(text: str) -> list[str]:
    """What people see."""
    return unescape(re.sub(r"<[^>]+>", "", text)).splitlines()


def test_a_hike_in_chinese() -> None:
    assert bare(texts.hike(outing("junjianyan", News(forecast(), (), (), (), (), ())), "zh")) == [
        "⛰️ 軍艦岩–丹鳳山",
        "整片裸露的砂岩，看得到關渡平原和大屯山。",
        "",
        "📅 今天 11/2（一）",
        "🕘 最晚 14:30 起登，天黑前下山（日落 17:13）",
        "🌧 降雨機率 09–12 10% · 12–15 10% · 15–18 10%",
        "",
        "去：🔴 石牌 R19",
        "走：軍艦岩 → 照明寺 → 丹鳳山 → 中和禪寺登山口",
        "回：🔴 新北投 R22A",
        "5.3 公里 · 爬升 220 公尺 · 約 2 小時 10 分，含休息",
        "",
        "📋 步道是否開放沒有查，出發前請看大地處的公告（最近幾則沒提到這裡）。",
    ]


def test_a_hike_in_english_by_bus_in_the_park_on_another_day() -> None:
    assert bare(
        texts.hike(outing("hengling", News(forecast(rain=[33, 36]), (), None, None, (), ()), hour=19), "en")
    ) == [
        "⛰️ Hengling and Banling Trails 橫嶺古道–半嶺步道",
        "Through a tunnel of bamboo and down to the hot springs on Xingyi Road.",
        "",
        "📅 It's too late to be down before dark today, so it's for tomorrow, Tuesday 3 November",
        "🕘 Start walking by 07:10, to be down by 09:00: after that, rain is likely",
        "🌧 Chance of rain 06–09 10% · 09–12 80% · 12–15 80% · 15–18 10% (look again that day)",
        "",
        "Go: 🔴 Jiantan 劍潭 R15 → 🚌 R5 紅5, 260 Shuttle 260區 → Yangmingshan Bus Terminal 陽明山總站 "
        "· about every 5 min",
        "Walk: Hengling Old Trail 橫嶺古道 → Hongtan Shrine 紅檀 → Banling Trail 半嶺步道 → Langan Bridge Fude Temple "
        "欄杆橋頭福德宮",
        "Back: Xingyi Road Hot Springs 行義路溫泉區 → 🚌 508 Shuttle 508區 → 🔴 Shipai 石牌 R19 · about every 5 min "
        "· the last leaves its terminal at 21:45",
        "3.9 km · 110 m up · about 1 h 50 min with breaks",
        "",
        "📋 Nobody checked if the trail is open: before you go, look at Taipei's notices (I can't read them right "
        "now).",
        "Part of it is in Yangmingshan National Park: look at the park's notices too (I can't read them right now).",
    ]


def test_the_way_from_the_station_that_somebody_chose() -> None:
    dingxi = next(station for station in load().stations.values() if station.name == "頂溪")
    found, nearer = outing("xianjiyan", News(forecast(), (), (), (), (), ())), HIKES.hikes["xiangshan"]
    way = Way(dingxi, Ride(5, 1))
    lines = bare(texts.hike(found, "zh", way, (nearer, draw.CLOSED)))
    assert lines[2:4] == ["本來是象山，但步道還沒開放。", ""]
    assert "去：🟠 頂溪 O04 → 🟢 景美 G05（5 站，轉乘 1 次）" in lines
    lines = bare(texts.hike(found, "en", way, (nearer, draw.NOTICED)))
    assert lines[2] == "It would have been Elephant Mountain 象山, but its trail has a new notice."
    assert "Go: 🟠 Dingxi 頂溪 O04 → 🟢 Jingmei 景美 G05 (5 stops, 1 change)" in lines
    assert "這三天天氣都不合適" in texts.hike(found, "zh", way, (nearer, draw.WEATHER))
    assert "本來是象山，但我現在讀不到那裡的天氣預報。" in texts.hike(found, "zh", way, (nearer, draw.UNREAD))
    assert "but I can't read the forecast there right now." in texts.hike(found, "en", way, (nearer, draw.UNREAD))
    assert texts.hike(found, "zh", Way(dingxi, Ride(0, 0))) == texts.hike(found, "zh")  # it begins right there
    by_bus = bare(texts.hike(outing("zhuzihu", News(forecast(), (), (), (), (), ())), "zh", Way(dingxi, Ride(13, 1))))
    assert "去：🟠 頂溪 O04 → 🔴 石牌 R19（13 站，轉乘 1 次） → 🚌 小8 → 竹子湖派出所 · 約 35 分鐘一班" in by_bus


@pytest.mark.parametrize(
    ("news", "hour", "chinese", "english"),
    [
        (
            News(forecast(rain=[6, 9]), (), (), (), (), ()),
            4,
            "🕘 等雨過，12:00 到 14:40 之間起登，天黑前下山（日落 17:13）",
            "🕘 Once the rain is over, start walking between 12:00 and 14:40, to be down before dark (sunset 17:13)",
        ),
        (
            News(forecast(storm=[12]), (), (), (), (), ()),
            4,
            "🕘 最晚 10:00 起登，12:00 前下山：之後可能有雷雨或大雨",
            "🕘 Start walking by 10:00, to be down by 12:00: after that, there may be thunder or heavy rain",
        ),
        (
            News(forecast(rain=range(24)), (), (), (), (), ()),
            9,
            "📅 今天很可能下雨，所以排在明天 11/3（二）",
            "📅 Rain is likely today, so it's for tomorrow, Tuesday 3 November",
        ),
        (
            News(forecast(rain=range(48)), (), (), (), (), ()),
            9,
            "📅 今明兩天都很可能下雨，所以排在後天 11/4（三）",
            "📅 Rain is likely today and tomorrow, so it's for Wednesday 4 November",
        ),
        (
            News(forecast(storm=[30]), (), (), (), (), ()),
            19,
            "📅 今天來不及在天黑前下山，明天可能有雷雨或大雨，所以排在後天 11/4（三）",
            "📅 It's too late to be down before dark today, and there may be thunder or heavy rain tomorrow, so it's "
            "for Wednesday 4 November",
        ),
        (
            News(forecast(rain=RAINY), (), (), (), (), ()),
            9,
            "☔ 到後天都很可能下雨（沒有雷雨，也沒有大雨特報）。要去就帶雨具，石階和木棧道會滑。",
            "☔ Rain is likely until the day after tomorrow (no thunder, and no heavy rain warning). If you go, take "
            "rain gear: steps and boardwalks get slippery.",
        ),
        (
            News(forecast(), (Alert("陸上強風特報", MONDAY, MONDAY + timedelta(days=1), TAIPEI_CITY),), (), (), (), ()),
            9,
            "⚠️ 氣象署：陸上強風特報",
            "⚠️ Weather office: strong wind advisory 陸上強風特報",
        ),
    ],
)
def test_the_weather_in_words(news: News, hour: int, chinese: str, english: str) -> None:
    found = outing("zhongyishan", news, hour)
    assert chinese in bare(texts.hike(found, "zh"))
    assert english in bare(texts.hike(found, "en"))


def test_a_later_day_links_to_the_forecast_since_it_changes() -> None:
    found = outing("zhongyishan", News(forecast(), (), (), (), (), ()), hour=19)
    assert "🌧 降雨機率 06–09 10% · 09–12 10% · 12–15 10% · 15–18 10%（預報會變，當天再看一次）" in bare(
        texts.hike(found, "zh")
    )
    assert '"https://www.cwa.gov.tw/V8/C/W/County/County.html?CID=63"' in texts.hike(found, "zh")
    assert '"https://www.cwa.gov.tw/V8/E/W/County/County.html?CID=63"' in texts.hike(found, "en")
    for id in ("hongludi", "daxiangshan"):  # New Taipei's page, where they start
        found = outing(id, News(forecast(), (), (), (), (), ()), hour=19)
        assert '"https://www.cwa.gov.tw/V8/C/W/County/County.html?CID=65"' in texts.hike(found, "zh")


def test_a_hike_on_the_chosen_day_in_words() -> None:
    def said(ahead: int, news: News, language: str) -> str:
        day = MONDAY.date() + timedelta(days=ahead)
        found = draw.hike([HIKES.hikes["zhongyishan"]], [], MONDAY, news, chosen=day)
        assert found is not None
        return texts.hike(found, language)

    fine = News(forecast(), (), (), (), (), ())
    lines = bare(said(61, fine, "zh"))
    assert lines[3:6] == [
        "📅 1/2（六）",
        "🕘 最晚 14:40 起登，天黑前下山（日落 17:15）",
        "🌧 那天還太遠，我沒有預報，出發前一兩天請再看天氣。",
    ]
    assert bare(said(61, fine, "en"))[3:6] == [
        "📅 Saturday 2 January",
        "🕘 Start walking by 14:40, to be down before dark (sunset 17:15)",
        "🌧 That's too far ahead for my forecast: a day or two before, look at the weather again.",
    ]
    assert '"https://www.cwa.gov.tw/V8/C/W/County/County.html?CID=63"' in said(61, fine, "zh")
    near = bare(said(1, fine, "zh"))
    assert near[3] == "📅 明天 11/3（二）" and near[5].endswith("（預報會變，當天再看一次）")
    assert "看一次" not in bare(said(0, fine, "zh"))[5]
    half = {district: [slot for slot in slots if slot.end.hour <= 12] for district, slots in forecast().items()}
    until_noon = replace(FINE, forecast={district: slots[-4:] for district, slots in half.items()})
    assert bare(said(3, until_noon, "zh"))[5] == (
        "🌧 降雨機率 06–09 10% · 09–12 10%（之後還沒有預報，出發前請再看天氣）"
    )
    assert bare(said(3, until_noon, "en"))[5] == (
        "🌧 Chance of rain 06–09 10% · 09–12 10% (no forecast yet for after that: look at the weather again before you "
        "go)"
    )
    rainy = News(forecast(rain=RAINY), (), (), (), (), ())
    assert "☔ 那天很可能下雨（沒有雷雨" in said(1, rainy, "zh") and "☔ Rain is likely that day" in said(
        1, rainy, "en"
    )


def test_every_reason_has_its_words() -> None:
    fine = outing("zhongyishan", News(forecast(), (), (), (), (), ()))
    for language in ("zh", "en"):
        for why in ("dark", "rain", "storm", "warning", "closed"):
            later = replace(fine, window=replace(fine.window, day=fine.today + timedelta(days=1)), skipped=(why,))
            assert "📅" in texts.hike(later, language)
        for before in ("dark", "rain", "storm", "warning"):
            assert "🕘" in texts.hike(replace(fine, window=replace(fine.window, before=before)), language)


def test_a_note_and_an_older_notice() -> None:
    old = Notice("金面山 <施工>", "金面山步道", "https://www.geo.gov.taipei/x?n=1&s=2", MONDAY - timedelta(days=20))
    found = texts.hike(outing("jinmianshan", News(forecast(), (), (old,), (), (), ())), "zh")
    lines = bare(found)
    assert "⚠️ 接近山頂要手腳並用爬大石頭，有一小段繩索，雨後很滑。" in lines
    assert lines[-1] == "📋 步道是否開放沒有查，出發前請看大地處的公告。10/13 有一則提到這裡：金面山 <施工>"
    assert '<a href="https://www.geo.gov.taipei/x?n=1&amp;s=2">金面山 &lt;施工&gt;</a>' in found
    elsewhere = replace(old, link="https://example.com/")
    assert "example.com" not in texts.hike(outing("jinmianshan", News(forecast(), (), (elsewhere,), (), (), ())), "zh")


@pytest.mark.parametrize(
    ("id", "page", "one", "chinese", "english"),
    [
        (
            "hengling",
            "https://www.ymsnp.gov.tw/ch/titlelist/news",
            "https://www.ymsnp.gov.tw/ch/titlelist/news/4753",
            ("有一段在陽明山國家公園，也請看園方的公告", "（近半年的沒提到這些步道）。"),
            (
                "Part of it is in Yangmingshan National Park: look at the park's notices too",
                " (none of the last six months mentions it).",
            ),
        ),
        (
            "guanyinshan",
            "https://www.northguan-nsa.gov.tw/user/article.aspx?Lang=1&amp;SNo=03000118",
            "https://www.northguan-nsa.gov.tw/user/Article.aspx?Lang=1&amp;SNo=04009016",
            ("這裡是國家風景區，也請看管理處的公告", "（最近的沒說這裡封閉）。"),
            ("It's in a national scenic area: look at its notices too", " (the latest don't say it's closed)."),
        ),
    ],
)
def test_what_the_notices_of_a_park_say(
    id: str, page: str, one: str, chinese: tuple[str, str], english: tuple[str, str]
) -> None:
    old = Notice("步道 <施工>", HIKES.hikes[id].name, unescape(one), MONDAY - timedelta(days=20))
    fine = News(forecast(), (), (), (), (), ())
    for notices, zh, en in (
        ((), chinese[1], english[1]),
        (None, "（我現在讀不到）。", " (I can't read them right now)."),
        ((old,), "。10/13 有一則提到這裡：步道 <施工>", ". One of 13 Oct mentions it: 步道 <施工>"),
    ):
        found = replace(outing(id, fine), park=notices, scenic=notices)  # each hike is in one of the two
        for language, line in (("zh", chinese[0] + zh), ("en", english[0] + en)):
            text = texts.hike(found, language)
            assert bare(text)[-1] == line and f'<a href="{page}">' in text
            assert (f'<a href="{one}">步道 &lt;施工&gt;</a>' in text) == (notices == (old,))


LISTED = Closure("新北市新店區", "獅頭山步道 <部分> 封閉至115年10月31日", MONDAY.date() - timedelta(days=2))


@pytest.mark.parametrize(
    ("closures", "chinese", "english"),
    [
        ((), "（上面沒有這裡）。", " (this one isn't on it)."),
        (None, "（我現在讀不到）。", " (I can't read it right now)."),
        (
            (LISTED,),
            f"。上面寫著：{LISTED.text}",
            f". Its entry, closed until 31 October, says: {LISTED.text}",
        ),
        ((replace(LISTED, until=None, over=True),), f"。上面寫著：{LISTED.text}", f". It says: {LISTED.text}"),
        (
            (replace(LISTED, text="獅頭山" * 40),),
            f"。上面寫著：{'獅頭山' * 29}獅頭…",
            f". Its entry, closed until 31 October, says: {'獅頭山' * 29}獅頭…",
        ),
    ],
)
def test_what_new_taipeis_list_says(closures: tuple[Closure, ...] | None, chinese: str, english: str) -> None:
    page = '<a href="https://newtaipei.travel/zh-tw/news/detail/1480">'
    news = News(forecast(), (), (), (), (), closures)
    for language, start, says in (
        ("zh", "📋 步道是否開放沒有查，出發前請看新北市的步道封閉資訊", chinese),
        (
            "en",
            "📋 Nobody checked if the trail is open: before you go, look at New Taipei's list of closed trails",
            english,
        ),
    ):
        text = texts.hike(outing("shitoushan", news), language)
        assert bare(text)[-2:] == ["", start + says] and page in text
    for language, start, says in (
        ("zh", "有一段在新北市，也請看新北市的步道封閉資訊", chinese),
        ("en", "Part of it is in New Taipei: look at New Taipei's list of closed trails too", english),
    ):  # a part of this one is in Taipei, whose notices come first
        text = texts.hike(outing("daxiangshan", news), language)
        assert bare(text)[-3] == "" and bare(text)[-2].startswith("📋") and bare(text)[-1] == start + says
        assert page in text and "geo.gov.taipei" in text


def test_a_closure_beside_the_way_comes_before_one_that_has_ended() -> None:
    beside = Closure("新北市新店區", "和美山步道部分路段封閉（綠線不受影響）。", None)
    news = News(forecast(), (), (), (), (), (replace(LISTED, text="和美山步道封閉"), beside))
    chinese, english = (bare(texts.hike(outing("hemeishan", news), language))[-1] for language in ("zh", "en"))
    assert chinese.endswith(f"新北市的步道封閉資訊。封閉的路段不在這條路上，上面寫著：{beside.text}")
    assert english.endswith(f"list of closed trails. The closed part isn't on this hike. It says: {beside.text}")


def test_a_warning_for_both_cities_is_told_once() -> None:
    wind = Alert("陸上強風特報", MONDAY, MONDAY + timedelta(days=1), TAIPEI_CITY)
    both = (wind, replace(wind, city=NEW_TAIPEI))
    for id in ("zhongyishan", "daxiangshan", "hongludi"):
        assert texts.hike(outing(id, News(forecast(), both, (), (), (), ())), "zh").count("陸上強風特報") == 1


def test_each_hike_fits_in_a_message_and_never_says_that_it_is_open() -> None:
    for hike in HIKES.hikes.values():
        found = outing_of(replace(hike, closed=None))
        for language, unchecked in (("zh", "步道是否開放沒有查"), ("en", "Nobody checked if the trail is open")):
            text = texts.hike(found, language)
            assert len(text) < 4096 and unchecked in text and hike.name in text
            assert ("ymsnp.gov.tw" in text) == bool(hike.park)
            assert ("northguan-nsa.gov.tw" in text) == bool(hike.scenic)
            assert ("geo.gov.taipei" in text) == (TAIPEI_CITY in hike.cities)
            assert ("newtaipei.travel" in text) == (NEW_TAIPEI in hike.cities)
            for stop in hike.via:
                assert not stop.name or f"query={stop.at[0]}%2C{stop.at[1]}" in text, stop.name


def test_each_hike_fits_under_its_map_in_the_evening_too() -> None:
    """Then it also says why it's for tomorrow."""
    for hike in HIKES.hikes.values():
        found = outing_of(replace(hike, closed=None), hour=19)
        far = draw.hike([replace(hike, closed=None)], [], MONDAY, FINE, chosen=MONDAY.date() + timedelta(days=61))
        assert far is not None
        for language in ("zh", "en"):
            assert texts.fits_under_a_picture(texts.hike(found, language)), hike.name
            assert texts.fits_under_a_picture(texts.hike(far, language)), hike.name


def test_only_a_long_text_goes_after_the_map() -> None:
    assert texts.fits_under_a_picture('<a href="https://example.com">' + "&lt;" * 1024 + "</a>")
    assert not texts.fits_under_a_picture("山" * 1025) and not texts.fits_under_a_picture("⛰" + "🚇" * 512)
    for hike in HIKES.hikes.values():  # on an ordinary day, each hike's text is with its map
        found = outing_of(replace(hike, closed=None))
        been = date(2026, 12, 30)
        assert all(texts.fits_under_a_picture(texts.hike(found, lang, been=been)) for lang in ("zh", "en")), hike.name
        long = replace(found, closures=(replace(LISTED, text="封" * texts.LONG),))  # the longest that it quotes
        assert texts.fits_under_a_picture(texts.hike(long, "zh")), hike.name


def outing_of(hike: Hike, hour: int = 5) -> Outing:
    found = draw.hike([hike], [], MONDAY.replace(hour=hour), News(forecast(), (), (), (), (), ()))
    assert found is not None
    return found


def test_the_links_to_the_start_and_the_route() -> None:
    for hike in HIKES.hikes.values():
        url = urlsplit(texts.way_there(hike))
        assert (url.netloc, url.path) == ("www.google.com", "/maps/dir/")
        at = f"{hike.start.at[0]},{hike.start.at[1]}"
        assert parse_qs(url.query) == {"api": ["1"], "destination": [at], "travelmode": ["transit"]}

        view, way, profile = urlsplit(texts.route(hike)).fragment.split("&")
        points = [tuple(map(float, point.split(",")))[::-1] for point in way.removeprefix("lonlats=").split(";")]
        assert points == [hike.start.at, *(stop.at for stop in hike.via), hike.end.at]
        zoom, lat, lon, _ = view.removeprefix("map=").split("/")
        wide = 256 * 2 ** int(zoom) / 360  # pixels for a degree
        assert all(abs(point[1] - float(lon)) * wide <= 151 for point in points), hike.name
        assert all(abs(point[0] - float(lat)) * wide / 0.905 <= 226 for point in points), hike.name
        assert profile == "profile=shortest"


@pytest.mark.parametrize("language", ["zh", "en"])
def test_the_help_credits_each_source_once(language: str) -> None:
    help = texts.about(load(), HIKES, language)
    links = re.findall(r'href="([^"]+)"', help)
    assert len(set(links)) == len(links) == 10 and "OSRM" in help
    assert {
        "https://data.gov.tw/dataset/7777",
        "https://opendata.cwa.gov.tw",
        "https://www.ymsnp.gov.tw/ch",
        "https://newtaipei.travel",
    } < set(links)
    places = load()
    for number in (len(places.stations), len(places.worth), len(HIKES.hikes), 20, 10, plan.WAITS):
        assert re.search(rf"\b{number}\b", help), number


# ---- The settings ----


@pytest.mark.parametrize(
    ("code", "language"), [("zh-hant", "zh"), ("zh", "zh"), (None, "zh"), ("en", "en"), ("ja", "en")]
)
def test_the_language_is_at_first_that_of_the_persons_telegram(code: str | None, language: str) -> None:
    assert texts.language(code) == language


def test_whose_bot_it_is() -> None:
    assert owner_in({"OWNER_TELEGRAM_ID": " 1001 "}) == 1001
    assert owner_in({}) is owner_in({"OWNER_TELEGRAM_ID": " ", "TELEGRAM_ALLOWED_CHAT_IDS": ""}) is None
    for wrong in ("@anna", "-1002", "1001, 1002", "123456:a-token"):
        with pytest.raises(SystemExit, match="OWNER_TELEGRAM_ID must be one person's id") as refused:
            owner_in({"OWNER_TELEGRAM_ID": wrong})
        assert wrong not in str(refused.value)  # it may be a secret in the wrong line


def test_the_older_name_of_that_setting_still_works_for_one_person() -> None:
    before = "TELEGRAM_ALLOWED_CHAT_IDS"
    assert owner_in({before: "1001"}) == 1001
    assert owner_in({before: "1001", "OWNER_TELEGRAM_ID": "1002"}) == 1002
    for several in ("1001, -1002", "-1002", "1001 1003"):
        assert owner_in({before: several, "OWNER_TELEGRAM_ID": "1002"}) == 1002
        with pytest.raises(SystemExit, match=f"{before} is now OWNER_TELEGRAM_ID"):
            owner_in({before: several})


def test_the_token_never_gets_into_the_log() -> None:
    line = logging.LogRecord("x", logging.INFO, "", 0, "POST https://api.telegram.org/bot%s/getMe", ("1:secret",), None)
    assert Discreet("1:secret").format(line).endswith("POST https://api.telegram.org/bot<token>/getMe")
