"""The day that somebody chose for an idea. The bot remembers no plan: the buttons carry the day, after what they carry
anyway, as in h@20270102. So the next idea from such a button is for the same day."""

from datetime import date, datetime, timedelta

WEEKS, PAGES = 4, 6  # that the calendar shows at a time, and how often one can turn: nearly half a year in all
DAY = r"(?:@\d{8})?"  # at the end of what a button carries, for the patterns in bot.py


def on(data: str, day: date | None) -> str:
    """What a button carries, for that day if there is one."""
    return data if day is None else f"{data}@{day:%Y%m%d}"


def split(data: str) -> tuple[str, date | None]:
    """What a button carries, and its day."""
    idea, _, day = data.partition("@")
    return idea, datetime.strptime(day, "%Y%m%d").date() if day else None


def weeks(first: date, page: int) -> list[list[date]]:
    """A page of the calendar, from Monday to Sunday. The first page begins with the week of the first day that will
    do, and so may have a few days before it."""
    monday = first - timedelta(days=first.weekday()) + timedelta(weeks=page * WEEKS)
    return [[monday + timedelta(weeks=week, days=day) for day in range(7)] for week in range(WEEKS)]


def page_of(day: date, first: date) -> int:
    """The page that shows the day."""
    monday = first - timedelta(days=first.weekday())
    return min(max((day - monday).days // (7 * WEEKS), 0), PAGES - 1)
