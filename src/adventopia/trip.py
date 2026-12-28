"""A half day out: a station, one or two of its places, and something to eat, in a loose order; or a hike, and something
to eat after it. It names only what won't wait: when a place closes or opens, the sunset, and the last bus home."""

import asyncio
import random
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import islice

from adventopia import draw
from adventopia.draw import Outing
from adventopia.google import Google, Hours, Restaurant, Silent
from adventopia.hikes import Hike, Point
from adventopia.outside import News
from adventopia.places import NIGHT_MARKET, Place, Station
from adventopia.when import AWAY, TAIPEI, sunset

HALF_DAY = timedelta(hours=5)
STAY = timedelta(hours=1)  # a place must be open this long while they're out
FIRST, LAST = time(9), time(18)  # nobody sets off earlier; and when it's later than that, it's for tomorrow
# On a day that somebody chose, they may go at any hour. From then on a museum is still open, and a night market soon.
AFTERNOON = time(13)
EVENING = time(17)  # when a night market begins, and when a museum closes if nobody knows better
SOON = time(19)  # what closes later than this can wait, unless they're still out then
BY_DAY = {"museum", "house"}
BY_LIGHT = {"park", "campus"}  # nothing to see there in the dark
SUNSETS = BY_LIGHT | {"water"}
SIGHTS = 2
ASKED = 4  # places at a station, at most: each costs a request to Google
STATIONS = 3  # that it tries, if all is closed
CLIMBS = 0.25  # how often it's a hike, if one will do
RIDE = timedelta(hours=1)  # on the way home, with the wait for the bus
LONGEST = HALF_DAY - STAY - RIDE  # a hike that leaves the time for a meal
AHEAD = timedelta(days=6)  # for how long Google says the hours: today, and the six days after it


@dataclass(frozen=True)
class Visit:
    """When a place or a restaurant can be visited in the half day, as far as somebody knows."""

    known: bool  # whether Google knows its hours
    opens: datetime | None  # if that's only after they set off
    closes: datetime | None  # if that won't wait
    sunset: datetime | None  # the same

    @property
    def until(self) -> datetime:
        """What comes first of the two, or the end of time: what won't wait is named first."""
        return min((when for when in (self.closes, self.sunset) if when), default=datetime.max.replace(tzinfo=TAIPEI))


@dataclass(frozen=True)
class Trip:
    station: Station
    today: date
    late: bool  # whether it's for the day after, since it was too late
    start: datetime
    sights: tuple[
        tuple[Place, int, Visit], ...
    ]  # with the minutes on foot from the station; what closes first is first
    meal: tuple[Restaurant, Visit] | None  # None if Google named none, or if one of the sights is a night market

    @property
    def market(self) -> bool:
        return any(place.kind == NIGHT_MARKET for place, _, _ in self.sights)

    @property
    def googled(self) -> bool:
        """Whether something in it is from Google, which must then be named."""
        return self.meal is not None or any(visit.known for _, _, visit in self.sights)


@dataclass(frozen=True)
class Climb:
    """A half day with a hike."""

    outing: Outing
    meal: tuple[Restaurant, Visit] | None  # near its end; None if Google named none


def setting_off(now: datetime, chosen: date | None = None, clock: time = FIRST) -> datetime:
    """An hour from now, or tomorrow morning if that's too late for half a day. Or at that `clock` on the later day that
    somebody has `chosen`."""
    now = now.astimezone(TAIPEI)
    if chosen is not None and chosen > now.date():
        return datetime.combine(chosen, clock, TAIPEI)
    morning = datetime.combine(now.date(), FIRST, TAIPEI)
    if now + AWAY > datetime.combine(now.date(), LAST, TAIPEI):
        return morning + timedelta(days=1)
    return max(morning, now + AWAY)


def visit(kind: str, hours: Hours | None, start: datetime, end: datetime | None = None) -> Visit | None:
    """When to be at a place of that kind in the half day from `start` on, or until `end`. None if it isn't open long
    enough. If nobody knows its hours, only what its kind says counts."""
    day, end = start.date(), end or start + HALF_DAY
    evening, soon = (datetime.combine(day, clock, TAIPEI) for clock in (EVENING, SOON))
    dark = sunset(day) if kind in SUNSETS else None
    for opens, closes in ((start, end + HALF_DAY),) if hours is None else hours:
        if kind == NIGHT_MARKET:
            opens = max(opens, evening)
        if kind in BY_DAY and hours is None:
            closes = evening
        if min(closes, end, dark if dark and kind in BY_LIGHT else end) - max(opens, start) >= STAY:
            return Visit(
                known=hours is not None,
                opens=opens if hours is not None and opens > start else None,
                closes=closes if hours is not None and closes <= max(end, soon) else None,
                sunset=dark if dark and dark > start else None,
            )
    return None


async def trip(
    stations: Iterable[Station], now: datetime, google: Google | None, chosen: date | None = None
) -> Trip | None:
    """A half day at the first of these stations, in this order, that has one, on the `chosen` day if there is one.
    Without Google it still comes, and nobody knows the hours. None if nothing is open at a few stations."""
    start, today = setting_off(now, chosen, AFTERNOON), now.astimezone(TAIPEI).date()
    google = google if start.date() <= today + AHEAD else None
    left = (one for one in stations if _enough([place for place, _ in _possible(one, start)]))
    for station in islice(left, STATIONS):
        walks = _possible(station, start)
        random.shuffle(walks)
        walks.sort(key=lambda walk: walk[0].stars, reverse=True)  # the great ones first
        sights, google = await _open(walks[:ASKED], start, google)
        if _enough([place for place, _, _ in sights]):
            sights.sort(key=lambda sight: sight[2].until)
            found = Trip(station, today, start.date() > (chosen or today), start, tuple(sights), None)
            if found.market or google is None:
                return found
            return replace(found, meal=await _meal(sights[-1][0].at, start, start + HALF_DAY, google))
    return None


async def climb(
    hikes: Iterable[Hike],
    recent: Sequence[str],
    now: datetime,
    news: News,
    google: Google | None,
    chosen: date | None = None,
) -> Climb | None:
    """A half day with a hike that isn't one of the chat's recent ones, and a meal where it ends, before the last bus
    home, on the `chosen` day if there is one. None if no hike will do then."""
    start = setting_off(now, chosen)
    then = chosen if chosen == start.date() else None  # or it's too late by now, and the outing says so
    outing = draw.hike([one for one in hikes if one.time <= LONGEST], recent, now, news, start, then)
    if outing is None:
        return None
    if google is None or start.date() > now.astimezone(TAIPEI).date() + AHEAD:
        return Climb(outing, None)
    start, last = max(start, outing.window.first), outing.hike.end.last
    down, end = start + outing.hike.time, start + HALF_DAY
    if last is not None:
        end = min(end, datetime.combine(start.date(), last, TAIPEI))
    return Climb(outing, await _meal(outing.hike.end.at, down, end, google))


def only(station: Station, ids: Collection[str]) -> Station:
    """The station with only these of its places, for the same half day on another day."""
    return replace(station, walks=tuple(walk for walk in station.walks if walk[0].id in ids))


def has_one(station: Station) -> bool:
    """Whether the station is good for half a day, at the right hour."""
    return station.worth and _enough([place for place, _ in station.walks])


def _possible(station: Station, start: datetime) -> list[tuple[Place, int]]:
    """Its places that make sense at that time of the day, as far as one can say without Google."""
    return [walk for walk in station.walks if visit(walk[0].kind, None, start)]


def _enough(places: Sequence[Place]) -> bool:
    """Two ideas: two places, or one and a meal. A night market is the meal."""
    return len(places) > 1 or (len(places) == 1 and places[0].kind != NIGHT_MARKET)


async def _open(
    walks: list[tuple[Place, int]], start: datetime, google: Google | None
) -> tuple[list[tuple[Place, int, Visit]], Google | None]:
    """The first of them that are open. Also gives Google back, or None once it's silent, so that nobody waits for it
    again."""

    async def hours(place: Place) -> Hours | None:
        return await google.hours(place) if google is not None else None

    found: list[tuple[Place, int, Visit]] = []
    while walks and len(found) < SIGHTS:
        asked, walks = walks[: SIGHTS - len(found)], walks[SIGHTS - len(found) :]
        answers = await asyncio.gather(*(hours(place) for place, _ in asked), return_exceptions=True)
        for (place, minutes), answer in zip(asked, answers, strict=True):
            if isinstance(answer, Silent):
                google, answer = None, None
            elif isinstance(answer, BaseException):
                raise answer
            if (seen := visit(place.kind, answer, start)) is not None:
                found.append((place, minutes, seen))
    return found, google


async def _meal(at: Point, start: datetime, end: datetime, google: Google) -> tuple[Restaurant, Visit] | None:
    """A restaurant near the point, surely open for long enough between the two."""
    try:
        restaurants = await google.restaurants(at)
    except Silent:
        return None
    seen = [(one, visit("restaurant", one.hours, start, end)) for one in restaurants if one.hours is not None]
    fits = [(one, when) for one, when in seen if when is not None]
    return random.choice(fits) if fits else None
