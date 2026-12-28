"""When a hike can be walked: never in heavy rain, and down before dark. What isn't known counts as a no, but for a day
that somebody chose and that no forecast reaches yet."""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from adventopia.hikes import Hike

TAIPEI = timezone(timedelta(hours=8))  # whatever the clock of the machine says
MORNING = time(6)  # nobody sets off earlier
AWAY = timedelta(hours=1)  # from a draw to the start of the hike: nobody is there yet
DUSK = timedelta(minutes=30)  # down this long before sunset: under the trees it's dark early
WET = 70  # per cent: when rain is this likely, another hour or day is better

DARK, RAIN, STORM, WARNING = "dark", "rain", "storm", "warning"  # why not on a day, or not until later


@dataclass(frozen=True)
class Slot:
    """A few hours of a district's forecast."""

    start: datetime
    end: datetime
    rain: int  # the chance in per cent
    storm: bool  # thunder: that's when it pours


@dataclass(frozen=True)
class Alert:
    """A warning for a city."""

    name: str
    start: datetime
    end: datetime
    city: str

    @property
    def storm(self) -> bool:
        return "雨" in self.name or "颱風" in self.name


type Forecast = Mapping[str, Sequence[Slot]]  # by district, each with its city


@dataclass(frozen=True)
class Window:
    """When to set off on a day, to be down before what comes."""

    day: date
    first: datetime
    last: datetime
    down: datetime  # when to be down
    before: str  # what comes then: DARK, RAIN, STORM or WARNING
    waits: bool  # whether `first` is later than it had to be, for the rain to pass
    sunset: datetime
    rain: tuple[tuple[datetime, datetime, int], ...]  # the hours of the day that have a forecast, and their chance
    known: bool = True  # whether the forecast reaches the whole day


def sunset(day: date) -> datetime:
    """In Taipei, to a minute or so (the formula of NOAA's solar calculator)."""
    latitude, longitude = math.radians(25.1), 121.55
    year = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1 + (18 - 8 - 12) / 24)
    clock = 0.000075 + 0.001868 * math.cos(year) - 0.032077 * math.sin(year)
    clock = 229.18 * (clock - 0.014615 * math.cos(2 * year) - 0.040849 * math.sin(2 * year))
    height = 0.006918 - 0.399912 * math.cos(year) + 0.070257 * math.sin(year)
    height += -0.006758 * math.cos(2 * year) + 0.000907 * math.sin(2 * year)
    height += -0.002697 * math.cos(3 * year) + 0.00148 * math.sin(3 * year)
    turn = math.cos(math.radians(90.833)) / (math.cos(latitude) * math.cos(height))
    turn = math.degrees(math.acos(turn - math.tan(latitude) * math.tan(height)))
    minutes = 720 + 4 * (120 - longitude + turn) - clock
    return datetime.combine(day, time(), TAIPEI) + timedelta(minutes=round(minutes))


def too_late(hike: Hike, day: date, now: datetime) -> bool:
    """Whether they can't be down before dark any more that day."""
    return _earliest(day, now) + hike.time > sunset(day) - DUSK


def window(
    hike: Hike, day: date, now: datetime, forecast: Forecast, alerts: Iterable[Alert], dry: bool, far: bool = False
) -> Window | str:
    """When to walk it that day. If not at all, why not: DARK, RAIN, STORM or WARNING. With `dry` it also keeps out of
    the hours when rain is likely, without it only out of heavy rain. A `far` day may be one that the forecast doesn't
    reach yet, or only in part: then what it says of the day still counts."""
    if too_late(hike, day, now):
        return DARK
    midnight, earliest, set_ = datetime.combine(day, time(), TAIPEI), _earliest(day, now), sunset(day)
    dark = set_ - DUSK

    known = all(_covers(forecast.get(district, ()), earliest, dark) for district in hike.districts)
    if not known and not far:
        return STORM  # for all we know
    slots = [slot for district in hike.districts for slot in forecast.get(district, ())]
    slots = [slot for slot in slots if slot.end > midnight and slot.start < dark]
    alerts = [alert for alert in alerts if alert.city in hike.cities]
    alerts = [alert for alert in alerts if alert.end > max(now, midnight) and alert.start < dark]

    # A storm ends the day, since the trails stay bad after it. Likely rain passes, but not for rock and ropes: those
    # hikes have a note, and any warning is one too many for them.
    exposed = bool(hike.note)
    storms = [(slot.start, dark, STORM) for slot in slots if slot.storm]
    storms += [(alert.start, dark, STORM) for alert in alerts if alert.storm]
    warnings = [(alert.start, dark, WARNING) for alert in alerts if exposed]
    rains = [(slot.start, dark if exposed else slot.end, RAIN) for slot in slots if dry and slot.rain >= WET]

    bad: list[tuple[datetime, datetime, str]] = []
    for why, more in ((STORM, storms), (WARNING, warnings), (RAIN, rains)):
        bad += more
        length, first, down, before = _longest(earliest, dark, bad)
        if length < hike.time:
            return why

    chances: dict[tuple[datetime, datetime], int] = {}
    for slot in slots:
        if slot.end > earliest:
            chances[slot.start, slot.end] = max(slot.rain, chances.get((slot.start, slot.end), 0))
    rain = tuple((*hours, chance) for hours, chance in sorted(chances.items()))
    last = _ten_minutes(down - hike.time, up=False)
    return Window(day, first, last, down, before, first > earliest, set_, rain, known)


def _earliest(day: date, now: datetime) -> datetime:
    return max(datetime.combine(day, MORNING, TAIPEI), _ten_minutes(now + AWAY, up=True))


def _longest(
    start: datetime, dark: datetime, bad: list[tuple[datetime, datetime, str]]
) -> tuple[timedelta, datetime, datetime, str]:
    """The longest time between the bad ones: its length, start and end, and what comes then."""
    free = [(timedelta(), start, start, DARK)]
    for begins, ends, what in sorted(bad):
        if begins > start:
            free.append((begins - start, start, begins, what))
        start = max(start, ends)
    if start < dark:
        free.append((dark - start, start, dark, DARK))
    return max(free)


def _covers(slots: Iterable[Slot], start: datetime, end: datetime) -> bool:
    for slot in sorted(slots, key=lambda slot: slot.start):
        if slot.start <= start:
            start = max(start, slot.end)
    return start >= end


def _ten_minutes(moment: datetime, up: bool) -> datetime:
    over = timedelta(minutes=moment.minute % 10, seconds=moment.second, microseconds=moment.microsecond)
    return moment - over + (timedelta(minutes=10) if up and over else timedelta())
