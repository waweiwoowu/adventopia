"""The stations and places to draw from: places.json, which places/build.py writes."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.resources import files

from adventopia.hikes import Point

# A line's letters in its stations' codes, and its sign and names. In the order the stations are listed.
LINES = {
    "BR": ("🟤", "文湖線", "Wenhu Line"),
    "R": ("🔴", "淡水信義線", "Tamsui-Xinyi Line"),
    "G": ("🟢", "松山新店線", "Songshan-Xindian Line"),
    "O": ("🟠", "中和新蘆線", "Zhonghe-Xinlu Line"),
    "BL": ("🔵", "板南線", "Bannan Line"),
    "Y": ("🟡", "環狀線", "Circular Line"),
    "A": ("🟣", "機場捷運", "Airport MRT"),
    "LB": ("🔷", "三鶯線", "Sanying Line"),
    "V": ("🚈", "淡海輕軌", "Danhai Light Rail"),
    "K": ("🚈", "安坑輕軌", "Ankeng Light Rail"),
}
NIGHT_MARKET = "night market"
KINDS = {NIGHT_MARKET, "market", "shops", "street", "temple", "museum", "stage", "house", "park", "water", "campus"}
KINDS |= {"hot spring", "sight"}


def line_of(code: str) -> str:
    """The letters of a station's code: R22A is on R."""
    return re.sub(r"\d.*", "", code)


def worth_a_trip(stars: Iterable[int]) -> bool:
    """Whether places with these stars are enough to go to a station for: one with 3, or two with 2."""
    return sum(each - 1 for each in stars) >= 2


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    english: str
    kind: str
    stars: int  # 3 is worth the trip by itself, 2 is good to see when you're there
    town: str
    at: Point


@dataclass(frozen=True)
class Station:
    name: str
    english: str
    codes: tuple[str, ...]
    walks: tuple[tuple[Place, int], ...]  # the places and the minutes on foot, nearest first

    @property
    def key(self) -> str:
        """What the bot remembers it by, and what its buttons carry."""
        return self.codes[0]

    @property
    def worth(self) -> bool:
        return worth_a_trip(place.stars for place, _ in self.walks)


@dataclass(frozen=True)
class Places:
    stations: dict[str, Station]  # by key: all there are
    closed: dict[str, str]  # what the sources mark as closed, by id: left out
    sources: tuple[dict[str, str], ...]  # name, english, url, licence, date

    @property
    def worth(self) -> list[Station]:
        """The stations worth a trip, which chance draws from."""
        return [station for station in self.stations.values() if station.worth]


def load(text: str | None = None) -> Places:
    data = json.loads(text or files(__package__).joinpath("places.json").read_text(encoding="utf-8"))
    places = {place["id"]: Place(**{**place, "at": tuple(place["at"])}) for place in data["places"]}
    stations = [
        Station(
            station["name"],
            station["english"],
            tuple(station["codes"]),
            tuple((places[id], minutes) for id, minutes in station["walks"]),
        )
        for station in data["stations"]
    ]
    return Places({s.key: s for s in stations}, dict(data["closed"]), tuple(data["sources"]))
