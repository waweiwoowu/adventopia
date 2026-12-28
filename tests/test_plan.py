import re
from datetime import date, timedelta

import pytest

from adventopia import plan, texts
from adventopia.places import load

MONDAY, NEW_YEAR = date(2026, 12, 28), date(2027, 1, 1)


def test_a_button_carries_its_day_and_gives_it_back() -> None:
    assert plan.on("h", None) == "h" and plan.split("h") == ("h", None)
    assert plan.on("o:R28:7:0", NEW_YEAR) == "o:R28:7:0@20270101"
    assert plan.split("o:R28:7:0@20270101") == ("o:R28:7:0", NEW_YEAR)
    for data in ("h", "h@20270101"):
        assert re.fullmatch(f"h{plan.DAY}", data)
    assert not re.fullmatch(f"h{plan.DAY}", "h@2027")


def test_the_longest_button_fits_into_telegrams_64_bytes() -> None:
    places = load()
    station = max(places.stations, key=len)
    ids = sorted({place.id for one in places.stations.values() for place, _ in one.walks}, key=len)[-2:]
    longest = plan.on(f"w:t:{station}:{len(places.stations)}:{'+'.join(ids)}", NEW_YEAR)
    assert len(longest) <= 64, longest


@pytest.mark.parametrize("ahead", range(7))
def test_the_calendar_has_each_day_once_from_the_first_on(ahead: int) -> None:
    first = MONDAY + timedelta(days=ahead)
    pages = [plan.weeks(first, page) for page in range(plan.PAGES)]
    days = [day for page in pages for week in page for day in week]
    assert days == [MONDAY + timedelta(days=n) for n in range(7 * plan.WEEKS * plan.PAGES)] and first in days[:7]
    for number, page in enumerate(pages):
        assert all(week[0].weekday() == 0 for week in page)
        shown = [texts.in_the_calendar(day, "en") for week in page for day in week]
        assert len(set(shown)) == len(shown)  # no two buttons of a page say the same
        assert {plan.page_of(day, first) for week in page for day in week} == {number}
    assert plan.page_of(first + timedelta(days=999), first) == plan.PAGES - 1


def test_the_calendar_says_where_a_month_begins() -> None:
    assert [texts.in_the_calendar(day, "zh") for day in (MONDAY, NEW_YEAR)] == ["28", "1/1"]
    assert [texts.in_the_calendar(day, "en") for day in (MONDAY, NEW_YEAR)] == ["28", "1 Jan"]
    assert [len(texts.weekdays(language)) for language in ("zh", "en")] == [7, 7]
