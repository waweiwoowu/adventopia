"""The draw: which station, and which of its places to show first."""

import math
import random
from collections.abc import Iterable, Sequence

from random_taiwalk.places import Place, Station

REMEMBERED = 20  # a chat's last stations, which it doesn't get again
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
