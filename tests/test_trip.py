import asyncio
import re
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from html import unescape
from typing import Any

import pytest

from adventopia import texts
from adventopia.google import Google, Hours, Restaurant, Silent
from adventopia.places import NIGHT_MARKET, Place, Station, load
from adventopia.trip import ASKED, BY_LIGHT, HALF_DAY, STATIONS, Trip, setting_off, trip, visit
from tests.weather import MONDAY  # 9:00 on 2 November 2026; the sun sets at 17:13

ALL = load().stations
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


def go(
    *kinds: str, google: Google | None = None, now: datetime = MONDAY, without: Collection[str] = (), stars: int = 2
) -> Trip | None:
    """A half day at a station with a place of each of these kinds: "0", "1" and so on."""
    walks = tuple((place(f"{i}", kind, stars), i + 1) for i, kind in enumerate(kinds))
    station = Station("雙連", "Shuanglian", ("R12",), walks)
    return asyncio.run(trip([station], [], now, google, (), without))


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


def many(times: int, now: datetime, recent: Sequence[str] = (), never: Collection[str] = ()) -> list[Trip]:
    """Half days at any of the stations, without Google."""

    async def draw() -> list[Trip | None]:
        return [await trip(ALL.values(), recent, now, None, never) for _ in range(times)]

    found = [one for one in asyncio.run(draw()) if one is not None]
    assert len(found) == times
    return found


def test_it_gives_up_after_a_few_stations_and_a_few_questions() -> None:
    google = Fake(())
    assert asyncio.run(trip(ALL.values(), [], MONDAY, google)) is None
    assert 0 < google.asked <= STATIONS * ASKED


def test_what_a_chat_excludes_and_its_recent_stations_do_not_come() -> None:
    assert go("temple", "street", without={"0", "1"}) is None
    recent, never = list(ALL)[:20], list(ALL)[20:40]
    assert not {one.station.key for one in many(300, MONDAY, recent, never)} & {*recent, *never}


@pytest.mark.parametrize("hour", range(24))
def test_there_is_a_half_day_at_any_hour(hour: int) -> None:
    found_ = many(100, clock(hour))
    for found in found_:
        assert 1 <= len(found.sights) <= 2
        kinds = {place.kind for place, _, _ in found.sights}
        assert not (kinds & BY_LIGHT and found.start + timedelta(hours=1) > found.start.replace(hour=17, minute=13))
        assert NIGHT_MARKET not in kinds or (found.start + HALF_DAY).hour >= 18 or found.start.hour >= 18
    assert len({found.station.key for found in found_}) > 20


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
