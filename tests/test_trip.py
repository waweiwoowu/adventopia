import asyncio
import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from html import unescape
from typing import Any

import pytest

from adventopia import draw, texts
from adventopia.google import Google, Hours, Restaurant, Silent
from adventopia.hikes import load as load_hikes
from adventopia.metro import Ride, Way
from adventopia.outside import News
from adventopia.places import KINDS, NIGHT_MARKET, Place, Station, load
from adventopia.trip import (
    AHEAD,
    ASKED,
    BY_LIGHT,
    HALF_DAY,
    LONGEST,
    STATIONS,
    Climb,
    Trip,
    climb,
    has_one,
    only,
    setting_off,
    trip,
    visit,
)
from adventopia.when import DARK
from tests.weather import MONDAY, forecast  # 9:00 on 2 November 2026; the sun sets at 17:13

ALL = {station.key: station for station in load().worth}
HIKES = load_hikes().hikes
FINE = News(forecast(), (), (), (), (), ())
LINK = "https://maps.google.com/?cid=1"


def clock(hour: int, minute: int = 0, day: int = 2) -> datetime:
    return MONDAY.replace(day=day, hour=hour, minute=minute)


def place(id: str, kind: str, stars: int = 2) -> Place:
    return Place(id, f"景{id}", f"Sight {id}", kind, stars, "臺北市大同區", (25.05, 121.51))


class Fake(Google):
    """Google, with these hours for the places by id, and these restaurants. An error is what it raises."""

    def __init__(self, hours: dict[str, Any] | Any = None, meals: Sequence[Restaurant] | Silent = ()) -> None:
        self.said, self.meals, self.asked = hours, meals, 0

    async def hours(self, place: Place) -> Hours | None:
        self.asked += 1
        said = self.said.get(place.id) if isinstance(self.said, dict) else self.said
        if isinstance(said, Silent):
            raise said
        return said

    async def restaurants(self, at: Any) -> tuple[Restaurant, ...]:
        self.asked += 1
        if isinstance(self.meals, Silent):
            raise self.meals
        return tuple(self.meals)


def go(*kinds: str, google: Google | None = None, now: datetime = MONDAY, stars: int = 2) -> Trip | None:
    """A half day at a station with a place of each of these kinds: "0", "1" and so on."""
    walks = tuple((place(f"{i}", kind, stars), i + 1) for i, kind in enumerate(kinds))
    station = Station("雙連", "Shuanglian", ("R12",), walks)
    return asyncio.run(trip([station], now, google))


@pytest.mark.parametrize(
    ("now", "start"),
    [
        (clock(5), clock(9)),
        (clock(9), clock(10)),
        (clock(17), clock(18)),
        (clock(17, 1), clock(9, day=3)),
        (clock(23, 30), clock(9, day=3)),
    ],
)
def test_when_they_set_off(now: datetime, start: datetime) -> None:
    assert setting_off(now) == start


def test_a_place_must_be_open_for_an_hour_of_the_half_day() -> None:
    start = clock(13)
    assert visit("museum", ((clock(9), clock(13, 59)),), start) is None
    assert visit("museum", ((clock(17, 1), clock(21)),), start) is None
    assert visit("museum", ((clock(9, day=3), clock(17, day=3)),), start) is None  # only tomorrow
    assert visit("museum", (), start) is None
    lunch_and_dinner = ((clock(11), clock(13, 30)), (clock(16, 30), clock(21)))
    seen = visit("restaurant", lunch_and_dinner, start)
    assert seen is not None and (seen.opens, seen.closes) == (clock(16, 30), None)


def test_only_what_will_not_wait_is_named() -> None:
    def closes(until: datetime, start: datetime) -> datetime | None:
        seen = visit("museum", ((clock(8), until),), start)
        assert seen is not None and seen.known and seen.opens is None
        return seen.closes

    assert closes(clock(17), clock(10)) == clock(17) == closes(clock(17), clock(13))
    assert closes(clock(22), clock(10)) is None
    assert closes(clock(22), clock(18)) == clock(22)


def test_what_nobody_knows() -> None:
    unknown = visit("street", None, clock(10))
    assert unknown is not None and (unknown.known, unknown.opens, unknown.closes) == (False, None, None)
    assert visit("museum", None, clock(17)) is None and visit("street", None, clock(17)) is not None
    assert visit(NIGHT_MARKET, None, clock(10)) is None and visit(NIGHT_MARKET, None, clock(13)) is not None


def test_a_park_is_for_daylight_and_the_river_for_the_sunset() -> None:
    always = ((clock(0), clock(0, day=9)),)
    for hours in (None, always):
        for kind in ("park", "water"):
            seen = visit(kind, hours, clock(13))
            assert seen is not None and seen.sunset == clock(17, 13), kind
        assert visit("park", hours, clock(16, 30)) is None
        assert visit("water", hours, clock(16, 30)) is not None
        assert visit("water", hours, clock(18)) is not None


def test_the_ideas_are_open_and_what_closes_first_is_first() -> None:
    noodles = Restaurant("麵", "麵店", "noodle shop", LINK, ((clock(11), clock(20)),))
    closed = Restaurant("關", "麵店", "noodle shop", LINK, ())
    unknown = Restaurant("誰", "麵店", "noodle shop", LINK, None)
    hours = {"0": ((clock(9), clock(21)),), "1": (), "2": ((clock(9), clock(17)),)}
    google = Fake(hours, [closed, unknown, noodles])
    for _ in range(20):
        found = go("temple", "museum", "house", google=google)
        assert found is not None and [place.id for place, _, _ in found.sights] == ["2", "0"]
        assert found.meal is not None and found.meal[0] == noodles and found.googled


def test_a_night_market_is_the_meal() -> None:
    google = Fake(None, [])
    found = go("temple", NIGHT_MARKET, google=google, now=clock(13))
    assert found is not None and found.market and found.meal is None and google.asked == 2
    assert go(NIGHT_MARKET, now=clock(13), stars=3) is None  # which is only one idea
    assert go("temple", stars=3) is not None


def test_without_google_it_still_comes_and_nobody_knows_the_hours() -> None:
    for google in (None, Fake(Silent())):
        found = go("temple", "street", google=google)
        assert found is not None and len(found.sights) == 2 and found.meal is None and not found.googled
    broken = Fake({"0": ((clock(9), clock(17)),)}, Silent())
    found = go("temple", google=broken, stars=3)
    assert found is not None and found.googled and found.meal is None


def test_it_does_not_wait_for_a_silent_google_again() -> None:
    google = Fake(Silent())
    assert go("temple", "street", "market", google=google) is not None and google.asked == 2


def test_a_mistake_in_the_bot_is_not_taken_for_a_silent_google() -> None:
    with pytest.raises(TypeError):
        go("temple", google=Fake(7), stars=3)


def many(times: int, now: datetime, recent: Sequence[str] = ()) -> list[Trip]:
    """Half days at any of the stations, without Google."""

    async def trips() -> list[Trip | None]:
        return [await trip(draw.order(ALL.values(), recent), now, None) for _ in range(times)]

    found = [one for one in asyncio.run(trips()) if one is not None]
    assert len(found) == times
    return found


def test_it_gives_up_after_a_few_stations_and_a_few_questions() -> None:
    google = Fake(())
    assert asyncio.run(trip(ALL.values(), MONDAY, google)) is None
    assert 0 < google.asked <= STATIONS * ASKED


def test_the_first_station_that_has_something_for_that_time() -> None:
    def at(name: str, *kinds: str) -> Station:
        return Station(name, name, (name,), tuple((place(f"{name}{kind}", kind), 1) for kind in kinds))

    stations = [at("R1"), at("R2", "park", "museum"), at("R3", "street", "temple"), at("R4", "street", "market")]

    def first(now: datetime, google: Google | None = None) -> str:
        found = asyncio.run(trip(stations, now, google))
        assert found is not None
        return found.station.name

    assert (first(clock(9)), first(clock(16, 30))) == ("R2", "R3")  # which is too late for a park or a museum
    closed = Fake({"R2park": (), "R2museum": (), "R3street": (), "R3temple": ()})
    assert first(clock(9), closed) == "R4"


def test_which_stations_have_a_half_day_at_some_hour() -> None:
    hours = [MONDAY.replace(hour=hour) for hour in range(24)]
    stations = load().stations.values()

    async def trips() -> list[bool]:  # all in one loop: on Windows each takes two ports, which can run out
        return [any([await trip([station], hour, None) for hour in hours]) for station in stations]

    for station, found in zip(stations, asyncio.run(trips()), strict=True):
        assert has_one(station) == (station.worth and found), station.name
    assert not has_one(Station("X", "X", ("R1",), ((place("1", NIGHT_MARKET, 3), 1),)))  # one idea, not two


def test_a_chats_recent_stations_do_not_come() -> None:
    recent = list(ALL)[:20]
    assert not {one.station.key for one in many(300, MONDAY, recent)} & {*recent}


@pytest.mark.parametrize("hour", range(24))
def test_there_is_a_half_day_at_any_hour(hour: int) -> None:
    found_ = many(100, clock(hour))
    for found in found_:
        assert 1 <= len(found.sights) <= 2
        kinds = {place.kind for place, _, _ in found.sights}
        assert not (kinds & BY_LIGHT and found.start + timedelta(hours=1) > found.start.replace(hour=17, minute=13))
        assert NIGHT_MARKET not in kinds or (found.start + HALF_DAY).hour >= 18 or found.start.hour >= 18
    assert len({found.station.key for found in found_}) > 20


# ---- With a hike ----


def up(
    *ids: str, now: datetime = MONDAY, news: News = FINE, google: Google | None = None, recent: Sequence[str] = ()
) -> Climb | None:
    """A half day with one of these hikes, or of all."""
    return asyncio.run(climb([HIKES[id] for id in ids or HIKES], recent, now, news, google))


@pytest.mark.parametrize("hour", range(24))
def test_a_hike_is_on_the_half_days_own_day_or_not_at_all(hour: int) -> None:
    now = clock(hour, 5)
    start = setting_off(now)

    async def draws() -> list[Climb | None]:
        return [await climb(HIKES.values(), (), now, FINE, None) for _ in range(50)]

    found = asyncio.run(draws())
    if 15 <= hour < 17:  # today, but it would get dark
        assert not any(found)
        return
    for one in found:
        assert one is not None and one.outing.hike.time <= LONGEST and one.meal is None
        window = one.outing.window
        assert window.day == start.date() and start <= window.last and window.last + one.outing.hike.time <= window.down
        assert one.outing.skipped == ((DARK,) if hour >= 17 else ())
    assert len({one.outing.hike.id for one in found if one}) > 5 or hour == 14  # when only the shortest will do


def test_a_station_does_as_well_as_a_wet_hike_or_a_recent_one() -> None:
    assert up("hushan") is not None
    assert up("hushan", recent=["hushan"]) is None
    assert up("nangangshan") is None  # nearly four hours
    for news in (
        News(forecast(rain=range(0, 96, 3)), (), (), (), (), ()),
        News(forecast(rain=range(24)), (), (), (), (), ()),  # tomorrow would do, but the half day is today
        News(forecast(storm=[9]), (), (), (), (), ()),
        News(None, (), (), (), (), ()),
    ):
        assert up(news=news) is None


def test_the_meal_is_after_the_hike_and_before_the_last_bus_home() -> None:
    def meal(id: str, opens: datetime, closes: datetime, now: datetime = MONDAY) -> Any:
        found = up(id, now=now, google=Fake(None, [Restaurant("麵", "麵店", "noodle shop", LINK, ((opens, closes),))]))
        assert found is not None
        return found.meal and found.meal[1]

    # Down from 竹子湖 at 11:50 at the earliest, and the half day ends at 15:00.
    assert meal("zhuzihu", clock(8), clock(12, 40)) is None and meal("zhuzihu", clock(14, 10), clock(21)) is None
    assert meal("zhuzihu", clock(8), clock(13)).closes == clock(13)
    assert meal("zhuzihu", clock(12), clock(21)).opens == clock(12)
    # From 14:30 on it ends at 19:30, but the last bus there leaves its terminal at 19:00, and the one in 天母 at 23:15.
    dinner = clock(18, 15), clock(22), clock(13, 30)
    assert meal("zhuzihu", *dinner) is None and meal("tianmu", *dinner).opens == clock(18, 15)


def test_once_the_rain_is_over_the_half_day_begins_later() -> None:
    noodles = Restaurant("麵", "麵店", "noodle shop", LINK, ((clock(17), clock(21)),))
    found = up("xianjiyan", news=News(forecast(rain=[9]), (), (), (), (), ()), google=Fake(None, [noodles]))
    assert found is not None and found.outing.window.first == clock(12)
    assert found.meal is None  # it ends at 17:00
    found = up("xianjiyan", news=News(forecast(rain=[9, 12]), (), (), (), (), ()), google=Fake(None, [noodles]))
    assert found is not None and found.outing.window.first == clock(15) and found.meal is not None


# ---- On a day that somebody chose ----


def later(ahead: int) -> Any:
    return MONDAY.date() + timedelta(days=ahead)


def test_when_they_set_off_on_the_chosen_day() -> None:
    assert setting_off(clock(9), later(0)) == clock(10) and setting_off(clock(20), later(0)) == clock(9, day=3)
    assert setting_off(clock(20), later(5)) == clock(9, day=7)


def test_a_half_day_keeps_its_places_on_the_chosen_day() -> None:
    """Whatever they are, since nobody says at what hour of that day they go."""
    station = Station("雙連", "Shuanglian", ("R12",), tuple((place(kind, kind, 3), 5) for kind in KINDS))
    for one in KINDS:
        for other in KINDS - {one}:
            found = asyncio.run(trip([only(station, [one, other])], clock(20), None, later(5)))
            assert found is not None and {place.id for place, _, _ in found.sights} == {one, other}
            assert (found.start.date(), found.late, found.googled) == (later(5), False, False)
    assert asyncio.run(trip([only(station, ["gone since then"])], clock(9), None, later(5))) is None


def test_it_is_for_tomorrow_if_it_is_too_late_on_the_chosen_day() -> None:
    for chosen in (None, later(0)):
        found = asyncio.run(trip(ALL.values(), clock(20), None, chosen))
        assert found is not None and found.late and found.start.date() == later(1)
        hill = asyncio.run(climb([HIKES["hushan"]], (), clock(20), FINE, None, chosen))
        assert hill is not None and hill.outing.skipped == (DARK,) and hill.outing.window.day == later(1)


def test_google_is_asked_only_for_the_days_that_it_knows() -> None:
    always, noodles = ((clock(0), clock(0, day=20)),), Restaurant("麵", "麵店", "x", LINK, ((clock(0), clock(0, 30)),))
    station = Station("雙連", "Shuanglian", ("R12",), ((place("0", "temple"), 1), (place("1", "street"), 2)))
    for ahead in (AHEAD.days, AHEAD.days + 1):
        google = Fake(always, [noodles])
        found = asyncio.run(trip([station], MONDAY, google, later(ahead)))
        hill = asyncio.run(climb([HIKES["hushan"]], (), MONDAY, FINE, google, later(ahead)))
        assert found is not None and hill is not None and hill.outing.window.day == later(ahead)
        assert (google.asked > 0) == found.googled == (ahead == AHEAD.days)


def test_a_half_day_with_a_hike_on_the_chosen_day() -> None:
    rainy = News(forecast(rain=range(24, 48, 3)), (), (), (), (), ())
    for ahead, does in ((0, True), (1, False), (2, True), (40, True)):
        found = asyncio.run(climb([HIKES["hushan"]], (), MONDAY, rainy, None, later(ahead)))
        assert (found is not None) == does, ahead
        assert found is None or (found.outing.chosen and found.outing.window.day == later(ahead))


# ---- What it says ----


def bare(text: str) -> list[str]:
    return unescape(re.sub(r"<[^>]+>", "", text)).splitlines()


NOODLES = Restaurant("<好>麵", "麵店", "noodle shop", LINK, ((clock(17), clock(20)),))
OPEN = {"0": ((clock(9), clock(17)),), "1": None}


def test_a_half_day_in_chinese() -> None:
    found = go("museum", "park", google=Fake(OPEN, [NOODLES]), now=clock(12))
    assert found is not None
    text = texts.trip(found, "zh")
    assert bare(text) == [
        "🧭 半日遊：雙連",
        "🔴 淡水信義線 R12",
        "",
        "📅 今天 11/2（一）",
        "",
        "景0 · 走路約 1 分鐘 · 17:00 關門",
        "景1 · 走路約 2 分鐘 · 日落 17:13 · 查不到營業時間",
        "🍜 <好>麵 · 麵店 · 17:00 才開",
        "",
        "順序隨意，先關的排在前面。",
        "營業時間與餐廳來自 Google Maps，出發前再看一次。",
    ]
    assert f'🍜 <a href="{LINK}">&lt;好&gt;麵</a>' in text


def test_a_meal_that_closes_first_is_named_first() -> None:
    lunch = Restaurant("午", "麵店", "noodle shop", LINK, ((clock(11), clock(14)), (clock(17), clock(21))))
    found = go("museum", "street", google=Fake(OPEN, [lunch]), now=clock(10))
    assert found is not None
    names = [line.split(" · ")[0] for line in bare(texts.trip(found, "zh"))[5:8]]
    assert names == ["🍜 午", "景0", "景1"]


def test_a_half_day_in_english_for_tomorrow_without_google() -> None:
    found = go("museum", "park", now=clock(20))
    assert found is not None
    lines = bare(texts.trip(found, "en"))
    assert lines[:4] == ["🧭 Half a day at Shuanglian 雙連", "🔴 Tamsui-Xinyi Line R12", "", lines[3]]
    assert lines[3] == "📅 It's too late today, so it's for tomorrow, Tuesday 3 November"
    assert sorted(lines[5:7]) == ["Sight 0 景0 · 1 min walk", "Sight 1 景1 · 2 min walk · sunset 17:13"]
    assert lines[7:] == [
        "🍜 Something to eat nearby",
        "",
        "In any order: what closes first is at the top.",
        "Opening hours aren't checked: look at Google Maps before you go.",
    ]


def test_a_half_day_on_the_chosen_day_in_words() -> None:
    station = Station("雙連", "Shuanglian", ("R12",), ((place("0", "museum"), 1), (place("1", "street"), 2)))
    for ahead, chinese, english in (
        (0, "📅 今天 11/2（一）", "📅 Today, Monday 2 November"),
        (1, "📅 明天 11/3（二）", "📅 Tomorrow, Tuesday 3 November"),
        (61, "📅 1/2（六）", "📅 Saturday 2 January"),
    ):
        found = asyncio.run(trip([station], MONDAY, None, later(ahead)))
        assert found is not None
        assert chinese in bare(texts.trip(found, "zh")) and english in bare(texts.trip(found, "en"))


def test_a_half_day_near_the_station_that_somebody_chose() -> None:
    found = go("street", "temple")
    assert found is not None
    chosen, near = Station("石牌", "Shipai", ("R19",), ()), Station("芝山", "Zhishan", ("R17",), ())
    here, one, more = (Way(chosen, Ride(*ride)) for ride in ((0, 0), (1, 1), (7, 2)))
    assert texts.trip(found, "zh", here) == texts.trip(found, "zh")
    assert bare(texts.trip(found, "zh", one, near))[1:5] == [
        "🔴 淡水信義線 R12",
        "🚇 從石牌：1 站，轉乘 1 次",
        "本來是芝山，但這段時間沒有適合的景點。",
        "",
    ]
    assert bare(texts.trip(found, "en", one, near))[2:4] == [
        "🚇 From Shipai 石牌: 1 stop, 1 change",
        "It would have been Zhishan 芝山, but nothing there suits that time.",
    ]
    assert bare(texts.trip(found, "en", more))[2:4] == ["🚇 From Shipai 石牌: 7 stops, 2 changes", ""]


def test_a_half_day_with_a_hike_in_chinese() -> None:
    found = up("zhuzihu", google=Fake(None, [Restaurant("<土>雞", "台菜", "x", LINK, ((clock(11), clock(14, 30)),))]))
    assert found is not None
    text = texts.climb(found, "zh")
    assert bare(text) == [
        "⛰️ 半日遊：竹子湖",
        found.outing.hike.why,
        "",
        "📅 今天 11/2（一）",
        "🕘 最晚 14:50 起登，天黑前下山（日落 17:13）",
        "🌧 降雨機率 09–12 10% · 12–15 10% · 15–18 10%",
        "",
        bare(texts.hike(found.outing, "zh"))[7],
        bare(texts.hike(found.outing, "zh"))[8],
        "回：竹子湖派出所 → 🚌 小8 → 🔴 石牌 R19 · 約 35 分鐘一班 · 末班車 19:00 從起點站發車",
        "4.7 公里 · 爬升 150 公尺 · 約 1 小時 50 分，含休息",
        "",
        "🍜 下山後：<土>雞 · 台菜 · 14:30 關門",
        "",
        "📋 步道是否開放沒有查，出發前請看大地處的公告（最近幾則沒提到這裡）。",
        "有一段在陽明山國家公園，也請看園方的公告（近半年的沒提到這些步道）。",
        "營業時間與餐廳來自 Google Maps，出發前再看一次。",
    ]
    assert f'🍜 下山後：<a href="{LINK}">&lt;土&gt;雞</a>' in text


def test_a_half_day_with_a_hike_in_english_without_google() -> None:
    for google in (None, Fake(None, Silent())):
        found = up("zhuzihu", google=google, now=clock(20))
        assert found is not None
        text = texts.climb(found, "en")
        assert "🍜 After the hike: something to eat near Shipai 石牌" in bare(text) and "Google Maps" not in text
        assert "query=restaurants+%E6%8D%B7%E9%81%8B%E7%9F%B3%E7%89%8C%E7%AB%99" in text  # 捷運石牌站
        assert "📅 It's too late to be down before dark today, so it's for tomorrow, Tuesday 3 November" in bare(text)


def test_every_hike_makes_a_message_that_telegram_takes() -> None:
    for id, hike in HIKES.items():
        found = up(id, google=Fake(None, [NOODLES]), now=clock(20))
        if hike.closed or hike.time > LONGEST:
            assert found is None, id
            continue
        assert found is not None, id
        for language in ("zh", "en"):
            assert len(texts.climb(found, language)) < 4096, id
