"""What a chat has done so far, and the badges for it. Both are counted anew each time, from what 🏁 has kept: nothing
else is remembered, and whoever undoes a 🏁 gives its badge back."""

from collections.abc import Collection, Mapping
from typing import NamedTuple

from adventopia.hikes import Hike
from adventopia.places import Station, line_of

LEVELS = {  # none is "all of them", since a new hike in the data would take that badge back
    "hikes": (1, 5, 10, 20, 30),
    "climb": (508, 1120, 3952, 8849),  # metres, as high as Taipei 101, 七星山, 玉山 and Mount Everest
    "stations": (1, 5, 10, 25, 50, 100),
    "lines": (5, 10),
}

type Badge = tuple[str, int]  # of what, and which level


class Tally(NamedTuple):
    """Hikes and stations count once, however often the chat was there. Every walk and every climb counts."""

    hikes: int
    climb: int  # metres up
    stations: int
    lines: int  # with one of those stations
    metres: int  # on those hikes
    all_hikes: int  # that there are, with those that the data had once
    all_stations: int

    @property
    def badges(self) -> list[Badge]:
        return [(what, level) for what, levels in LEVELS.items() for level in levels if level <= self.so_far(what)]

    def next(self, what: str) -> int | None:
        """The level of the next badge. None if there is no more."""
        return next((level for level in LEVELS[what] if level > self.so_far(what)), None)

    def so_far(self, what: str) -> int:
        done: int = getattr(self, what)
        return done


def tally(ideas: Collection[str], hikes: Mapping[str, Hike], stations: Mapping[str, Station]) -> Tally:
    """Of ideas as a button carries them: plan.py says how. Half a day with a hike counts as the hike. Something that's
    no longer in the data still counts, but nobody knows how far it was."""
    walked = [idea.split(":")[1] for idea in ideas if idea[0] in "ij"]
    visited = {idea.split(":")[1] for idea in ideas if idea[0] in "os"}
    known = [hikes[id] for id in walked if id in hikes]
    codes = [code for key in visited for code in (stations[key].codes if key in stations else (key,))]
    return Tally(
        hikes=len(set(walked)),
        climb=sum(round(hike.up, -1) for hike in known),  # as the hike's own message says it
        stations=len(visited),
        lines=len({line_of(code) for code in codes}),
        metres=sum(hike.metres for hike in known),
        all_hikes=len(hikes.keys() | set(walked)),
        all_stations=len(stations.keys() | visited),
    )
