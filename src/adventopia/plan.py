"""The day that somebody chose for an idea. The buttons carry it after what they carry anyway, as in h@20270102, so the
next idea from such a button is for the same day. If it's to take the place of a plan, they carry that plan's number
too, as in h@20270102~12. The chat's plans, which store.py keeps, are such ideas with a day:

    i:hushan            a hike                  o:R28:7:0          a station, with a page of its places
    j:hushan            half a day with it      s:R28:Q1+Q2        half a day there, at these places
"""

from datetime import date, datetime, timedelta
from typing import NamedTuple

WEEKS, PAGES = 4, 6  # that the calendar shows at a time, and how often one can turn: nearly half a year in all
SHOWN = 30  # plans in the list, the soonest first
WAITS = 30  # days that a plan stays after its own, for somebody to say whether they went
THEN = r"(?:@\d{8})?(?:~\d+)?"  # at the end of what a button carries, for the patterns in bot.py


class Then(NamedTuple):
    """The day that somebody chose, and the number of the plan that they are changing."""

    day: date | None = None
    number: int | None = None


ANY = Then()


def on(data: str, then: Then) -> str:
    """What a button carries, for that day and that plan if there is one."""
    day = "" if then.day is None else f"@{then.day:%Y%m%d}"
    return f"{data}{day}" if then.number is None else f"{data}{day}~{then.number}"


def split(data: str) -> tuple[str, Then]:
    """What a button carries, and its day and its plan."""
    data, _, number = data.partition("~")
    idea, _, day = data.partition("@")
    return idea, Then(datetime.strptime(day, "%Y%m%d").date() if day else None, int(number) if number else None)


def same(one: str, other: str) -> bool:
    """Whether two ideas are the same, whichever page of a station's places they show."""
    return one == other or (one[0] == other[0] == "o" and one.split(":")[1] == other.split(":")[1])


def same_place(one: str, other: str) -> bool:
    """Whether two ideas are about the same hike or station, such as half a day at a station and the station itself."""
    return one.split(":")[1] == other.split(":")[1]


def weeks(first: date, page: int) -> list[list[date]]:
    """A page of the calendar, from Monday to Sunday. The first page begins with the week of the first day that will
    do, and so may have a few days before it."""
    monday = first - timedelta(days=first.weekday()) + timedelta(weeks=page * WEEKS)
    return [[monday + timedelta(weeks=week, days=day) for day in range(7)] for week in range(WEEKS)]


def months(first: date, page: int) -> dict[date, list[list[date | None]]]:
    """The same page by months, each by its first day. A week in two months has a row in both. None is for a day of the
    other month, or before the first that will do."""
    found: dict[date, list[list[date | None]]] = {}
    for week in weeks(first, page):
        for month in dict.fromkeys(day.replace(day=1) for day in week):
            row = [day if day >= first and day.replace(day=1) == month else None for day in week]
            if any(row):
                found.setdefault(month, []).append(row)
    return found


def page_of(day: date, first: date) -> int:
    """The page that shows the day."""
    monday = first - timedelta(days=first.weekday())
    return min(max((day - monday).days // (7 * WEEKS), 0), PAGES - 1)
