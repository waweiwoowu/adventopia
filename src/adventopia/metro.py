"""The metro as a network: how far it is from the station that somebody chose to the others, and to the hikes."""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from heapq import heappop, heappush

from adventopia.hikes import Hike
from adventopia.places import LINES, Station, line_of

STOP, CHANGE, BUS = 2, 6, 15  # minutes, roughly: to the next stop, to change trains, and on the bus to a hike
# The numbers on a line count its stops, also those outside the two cities, such as A7 and A8. Only these branches have
# numbers of their own: the station that each leaves from, its own from there on, and whether its trains come from the
# line's first station or only go to and fro.
BRANCHES = (
    ("O12", ("O50", "O51", "O52", "O53", "O54"), True),
    ("V09", ("V28", "V27", "V26"), True),
    ("R22", ("R22A",), False),
    ("G03", ("G03A",), False),
)


@dataclass(frozen=True)
class Ride:
    stops: int
    changes: int

    @property
    def minutes(self) -> int:
        """Roughly, to compare it with others."""
        return self.stops * STOP + self.changes * CHANGE


@dataclass(frozen=True)
class Way:
    """From the station that somebody chose to where a hike or half a day begins."""

    station: Station
    ride: Ride


class Metro:
    def __init__(self, stations: Iterable[Station]) -> None:
        self._at = {code: station for station in stations for code in station.codes}
        lines = {line: sorted((c for c in self._at if line_of(c) == line), key=_number) for line in LINES}
        self.lines = {line: [self._at[code] for code in codes] for line, codes in lines.items()}

        branches = {code for _, codes, _ in BRANCHES for code in codes}
        self._trains = [[(_number(c)[0], c) for c in codes if c not in branches] for codes in lines.values()]
        for fork, codes, through in BRANCHES:
            at, line = _number(fork)[0], list(lines).index(line_of(fork))
            before = [stop for stop in self._trains[line] if stop[0] == at or (through and stop[0] < at)]
            self._trains.append(before + [(at + n, code) for n, code in enumerate(codes, 1) if code in self._at])
        self._stops: dict[str, list[tuple[int, int]]] = defaultdict(list)  # a station's: which train, and where on it
        for number, train in enumerate(self._trains):
            for place, (_, code) in enumerate(train):
                self._stops[self._at[code].key].append((number, place))

    def rides(self, start: Station) -> dict[str, Ride]:
        """The best one to each station, by key."""
        found: dict[str, Ride] = {}
        seen = set()
        queue = [(0, 0, 0, train, place) for train, place in self._stops[start.key]]
        while queue:
            minutes, stops, changes, train, place = heappop(queue)
            if (train, place) in seen:
                continue
            seen.add((train, place))
            number, code = self._trains[train][place]
            key = self._at[code].key
            found.setdefault(key, Ride(stops, changes))
            for beside in (place - 1, place + 1):
                if 0 <= beside < len(self._trains[train]):
                    more = abs(self._trains[train][beside][0] - number)
                    heappush(queue, (minutes + more * STOP, stops + more, changes, train, beside))
            for other, there in self._stops[key]:
                heappush(queue, (minutes + CHANGE, stops, changes + 1, other, there))
        return found

    def nearest(self, start: Station, stations: Iterable[Station]) -> list[tuple[Station, Way]]:
        """The nearest first, each with the way there."""
        rides = self.rides(start)
        near = sorted(stations, key=lambda station: rides[station.key].minutes)
        return [(station, Way(start, rides[station.key])) for station in near]

    def nearest_hikes(self, start: Station, hikes: Iterable[Hike]) -> list[tuple[Hike, Way]]:
        """The nearest first, each with the way to where it begins. Those that begin or end at the station itself come
        before all others."""
        rides = self.rides(start)

        def far(hike: Hike) -> tuple[bool, float]:
            here = start.key in (hike.start.key, hike.end.key)
            bus = BUS + hike.start.every / 2 if hike.start.lines else 0  # with the wait for it
            return not here, rides[hike.start.key].minutes + bus

        return [(hike, Way(start, rides[hike.start.key])) for hike in sorted(hikes, key=far)]


def _number(code: str) -> tuple[int, str]:
    """For the order on a line: R22A comes after R22."""
    letters = line_of(code)
    digits = re.sub(r"\D", "", code)
    return int(digits), code.removeprefix(letters + digits)
