import re
from datetime import date, timedelta

import pytest

from adventopia import plan, texts
from adventopia.places import load
from adventopia.plan import Then

MONDAY, NEW_YEAR = date(2026, 12, 28), date(2027, 1, 1)


def test_a_button_carries_its_day_and_gives_it_back() -> None:
    for idea, then, data in (
        ("h", plan.ANY, "h"),
        ("o:R28:7:0", Then(NEW_YEAR), "o:R28:7:0@20270101"),
        ("s:R28:Q1+Q2", Then(NEW_YEAR, 12), "s:R28:Q1+Q2@20270101~12"),
        ("v", Then(None, 12), "v~12"),
    ):
        assert plan.on(idea, then) == data and plan.split(data) == (idea, then)
        assert re.fullmatch(re.escape(idea) + plan.THEN, data)
    assert not any(re.fullmatch(f"h{plan.THEN}", data) for data in ("h@2027", "h~", "h~12@20270101"))


def test_the_longest_button_fits_into_telegrams_64_bytes() -> None:
    places = load()
    station = max(places.stations, key=len)
    ids = sorted({place.id for one in places.stations.values() for place, _ in one.walks}, key=len)[-2:]
    longest = plan.on(f"w:t:{station}:{len(places.stations)}:{'+'.join(ids)}", Then(NEW_YEAR, 99_999))
    assert len(longest) <= 64, longest


def test_a_station_is_the_same_idea_whichever_places_it_shows() -> None:
    assert plan.same("o:R28:7:0", "o:R28:7:1") and plan.same("i:hushan", "i:hushan")
    for one, other in (
        ("o:R28:7:0", "o:R05:7:0"),
        ("o:R28:7:0", "s:R28:Q1"),
        ("s:R28:Q1", "s:R28:Q1+Q2"),
        ("i:hushan", "j:hushan"),
    ):
        assert not plan.same(one, other) and not plan.same(other, one)


def test_half_a_day_at_a_station_is_the_same_place_as_the_station() -> None:
    assert plan.same_place("o:R28:7:0", "s:R28:Q1+Q2") and plan.same_place("i:hushan", "j:hushan")
    assert not plan.same_place("o:R28:7:0", "o:R05:7:0") and not plan.same_place("i:hushan", "i:maokong")


@pytest.mark.parametrize("ahead", range(7))
def test_the_calendar_has_each_day_once_from_the_first_on(ahead: int) -> None:
    first = MONDAY + timedelta(days=ahead)
    pages = [plan.weeks(first, page) for page in range(plan.PAGES)]
    days = [day for page in pages for week in page for day in week]
    assert days == [MONDAY + timedelta(days=n) for n in range(7 * plan.WEEKS * plan.PAGES)] and first in days[:7]
    for number, page in enumerate(pages):
        assert all(week[0].weekday() == 0 for week in page)
        shown = [day.day for week in page for day in week]
        assert len(set(shown)) == len(shown)  # no two buttons of a page say the same
        assert {plan.page_of(day, first) for week in page for day in week} == {number}
    assert plan.page_of(first + timedelta(days=999), first) == plan.PAGES - 1


def test_each_month_has_its_own_rows() -> None:
    """The page of 28 December 2026, a Monday, from its second day on."""
    page = plan.months(MONDAY + timedelta(days=1), 0)
    assert [texts.month(month, "zh") for month in page] == ["2026 年 12 月", "2027 年 1 月"]
    assert [texts.month(month, "en") for month in page] == ["December 2026", "January 2027"]
    old, new = ([[day.day if day else None for day in week] for week in weeks] for weeks in page.values())
    assert old == [[None, 29, 30, 31, None, None, None]]
    assert new[:2] == [[None, None, None, None, 1, 2, 3], [4, 5, 6, 7, 8, 9, 10]] and len(new) == 4
    assert [texts.month(month, "zh") for month in plan.months(NEW_YEAR, 0)] == ["2027 年 1 月"]  # December is over


def test_the_months_have_the_same_days_as_the_weeks() -> None:
    for ahead in range(400):
        first = MONDAY + timedelta(days=ahead)
        for page in (0, 1, plan.PAGES - 1):
            months = plan.months(first, page)
            days = [day for weeks in months.values() for week in weeks for day in week if day]
            assert days == [day for week in plan.weeks(first, page) for day in week if day >= first]
            for month, weeks in months.items():
                assert all((day.year, day.month) == (month.year, month.month) for week in weeks for day in week if day)
                assert all(day.weekday() == n for week in weeks for n, day in enumerate(week) if day)


def test_the_weekdays() -> None:
    assert [len(texts.weekdays(language)) for language in ("zh", "en")] == [7, 7]
