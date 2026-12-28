import random
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY, load
from adventopia.when import DARK, RAIN, STORM, TAIPEI, WARNING, WET, Alert, Window, sunset, too_late, window
from tests.weather import MONDAY, forecast

HIKES = load().hikes
EASY = HIKES["zhongyishan"]  # two hours, in one district
ROCKY = HIKES["jinmianshan"]  # over rocks, so it has a note
OVER_THE_BORDER = HIKES["daxiangshan"]  # from New Taipei to Taipei
TODAY = MONDAY.date()


def at(hour: int, minute: int = 0, day: int = 0) -> datetime:
    return MONDAY.replace(hour=hour, minute=minute) + timedelta(days=day)


@pytest.mark.parametrize(
    ("day", "official"),  # the weather office's table for Taipei: opendata.cwa.gov.tw, A-B0062-001
    [
        ("2026-01-10", "17:22"),
        ("2026-03-20", "18:05"),
        ("2026-06-21", "18:47"),
        ("2026-09-23", "17:50"),
        ("2026-12-04", "17:04"),
        ("2027-02-28", "17:55"),
    ],
)
def test_sunset(day: str, official: str) -> None:
    hour, minute = map(int, official.split(":"))
    there = datetime.combine(date.fromisoformat(day), datetime.min.time(), TAIPEI).replace(hour=hour, minute=minute)
    assert abs(sunset(there.date()) - there) <= timedelta(minutes=2)


def test_a_fine_day() -> None:
    look = window(EASY, TODAY, MONDAY, forecast(), (), dry=True)
    assert isinstance(look, Window)
    assert (look.first, look.last, look.before, look.waits) == (at(10), at(14, 40), DARK, False)
    assert look.sunset == at(17, 13)
    assert look.rain == ((at(9), at(12), 10), (at(12), at(15), 10), (at(15), at(18), 10))


def test_an_hour_to_get_there_then_two_to_walk() -> None:
    assert isinstance(window(EASY, TODAY, at(13, 40), forecast(), (), dry=True), Window)
    assert window(EASY, TODAY, at(13, 41), forecast(), (), dry=True) == DARK
    assert isinstance(window(EASY, TODAY + timedelta(days=1), at(13, 41), forecast(), (), dry=True), Window)
    assert [too_late(EASY, TODAY, now) for now in (at(13, 40), at(13, 41))] == [False, True]


def test_down_before_the_storm_and_not_after_it() -> None:
    noon = forecast(storm=[12])
    look = window(EASY, TODAY, MONDAY, noon, (), dry=False)
    assert isinstance(look, Window)
    assert (look.first, look.last, look.down, look.before) == (at(10), at(10), at(12), STORM)
    assert window(EASY, TODAY, at(9, 1), noon, (), dry=False) == STORM
    alert = Alert("大雨特報", at(6), at(11), TAIPEI_CITY)
    assert window(EASY, TODAY, MONDAY, forecast(), [alert], dry=False) == STORM
    over = forecast(storm=[3])  # but the trail is still a mess
    assert window(EASY, TODAY, MONDAY, over, (), dry=False) == STORM


def test_another_days_storm_leaves_this_one_alone() -> None:
    fine = window(EASY, TODAY, MONDAY, forecast(), (), dry=True)
    later = Alert("大雨特報", at(6, day=1), at(18, day=1), TAIPEI_CITY)
    assert window(EASY, TODAY, MONDAY, forecast(storm=[18, 36], rain=[18, 36]), [later], dry=True) == fine
    assert window(EASY, TODAY + timedelta(days=1), MONDAY, forecast(), [later], dry=True) == STORM


def test_likely_rain_passes() -> None:
    look = window(EASY, TODAY, at(5), forecast(rain=[6, 9]), (), dry=True)
    assert isinstance(look, Window)
    assert (look.first, look.last, look.waits, look.before) == (at(12), at(14, 40), True, DARK)
    look = window(EASY, TODAY, at(5), forecast(rain=[15]), (), dry=True)
    assert isinstance(look, Window)
    assert (look.first, look.last, look.waits, look.before) == (at(6), at(13), False, RAIN)
    all_day = forecast(rain=range(6, 18, 3))
    assert window(EASY, TODAY, MONDAY, all_day, (), dry=True) == RAIN
    assert isinstance(window(EASY, TODAY, MONDAY, all_day, (), dry=False), Window)


def test_rocks_stay_slippery_after_rain_and_any_warning_is_too_much() -> None:
    assert isinstance(window(ROCKY, TODAY, at(5), forecast(), (), dry=True), Window)
    assert window(ROCKY, TODAY, at(5), forecast(rain=[0]), (), dry=True) == RAIN  # before dawn
    wind = Alert("陸上強風特報", at(0), at(23), TAIPEI_CITY)
    assert window(ROCKY, TODAY, at(5), forecast(), [wind], dry=True) == WARNING
    assert isinstance(window(EASY, TODAY, at(5), forecast(), [wind], dry=True), Window)


def test_a_warning_counts_only_in_its_own_city() -> None:
    for city, stormy in ((TAIPEI_CITY, EASY), (NEW_TAIPEI, HIKES["hongludi"])):
        rain = Alert("大雨特報", at(6), at(18), city)
        for hike in (EASY, HIKES["hongludi"]):
            look = window(hike, TODAY, at(5), forecast(), [rain], dry=True)
            assert look == STORM if hike is stormy else isinstance(look, Window)
        assert window(OVER_THE_BORDER, TODAY, at(5), forecast(), [rain], dry=True) == STORM


def test_the_forecast_counts_in_each_district_on_the_way() -> None:
    assert OVER_THE_BORDER.cities == (NEW_TAIPEI, TAIPEI_CITY)
    for district in OVER_THE_BORDER.districts:
        stormy = {**forecast(), district: forecast(storm=[9])[district]}
        assert window(OVER_THE_BORDER, TODAY, at(5), stormy, (), dry=True) == STORM
        unknown = {name: slots for name, slots in forecast().items() if name != district}
        assert window(OVER_THE_BORDER, TODAY, at(5), unknown, (), dry=True) == STORM


def test_hours_that_nobody_forecast_count_as_a_storm() -> None:
    whole = forecast()["臺北市北投區"]
    gap = {"臺北市北投區": [slot for slot in whole if slot.start != at(12)]}
    assert window(EASY, TODAY, MONDAY, gap, (), dry=True) == STORM
    assert window(EASY, TODAY, MONDAY, {}, (), dry=True) == STORM
    later = TODAY + timedelta(days=4)
    assert window(EASY, later, MONDAY, forecast(), (), dry=True) == STORM
    look = window(EASY, later, MONDAY, forecast(), (), dry=True, far=True)  # but it's no wonder on a far day
    assert isinstance(look, Window) and (look.known, look.rain, look.first) == (False, (), at(6, day=4))


def test_never_too_late_and_never_in_heavy_rain() -> None:
    """Random weather, clocks and hikes. The rules are checked minute by minute, not the way that when.py does it."""
    luck = random.Random(7)
    kinds = ("大雨特報", "豪雨特報", "陸上颱風警報", "陸上強風特報", "濃霧特報")
    cities = (TAIPEI_CITY, NEW_TAIPEI)
    walks = 0
    for _ in range(4000):
        now = at(0) + timedelta(minutes=luck.randrange(36 * 60))
        weather = {
            district: [
                replace(slot, rain=luck.choice((0, 10, 30, 60, 70, 90)), storm=luck.random() < 0.05) for slot in slots
            ]
            for district, slots in forecast().items()
        }
        starts = [at(0) + timedelta(hours=luck.randrange(-12, 72)) for _ in range(luck.choice((0, 0, 0, 1, 2)))]
        alerts = [
            Alert(luck.choice(kinds), start, start + timedelta(hours=luck.randrange(1, 24)), luck.choice(cities))
            for start in starts
        ]
        hike, dry = luck.choice(list(HIKES.values())), luck.random() < 0.7
        day = now.date() + timedelta(days=luck.randrange(3))
        look = window(hike, day, now, weather, alerts, dry)
        if isinstance(look, str):
            continue
        walks += 1
        slots = [slot for district in hike.districts for slot in weather[district]]
        assert not any(slot.storm for slot in slots if slot.start.date() == day and slot.start < look.first)
        for start in (look.first, look.last):
            done = start + hike.time
            assert start >= now + timedelta(hours=1) and start.hour >= 6 and start.minute % 10 == 0
            assert start.date() == done.date() == day and done <= sunset(day) - timedelta(minutes=30)
            minute = start
            while minute < done:
                then = [slot for slot in slots if slot.start <= minute < slot.end]
                assert len(then) == len(hike.districts)
                assert not any(slot.storm for slot in then)
                assert not dry or all(slot.rain < WET for slot in then)
                minute += timedelta(minutes=10)
            in_force = [alert for alert in alerts if alert.start < done and alert.end > start]
            in_force = [alert for alert in in_force if any(alert.city in district for district in hike.districts)]
            assert not in_force or (not hike.note and not any(alert.storm for alert in in_force))
        assert look.first <= look.last
    assert walks > 800
