"""The draw: which station, and which of its places to show first; or which hike, and on which day."""

import math
import random
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TypeGuard

from adventopia.hikes import Hike
from adventopia.outside import News, Notice
from adventopia.places import Place, Station
from adventopia.when import TAIPEI, Alert, Window, window

REMEMBERED = 20  # a chat's last stations, which it doesn't get again
HIKES_REMEMBERED = 10  # and its last hikes
DAYS = 3  # today, tomorrow and the day after
NEW = timedelta(days=14)  # a hike that a notice named since then may be closed, so it isn't drawn
CLOSED = "closed"  # why not on a day, besides the reasons in when.py
NOTICED, WEATHER = "noticed", "weather"  # and why not on any of the days
SHOWN = 3  # places at a time
FAR = 1  # stars that a place 15 minutes away loses: it often has a nearer station of its own
LUCK = 1  # stars that chance adds at most


def order(stations: Iterable[Station], recent: Sequence[str]) -> list[Station]:
    """All of them as chance has it, but the chat's recent ones last, and of those the one from longest ago first."""
    stations = list(stations)
    random.shuffle(stations)
    return sorted(stations, key=lambda one: -(recent.index(one.key) if one.key in recent else len(recent)))


def pages(station: Station) -> int:
    return max(1, math.ceil(len(station.walks) / SHOWN))


def page(station: Station, seed: int, number: int) -> list[tuple[Place, int]]:
    """Some of the station's places, nearest first. The pages of one seed have each place once: the better and nearer
    ones mostly on the first, and on each page different kinds where there are. The same seed always gives the same
    pages, so that a message's buttons still work after a restart."""
    luck = random.Random(seed)

    def appeal(walk: tuple[Place, int]) -> float:
        place, minutes = walk
        return place.stars - minutes / 15 * FAR + luck.random() * LUCK

    left = sorted(station.walks, key=appeal, reverse=True)
    for _ in range(number % pages(station) + 1):
        shown: list[tuple[Place, int]] = []
        while left and len(shown) < SHOWN:
            kinds = {place.kind for place, _ in shown}
            pick = next((walk for walk in left if walk[0].kind not in kinds), left[0])
            left.remove(pick)
            shown.append(pick)
    return sorted(shown, key=lambda walk: walk[1])


@dataclass(frozen=True)
class Outing:
    hike: Hike
    window: Window
    today: date
    skipped: tuple[str, ...]  # why not on the days before, one for each: DARK, RAIN, STORM, WARNING or CLOSED
    wet: bool  # rain is likely on all the days, so this is the best there is
    alerts: tuple[Alert, ...]  # warnings for the day that don't rule it out, such as wind
    notices: tuple[Notice, ...] | None  # the city's older ones that name it, the newest first; None if it can't be read
    park: tuple[Notice, ...] | None  # and the national park's


def hike(
    hikes: Iterable[Hike], recent: Sequence[str], now: datetime, news: News, half_day: datetime | None = None
) -> Outing | None:
    """A hike on the first day that has one: a dry day if there is one, or else a day with rain, but never with a storm.
    It isn't one of the chat's recent ones unless nothing else is left. None if no day will do, or nobody knows.

    For a `half_day` that begins then, it's only on that day, dry, and not a recent one: a station does as well."""
    if news.forecast is None or news.alerts is None:
        return None
    forecast, alerts = news.forecast, news.alerts
    today = now.astimezone(TAIPEI).date()
    days = [today + timedelta(days=ahead) for ahead in range(DAYS)]
    open_ = [one for one in hikes if not _noticed(one, now, news)]

    def look(one: Hike, day: date, dry: bool) -> Window | str:
        closed = one.closed is not None and day <= one.closed
        return CLOSED if closed else window(one, day, now, forecast, alerts, dry)

    def fits(seen: Window | str) -> TypeGuard[Window]:
        return isinstance(seen, Window) and (half_day is None or seen.last >= half_day)

    tries = [(again, dry) for again in (False, True) for dry in (True, False)] if half_day is None else [(False, True)]
    for again, dry in tries:
        left = [one for one in open_ if (again or one.id not in recent) and (dry or not one.note)]
        for ahead, day in enumerate(days):
            if half_day is not None and day != half_day.date():
                continue
            if found := [(one, seen) for one in left if fits(seen := look(one, day, dry))]:
                one, seen = random.choice(found)
                return Outing(
                    hike=one,
                    window=seen,
                    today=today,
                    skipped=tuple(str(look(one, before, dry)) for before in days[:ahead]),
                    wet=not dry,
                    alerts=tuple(a for a in alerts if a.start < seen.down and a.end > seen.first),
                    notices=_that_name(one.notices, news.notices),
                    park=_that_name(one.park, news.park),
                )
    return None


def first_hike(hikes: Iterable[Hike], now: datetime, news: News) -> Outing | None:
    """The first of them, in this order, that will do on one of the days: a dry one if there is any. None if none will
    do, or nobody knows."""
    wet = None
    for one in hikes:
        outing = hike([one], (), now, news)
        if outing is not None and not outing.wet:
            return outing
        wet = wet or outing
    return wet


def why_not(one: Hike, now: datetime, news: News) -> str:
    """What is against a hike on all of the days: CLOSED, NOTICED or, if it's neither, the WEATHER."""
    if one.closed is not None and one.closed >= now.astimezone(TAIPEI).date() + timedelta(days=DAYS - 1):
        return CLOSED
    return NOTICED if _noticed(one, now, news) else WEATHER


def _noticed(one: Hike, now: datetime, news: News) -> bool:
    """Whether a new notice names it."""
    named = (_that_name(one.notices, news.notices), _that_name(one.park, news.park))
    return any(now - notice.date < NEW for notices in named for notice in notices or ())


def _that_name(words: Collection[str], notices: Iterable[Notice] | None) -> tuple[Notice, ...] | None:
    if notices is None:
        return None
    return tuple(one for one in notices if any(word in one.title + one.text for word in words))
