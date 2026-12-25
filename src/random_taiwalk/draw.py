"""The draw: which station, and which of its places to show first; or which hike, and on which day."""

import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from random_taiwalk.hikes import Hike
from random_taiwalk.outside import News, Notice
from random_taiwalk.places import Place, Station
from random_taiwalk.when import TAIPEI, Alert, Window, window

REMEMBERED = 20  # a chat's last stations, which it doesn't get again
HIKES_REMEMBERED = 10  # and its last hikes
DAYS = 3  # today, tomorrow and the day after
NEW = timedelta(days=14)  # a hike that a notice named since then may be closed, so it isn't drawn
CLOSED = "closed"  # why not on a day, besides the reasons in when.py
SHOWN = 3  # places at a time
FAR = 1  # stars that a place 15 minutes away loses: it often has a nearer station of its own
LUCK = 1  # stars that chance adds at most


def station(stations: Iterable[Station], recent: Sequence[str]) -> Station:
    """Any station but the chat's recent ones."""
    return random.choice([one for one in stations if one.key not in recent])


def pages(station: Station) -> int:
    return math.ceil(len(station.walks) / SHOWN)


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
    notices: tuple[Notice, ...] | None  # older ones that name it, the newest first; None if they can't be read


def hike(hikes: Iterable[Hike], recent: Sequence[str], now: datetime, news: News) -> Outing | None:
    """A hike on the first day that has one: a dry day if there is one, or else a day with rain, but never with a storm.
    It isn't one of the chat's recent ones unless nothing else is left. None if no day will do, or nobody knows."""
    if news.forecast is None or news.alerts is None:
        return None
    forecast, alerts = news.forecast, news.alerts
    today = now.astimezone(TAIPEI).date()
    days = [today + timedelta(days=ahead) for ahead in range(DAYS)]
    named = {one: _that_name(one, news.notices or ()) for one in hikes}
    open_ = [one for one, notices in named.items() if not any(now - notice.date < NEW for notice in notices)]

    def look(one: Hike, day: date, dry: bool) -> Window | str:
        closed = one.closed is not None and day <= one.closed
        return CLOSED if closed else window(one, day, now, forecast, alerts, dry)

    for again in (False, True):
        left = [one for one in open_ if again or one.id not in recent]
        for dry in (True, False):
            for ahead, day in enumerate(days):
                looks = {one: look(one, day, dry) for one in left if dry or not one.note}
                if fits := [(one, seen) for one, seen in looks.items() if isinstance(seen, Window)]:
                    one, seen = random.choice(fits)
                    return Outing(
                        hike=one,
                        window=seen,
                        today=today,
                        skipped=tuple(str(look(one, before, dry)) for before in days[:ahead]),
                        wet=not dry,
                        alerts=tuple(a for a in alerts if a.start < seen.down and a.end > seen.first),
                        notices=None if news.notices is None else named[one],
                    )
    return None


def _that_name(hike: Hike, notices: Iterable[Notice]) -> tuple[Notice, ...]:
    return tuple(one for one in notices if any(word in one.title + one.text for word in hike.notices))
