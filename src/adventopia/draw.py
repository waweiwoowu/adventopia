"""The draw: which station, and which of its places to show first; or which hike, and on which day."""

import math
import random
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TypeGuard

from adventopia.hikes import Hike
from adventopia.outside import Closure, News, Notice
from adventopia.places import Place, Station
from adventopia.when import TAIPEI, Alert, Window, window

REMEMBERED = 20  # a chat's last stations, which it doesn't get again
HIKES_REMEMBERED = 10  # and its last hikes
DAYS = 3  # today, tomorrow and the day after: the forecast always reaches these
NEW = timedelta(days=14)  # a hike that a notice named since then may be closed, so it isn't drawn
CLOSED = "closed"  # why not on a day, besides the reasons in when.py
NOTICED, UNREAD, WEATHER = "noticed", "unread", "weather"  # and why not on any of the days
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
    chosen: bool  # whether somebody chose the day
    skipped: tuple[str, ...]  # or else why not on the days before, for each: DARK, RAIN, STORM, WARNING or CLOSED
    wet: bool  # rain is likely on all the days, or on the chosen one, so this is the best there is
    alerts: tuple[Alert, ...]  # warnings for the day that don't rule it out, such as wind
    # What is told of it that doesn't rule it out either. None for what can't be read.
    notices: tuple[Notice, ...] | None  # Taipei's older ones that name it, the newest first
    park: tuple[Notice, ...] | None  # the national park's
    scenic: tuple[Notice, ...] | None  # the scenic area's that say that something is closed
    closures: tuple[Closure, ...] | None  # New Taipei's list: what is over by that day, or only near the way


def hike(
    hikes: Iterable[Hike],
    recent: Sequence[str],
    now: datetime,
    news: News,
    half_day: datetime | None = None,
    chosen: date | None = None,
) -> Outing | None:
    """A hike on the first day that has one: a dry day if there is one, or else a day with rain, but never with a storm.
    It isn't one of the chat's recent ones unless nothing else is left. None if no day will do, or nobody knows.

    For a `half_day` that begins then, it's only on that day, dry, and not a recent one: a station does as well. If
    somebody has `chosen` a day, it's only on that one, even if the forecast doesn't reach it yet."""
    if unread(news, now, chosen):
        return None
    today = now.astimezone(TAIPEI).date()
    days = [today + timedelta(days=ahead) for ahead in range(DAYS)] if chosen is None else [chosen]
    open_ = [one for one in hikes if not _noticed(one, now, news)]

    def fits(seen: Window | str) -> TypeGuard[Window]:
        return isinstance(seen, Window) and (half_day is None or seen.last >= half_day)

    tries = [(again, dry) for again in (False, True) for dry in (True, False)] if half_day is None else [(False, True)]
    for again, dry in tries:
        left = [one for one in open_ if (again or one.id not in recent) and (dry or not one.note)]
        for ahead, day in enumerate(days):
            if half_day is not None and day != half_day.date():
                continue
            if found := [(one, seen) for one in left if fits(seen := _look(one, day, now, news, dry))]:
                one, seen = random.choice(found)
                return Outing(
                    hike=one,
                    window=seen,
                    today=today,
                    chosen=chosen is not None,
                    skipped=tuple(str(_look(one, before, now, news, dry)) for before in days[:ahead]),
                    wet=not dry,
                    alerts=tuple(
                        alert
                        for alert in news.alerts or ()
                        if alert.city in one.cities and alert.start < seen.down and alert.end > seen.first
                    ),
                    notices=_that_name(one.notices, news.notices),
                    park=_that_name(one.park, news.park),
                    scenic=_that_name(one.scenic, news.scenic),
                    closures=_listed(one, news),
                )
    return None


def first_hike(hikes: Iterable[Hike], now: datetime, news: News, chosen: date | None = None) -> Outing | None:
    """The first of them, in this order, that will do on one of the days, or on the `chosen` one: a dry one if there is
    any. None if none will do, or nobody knows."""
    wet = None
    for one in hikes:
        outing = hike([one], (), now, news, chosen=chosen)
        if outing is not None and not outing.wet:
            return outing
        wet = wet or outing
    return wet


def why_not(one: Hike, now: datetime, news: News, chosen: date | None = None, dry: bool = False) -> str:
    """What is against a hike on all of the days: CLOSED, NOTICED, UNREAD if nobody knows the weather there, or else the
    WEATHER. For a `chosen` day it's what is against that one: DARK, RAIN, STORM or WARNING instead of the WEATHER.
    With `dry` it's for a half day, which likely rain rules out too."""
    if _shut(one, chosen or now.astimezone(TAIPEI).date() + timedelta(days=DAYS - 1), news):
        return CLOSED
    if _noticed(one, now, news):
        return NOTICED
    unknown = any(district not in (news.forecast or {}) for district in one.districts)
    if unread(news, now, chosen) or (unknown and not _far(chosen, now)):
        return UNREAD
    if chosen is None:
        return WEATHER
    seen = _look(one, chosen, now, news, dry or bool(one.note))
    return seen if isinstance(seen, str) else seen.before  # for a half day, it can come too soon


def unread(news: News, now: datetime, chosen: date | None = None) -> bool:
    """Whether the weather can't be read, though the forecast reaches the days, or the `chosen` one."""
    return (news.forecast is None or news.alerts is None) and not _far(chosen, now)


def _far(chosen: date | None, now: datetime) -> bool:
    """Whether the forecast may not reach that day yet."""
    return chosen is not None and (chosen - now.astimezone(TAIPEI).date()).days >= DAYS


def _look(one: Hike, day: date, now: datetime, news: News, dry: bool) -> Window | str:
    """When to walk it that day, or why not."""
    if _shut(one, day, news):
        return CLOSED
    return window(one, day, now, news.forecast or {}, news.alerts or (), dry, _far(day, now))


def _shut(one: Hike, day: date, news: News) -> bool:
    """Whether it's closed that day, by the table or by New Taipei's list."""
    lines = [line for line in _listed(one, news) or () if not any(word in line.text for word in one.still_open)]
    return (one.closed is not None and day <= one.closed) or any(line.on(day) for line in lines)


def _listed(one: Hike, news: News) -> tuple[Closure, ...] | None:
    """The lines of New Taipei's list that name it, in its own districts: 獅頭山公園 is in another one."""
    if news.closures is None:
        return None
    near = [line for line in news.closures if line.district in ("", *one.districts)]
    return tuple(line for line in near if any(word in line.text for word in one.closures))


def _noticed(one: Hike, now: datetime, news: News) -> bool:
    """Whether a new notice names it."""
    said = ((one.notices, news.notices), (one.park, news.park), (one.scenic, news.scenic))
    named = [_that_name(words, notices) for words, notices in said]
    return any(now - notice.date < NEW for notices in named for notice in notices or ())


def _that_name(words: Collection[str], notices: Iterable[Notice] | None) -> tuple[Notice, ...] | None:
    if notices is None:
        return None
    return tuple(one for one in notices if any(word in one.title + one.text for word in words))
