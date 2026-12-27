"""The hikes to draw from: hikes.json, which places/hikes.py writes, and a picture of each, by places/maps.py."""

import json
from dataclasses import dataclass
from datetime import date, time, timedelta
from importlib.resources import files
from typing import Any

type Point = tuple[float, float]  # latitude, longitude
TAIPEI_CITY, NEW_TAIPEI = "臺北市", "新北市"  # as the sources write them


@dataclass(frozen=True)
class End:
    """Where a hike begins or ends: a metro station, or a bus stop and the ride between it and a station."""

    name: str
    english: str
    at: Point
    station: str
    station_english: str
    codes: tuple[str, ...]
    lines: tuple[tuple[str, str], ...]  # the buses, in Chinese and English; none at a station
    every: int  # minutes between two of them, on the day with the fewest
    last: (
        time | None
    )  # when the last one home leaves its first stop, on the day when that's earliest; None at the start

    @property
    def key(self) -> str:
        """The metro station's, as in places.py."""
        return self.codes[0]


@dataclass(frozen=True)
class Stop:
    """A point on the way. One without a name only keeps the route on the trail."""

    name: str
    english: str
    at: Point


@dataclass(frozen=True)
class Hike:
    id: str
    name: str
    english: str
    why: str
    why_english: str
    trails: tuple[str, ...]  # their numbers, as places/hikes.csv has them
    districts: tuple[str, ...]  # whose forecasts count, each with its city; first the one where it starts
    start: End
    via: tuple[Stop, ...]
    end: End
    metres: int
    up: int
    down: int
    minutes: int  # from the start to the end, with rests
    closed: date | None  # the last day of a long closure
    note: str  # what to know beforehand: rock or ropes, which are slippery after rain
    note_english: str
    notices: tuple[str, ...]  # the words by which Taipei's notices would name it
    park: tuple[str, ...]  # the same for the national park's notices, if part of it is in there
    scenic: tuple[str, ...]  # and for those of the scenic area around 觀音山
    closures: tuple[str, ...]  # and for New Taipei's list of closed trails
    still_open: tuple[str, ...]  # the words by which a line there says that this way is open all the same

    @property
    def cities(self) -> tuple[str, ...]:
        """Whose warnings and notices count; first the one where it starts."""
        return tuple(dict.fromkeys(district[: len(TAIPEI_CITY)] for district in self.districts))

    @property
    def time(self) -> timedelta:
        return timedelta(minutes=self.minutes)

    @property
    def picture(self) -> bytes:
        """The way on a map, a JPEG."""
        return files(__package__).joinpath("maps", f"{self.id}.jpg").read_bytes()


@dataclass(frozen=True)
class Hikes:
    hikes: dict[str, Hike]  # by id
    sources: tuple[dict[str, str], ...]  # name, english, url, licence, date

    @property
    def stations(self) -> set[str]:
        """The keys of those where one begins or ends."""
        return {end.key for hike in self.hikes.values() for end in (hike.start, hike.end)}


def load(text: str | None = None) -> Hikes:
    data = json.loads(text or files(__package__).joinpath("hikes.json").read_text(encoding="utf-8"))

    def end(row: dict[str, Any]) -> End:
        lines = tuple((chinese, english) for chinese, english in row["lines"])
        last = time.fromisoformat(row["last"]) if row["last"] else None
        return End(**{**row, "at": tuple(row["at"]), "codes": tuple(row["codes"]), "lines": lines, "last": last})

    hikes = [
        Hike(
            **{
                **row,
                "trails": tuple(row["trails"]),
                "districts": tuple(row["districts"]),
                "start": end(row["start"]),
                "via": tuple(Stop(name, english, (lat, lon)) for name, english, lat, lon in row["via"]),
                "end": end(row["end"]),
                "closed": date.fromisoformat(row["closed"]) if row["closed"] else None,
                "notices": tuple(row["notices"]),
                "park": tuple(row["park"]),
                "scenic": tuple(row["scenic"]),
                "closures": tuple(row["closures"]),
                "still_open": tuple(row["still_open"]),
            }
        )
        for row in data["hikes"]
    ]
    return Hikes({hike.id: hike for hike in hikes}, tuple(data["sources"]))
