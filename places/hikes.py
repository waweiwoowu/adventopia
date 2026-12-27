"""Writes src/adventopia/hikes.json: hikes in Taipei and New Taipei, each from a metro station or bus stop to another.

    uv run --no-sync python -m places.hikes [--fresh] [--unattended]

Most of the cities' trails are too short to go out for. So each row of places/hikes.csv joins a few of them into a hike.
It says what only a person can say:
- why it's worth it, and in the note what to know beforehand;
- trails: the cities' numbers for them. Taipei's have up to three digits (data.gov.tw 145689). New Taipei's have six,
  the last ones of the trail's id in the tourism database (data.gov.tw 7777). Another office's trail has its whole id
  there. Of a trail without a number, only the map tells this script that it's closed;
- districts: those it goes through besides its trails' own;
- start and end: a metro station, or a ride such as "北投 > 小7 > 中正山登山口|Zhongzhengshan Trailhead", which at the
  end goes the other way. Lines that serve the same stop have a space between them;
- via: the points in between, "name|English latitude longitude", with semicolons. One without a name isn't shown: it
  only keeps the route on the trail;
- closed: the last day of a long closure, during which it isn't drawn;
- notices: the words by which Taipei's notices would name it;
- park: if it enters Yangmingshan National Park, the words by which the park's own notices would name it. They look
  through all of the park's text, where 竹子湖 is also a museum and an address, and 半嶺 a bus stop;
- scenic: the same for the North Coast and Guanyinshan National Scenic Area, if it's in there;
- closures: the words by which New Taipei's list of closed trails would name it, in the hike's districts;
- still_open: the words by which such a line says that the hike's own part is open all the same.

The rest is measured: the way and its length by OSRM, on the map of places/build.py; the climb on the Interior
Ministry's terrain model; the time by DIN 33466, from stop to stop with ten minutes' rest an hour; and how often the
buses come, and when the last one home sets off, by the two cities' timetables.

It writes nothing if a point is off the paths, if one of the lines doesn't make the ride every day or all of them stop
before 19:00, if the tourism database marks a trail as closed, or if the map calls a part of the way closed or hard to
find. The same goes for a rope or a climb on a hike without a note. With --unattended, as .github/workflows/data.yml
runs it every month, it leaves that hike out instead, and says why in hikes.json. The hike comes back by itself once
nothing is wrong with it.

places/maps.py then draws a picture of each hike that changed.

It needs Docker. What it downloads stays in .cache; --fresh gets it all again. The terrain model is in the repo, since
its site refuses GitHub's computers: all of Taipei's, and New Taipei's sheets around the hikes. A new hike outside them
needs more."""

import csv
import gzip
import io
import json
import math
import re
import sys
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path
from typing import Any

import osmium
from osmium.filter import KeyFilter

from places import maps
from places.build import (
    CACHE,
    MAP,
    ROOT,
    TOURISM,
    Point,
    Sight,
    Station,
    ask,
    download,
    mapped,
    metres,
    official,
    planner,
    write,
)

TABLE = ROOT / "places" / "hikes.csv"
OUTPUT = ROOT / "src" / "adventopia" / "hikes.json"

TRAILS = (
    "https://data.taipei/api/dataset/b5726297-d172-4ba7-b5c4-31de38e184e1/resource/"
    "0d1d7db3-efc1-40d1-ad24-5a1a1f88e06b/download"
)
NEW_TAIPEI = "382000000A_"  # how the city's own entries in the tourism database begin
# The edition of 2026 at data.gov.tw/dataset/178729, as it was on this day: "分幅_臺北市20MDEM(2026).zip" as it came,
# and some of the sheets in "分幅_新北市20MDEM(2026).zip".
TERRAIN = (ROOT / "places" / "terrain.zip", ROOT / "places" / "terrain-newtaipei.zip")
TERRAIN_FROM = "2026-12-27"
BUSES = "https://tcgbusfs.blob.core.windows.net/{}/{}.gz"
CITIES = ("blobbus", "ntpcbus")  # the folders there: Taipei's lines, and New Taipei's

OFF = 40  # metres a point may be from the nearest path
NEAR = 300  # metres from a metro station to a bus stop that counts as its own
DAY = ("0700", "1900")  # when the buses are counted, and until when there must be one home


@dataclass
class Trail:
    district: str  # with its city: 臺北市北投區
    closed: bool = False  # says the tourism database. Taipei's own list doesn't say


@dataclass
class End:
    """Where a hike begins or ends: a metro station, or a bus stop and the ride between it and a station."""

    name: str
    english: str
    at: Point
    station: str
    station_english: str
    codes: list[str]
    lines: list[tuple[str, str]]  # the buses, in Chinese and English
    every: int  # minutes between two of them, on the day with the fewest
    last: str  # when the last one home leaves its first stop, as places.hikes has it; empty at the start


# ---- The trails ----


def trails(taipei: str, sights: Iterable[Sight]) -> dict[str, Trail]:
    """By the numbers that the table has: Taipei's from its own list, all others from the tourism database's sights."""
    found = {row["序號"]: Trail("臺北市" + row["行政區"]) for row in csv.DictReader(io.StringIO(taipei))}
    return found | {sight.id.removeprefix(NEW_TAIPEI): Trail(sight.town, sight.closed) for sight in sights}


# ---- The buses ----


type Variant = tuple[str, int]  # the city whose line it is, by its folder, and the number there


class Buses:
    """Both cities' lines. Most have variants, each with its own timetable, and some of those leave out a stop."""

    def __init__(self, fresh: bool) -> None:
        self._variants: dict[str, dict[Variant, str]] = defaultdict(dict)  # a line's, with its English name
        self._stops: dict[Variant, list[tuple[str, Point]]] = {}  # in order, out and back
        # From, to, and the minutes between two of them, by the day of the week.
        self._times: dict[tuple[Variant, str], list[tuple[str, str, float]]] = defaultdict(list)
        for city in CITIES:
            self._read(city, fresh)

    def _read(self, city: str, fresh: bool) -> None:
        def rows(name: str) -> list[dict[str, Any]]:
            path = download(BUSES.format(city, name), f"{city}-{name}.gz", fresh)
            found: list[dict[str, Any]] = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8-sig"))["BusInfo"]
            return found

        for route in rows("GetRoute"):
            self._variants[route["nameZh"]][city, route["pathAttributeId"]] = route["nameEn"]
        stops = {stop["Id"]: stop for stop in rows("GetStop")}
        paths: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for step in rows("GetPathDetail"):
            if step["stopId"] in stops:
                paths[step["pathAttributeId"]].append((step["sequenceNo"], step["stopId"]))
        for variant, path in paths.items():
            self._stops[city, variant] = [
                (stops[id]["nameZh"], (float(stops[id]["latitude"]), float(stops[id]["longitude"])))
                for _, id in sorted(path)
            ]
        for row in rows("GetTimeTable"):
            if row["DateType"] == "0":
                time = row["DepartureTime"]
                self._times[(city, row["PathAttributeId"]), row["DateValue"]].append((time, time, 0))
        for row in rows("GetSemiTimeTable"):
            if row["DateType"] == "0":
                apart = (int(row["LowHeadway"]) + int(row["LongHeadway"])) / 2
                times = (row["StartTime"], row["EndTime"], apart)
                self._times[(city, row["PathAttributeId"]), row["DateValue"]].append(times)

    def ride(
        self, lines: list[str], stop: str, station: Station, up: bool
    ) -> tuple[Point, list[tuple[str, str]], int, str]:
        """Where the stop is, the lines' names, and the minutes between two buses, all lines together, on the day of
        the week with the fewest. Then when the last of them leaves its first stop, on the day when that's earliest: the
        timetable doesn't say when it gets to this one, which is later. `up` is from the station to the stop."""
        places: list[Point] = []
        names = []
        a_day, lasts = [0.0] * 7, [""] * 7
        for line in lines:
            serves = [variant for variant in self._variants[line] if self._goes(variant, stop, station, up, places)]
            counts = [sum(self._departures(variant, str(day)) for variant in serves) for day in range(1, 8)]
            last = [max((self._last(variant, str(day)) for variant in serves), default="") for day in range(1, 8)]
            if min(counts) < 1:
                raise SystemExit(f"{line} doesn't run between {station.name} and {stop} every day")
            a_day = [total + count for total, count in zip(a_day, counts, strict=True)]
            lasts = [max(both) for both in zip(lasts, last, strict=True)]
            english = self._variants[line][serves[0]]
            names.append((line, re.sub(r"(?<=\d)(?=[A-Z][a-z])", " ", english)))
        home = f"{min(lasts)[:2]}:{min(lasts)[2:]}"
        if min(lasts) < DAY[1] and not up:
            raise SystemExit(f"the last of {', '.join(lines)} home from {stop} is at {home} on some days")
        return places[0], names, max(5, 5 * round(720 / min(a_day) / 5)), home

    def _goes(self, variant: Variant, stop: str, station: Station, up: bool, places: list[Point]) -> bool:
        """Whether it calls at the two in that order. Adds the stop's place."""
        order = self._stops.get(variant, [])
        if not up:
            order = order[::-1]
        near = [i for i, (_, at) in enumerate(order) if min(metres(at, part) for part in station.points) <= NEAR]
        there = [i for i, (name, _) in enumerate(order) if name == stop and near and i > near[0]]
        if there:
            places.append(order[there[0]][1])
        return bool(there)

    def _departures(self, variant: Variant, day: str) -> float:
        count = 0.0
        for start, end, apart in self._times[variant, day]:
            if apart:
                start, end = max(start, DAY[0]), min(end, DAY[1])
                count += max(0, _minutes(end) - _minutes(start)) / apart
            else:
                count += DAY[0] <= start < DAY[1]
        return count

    def _last(self, variant: Variant, day: str) -> str:
        return max((end for _, end, _ in self._times[variant, day]), default="")


def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[2:])


# ---- The climb and the time ----


class Terrain:
    """Heights above the sea: the model has one for every 20 metres."""

    def __init__(self, paths: Iterable[Path]) -> None:
        self._heights: dict[tuple[int, int], float] = {}
        for path in paths:
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if name.endswith(".grd"):
                        for line in archive.read(name).splitlines():
                            if len(numbers := line.split()) == 3:
                                east, north, height = map(float, numbers)
                                if height > -100:  # less is the sea, or beyond the city's border
                                    self._heights.setdefault((int(east), int(north)), height)

    def height(self, at: Point) -> float:
        """Between the four around it."""
        east, north = (axis / 20 for axis in _grid(at))
        x, y = math.floor(east), math.floor(north)
        a, b, c, d = (self._heights[(x + i) * 20, (y + j) * 20] for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)))
        x_part, y_part = east - x, north - y
        return (a * (1 - x_part) + b * x_part) * (1 - y_part) + (c * (1 - x_part) + d * x_part) * y_part

    def climb(self, line: list[Point]) -> tuple[float, float]:
        """Metres up and down along it. It looks every 20 metres, and counts what adds up to 5: less is mostly noise."""
        up = down = 0.0
        before = self.height(line[0])
        for at in [*_every(20, line), line[-1]]:
            height = self.height(at)
            if abs(height - before) >= 5:
                up, down = up + max(0, height - before), down + max(0, before - height)
                before = height
        return up, down


def _every(step: float, line: list[Point]) -> Iterable[Point]:
    left = step
    for a, b in pairwise(line):
        length = metres(a, b)
        at = left
        while at <= length:
            yield a[0] + (b[0] - a[0]) * at / length, a[1] + (b[1] - a[1]) * at / length
            at += step
        left = at - length


def _grid(at: Point) -> tuple[float, float]:
    """Metres east and north in TWD97 / TM2 zone 121 (EPSG:3826), which the terrain model uses."""
    radius, flat, scale = 6378137.0, 1 / 298.257222101, 0.9999
    e2 = flat * (2 - flat)
    ep2 = e2 / (1 - e2)
    phi, away = math.radians(at[0]), math.radians(at[1] - 121)
    n = radius / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t, c, a = math.tan(phi) ** 2, ep2 * math.cos(phi) ** 2, away * math.cos(phi)
    m = radius * (
        (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * phi
        - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * phi)
        + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * phi)
        - (35 * e2**3 / 3072) * math.sin(6 * phi)
    )
    east = a + (1 - t + c) * a**3 / 6 + (5 - 18 * t + t**2 + 72 * c - 58 * ep2) * a**5 / 120
    north = a**2 / 2 + (5 - t + 9 * c + 4 * c**2) * a**4 / 24
    north += (61 - 58 * t + t**2 + 600 * c - 330 * ep2) * a**6 / 720
    return 250_000 + scale * n * east, scale * (m + n * math.tan(phi) * north)


def time(length: float, up: float, down: float) -> int:
    """Minutes, by DIN 33466: 4 km an hour along, 300 m up, 500 m down; of the two times the longer counts in full, and
    the shorter by half. With ten minutes' rest after each hour, and rounded up to ten."""
    along, steep = length / 4000 * 60, (up / 300 + down / 500) * 60
    walk = max(along, steep) + min(along, steep) / 2
    return 10 * math.ceil((walk + 10 * (walk // 60)) / 10)


# ---- The way ----


@dataclass
class Way:
    length: float
    line: list[Point]
    steps: set[frozenset[int]]  # the map's points on it, in pairs


def way(url: str, points: list[Point]) -> Way:
    """The planner's way through all the points."""
    where = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    options = "overview=full&geometries=geojson&annotations=nodes&continue_straight=false"
    found = ask(f"{url}/route/v1/foot/{where}?{options}")
    if off := [points[i] for i, at in enumerate(found["waypoints"]) if at["distance"] > OFF]:
        raise SystemExit(f"more than {OFF} m from any path: {off}")
    route = found["routes"][0]
    steps = {frozenset(pair) for leg in route["legs"] for pair in pairwise(leg["annotation"]["nodes"])}
    return Way(route["distance"], [(lat, lon) for lon, lat in route["geometry"]["coordinates"]], steps)


ROPE, SHUT, FAINT = "a ladder, a rope or a climb", "closed", "hard to find"


def dangers(path: Path) -> dict[frozenset[int], str]:
    """What the map says against each step of a path."""

    def says(tags: dict[str, str]) -> str:
        if tags.get("foot", tags.get("access")) in ("no", "private"):
            return SHUT
        if tags.get("trail_visibility") in ("intermediate", "bad", "horrible", "no"):
            return FAINT
        aids = any(tags.get(key, "no") != "no" for key in ("ladder", "safety_rope", "assisted_trail", "rungs"))
        climb = tags.get("sac_scale", "hiking") not in ("strolling", "hiking")
        return ROPE if aids or climb or tags["highway"] == "ladder" else ""

    found = {}
    ways: Any = osmium.FileProcessor(str(path), osmium.osm.WAY).with_filter(KeyFilter("highway"))
    for one in ways:
        if danger := says(dict(one.tags)):
            found.update({frozenset(pair): danger for pair in pairwise(node.ref for node in one.nodes)})
    return found


# ---- Together ----


def named(text: str) -> tuple[str, str]:
    """The two names in "軍艦岩|Battleship Rock"."""
    chinese, _, english = text.strip().partition("|")
    if chinese and not english:
        raise SystemExit(f"{chinese} has no English name")
    return chinese, english


def points(text: str) -> list[tuple[str, str, float, float]]:
    found = []
    for part in text.split(";"):
        names, latitude, longitude = f" {part.strip()}".rsplit(" ", 2)
        found.append((*named(names), float(latitude), float(longitude)))
    return found


def end(text: str, start: bool, near: Point, stations: dict[str, Station], buses: Buses) -> End:
    """A station, or a ride: from the station to the stop at the start, and the other way round at the end."""
    parts = [part.strip() for part in text.split(">")]
    station = stations.get(parts[0 if start else -1])
    if station is None or len(parts) not in (1, 3):
        raise SystemExit(f"Neither a metro station nor a ride: {text}")
    name, english = station.name, station.english
    lines: list[tuple[str, str]] = []
    every, last = 0, ""
    if len(parts) == 1:
        at = min(station.points, key=lambda part: metres(part, near))
    else:
        name, english = named(parts[-1 if start else 0])
        at, lines, every, last = buses.ride(parts[1].split(), name, station, start)
    at = (round(at[0], 5), round(at[1], 5))  # to the metre
    home = "" if start else last
    return End(name, english, at, station.name, station.english, sorted(station.codes), lines, every, home)


@dataclass
class Sources:
    """Everything that a hike is measured with."""

    trails: dict[str, Trail]  # by number
    stations: dict[str, Station]
    buses: Buses
    terrain: Terrain
    dangers: dict[frozenset[int], str]
    planner: str  # its address


def measure(row: dict[str, str], of: Sources) -> tuple[dict[str, Any], list[Point]]:
    """The hike in a row of the table, and its line on the map. Stops with what is wrong with it, if anything is."""
    numbers = row["trails"].split()
    if missing := set(numbers) - of.trails.keys():
        raise SystemExit(f"there is no trail {', '.join(sorted(missing))}")
    if closed := [number for number in numbers if of.trails[number].closed]:
        raise SystemExit(f"the tourism database marks {', '.join(closed)} as closed")
    via = points(row["via"])
    start = end(row["start"], True, via[0][2:], of.stations, of.buses)
    finish = end(row["end"], False, via[-1][2:], of.stations, of.buses)
    route = way(of.planner, [start.at, *(at[2:] for at in via), finish.at])
    against = {of.dangers[step] for step in route.steps if step in of.dangers}
    if against - {ROPE} or (against and not row["note"]):
        raise SystemExit(f"the map calls a part of it {', '.join(sorted(against))}")
    try:
        up, down = of.terrain.climb(route.line)
    except KeyError:
        raise SystemExit("a part of it is outside the terrain model") from None
    minutes = time(route.length, up, down)
    rides = [f"{'/'.join(zh for zh, _ in e.lines)} every {e.every} min" for e in (start, finish) if e.lines]
    print(
        f"{row['name']}: {route.length / 1000:.1f} km, up {up:.0f} m, down {down:.0f} m, {minutes} min"
        f"{'; ' if rides else ''}{', '.join(rides)}{'; it has ' + ROPE if against else ''}"
    )
    districts = [*(of.trails[number].district for number in numbers), *row["districts"].split()]
    hike = {
        **{key: row[key] for key in ("id", "name", "english", "why", "why_english")},
        "trails": numbers,
        "districts": list(dict.fromkeys(districts)),
        "start": asdict(start),
        "via": via,
        "end": asdict(finish),
        "metres": round(route.length),
        "up": round(up),
        "down": round(down),
        "minutes": minutes,
        **{key: row[key] for key in ("closed", "note", "note_english")},
        "notices": row["notices"].split(),
        "park": row["park"].split(),
        "scenic": row["scenic"].split(),
        "closures": row["closures"].split(),
        "still_open": row["still_open"].split(),
    }
    return hike, route.line


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    fresh, unattended = "--fresh" in sys.argv[1:], "--unattended" in sys.argv[1:]
    with TABLE.open(encoding="utf-8-sig", newline="") as file:  # -sig: Excel opens it as it should
        rows = list(csv.DictReader(file))
    listed = download(TRAILS, "trails.csv", fresh).read_text(encoding="cp950")
    tourism_made, sights = official(download(TOURISM, "tourism.zip", fresh))
    buses = Buses(fresh)
    map_path = download(MAP, "taiwan.osm.pbf", fresh)
    map_made, metro, _ = mapped(map_path, ())
    stations = {station.name: station for station in metro}

    found: list[tuple[dict[str, Any], list[Point]]] = []
    left_out: list[tuple[str, str]] = []  # the hike's id, and why
    with planner(fresh) as url:
        of = Sources(trails(listed, sights), stations, buses, Terrain(TERRAIN), dangers(map_path), url)
        for row in rows:
            try:
                found.append(measure(row, of))
            except SystemExit as wrong:
                print(f"{row['name']}: {wrong}")
                if not unattended:
                    raise SystemExit(1) from None
                left_out.append((row["id"], f"{wrong}"))
    maps.renew(found, {row["id"] for row in rows}, map_path, of.terrain)
    hikes = [hike for hike, _ in found]

    write(
        OUTPUT,
        {
            "made": f"{date.today()}",
            "licence": "ODbL-1.0",
            "sources": sources(map_made[:10], tourism_made[:10]),
            "hikes": hikes,
            "left_out": left_out,
        },
    )
    print(f"{OUTPUT.relative_to(ROOT)}: {len(hikes)} hikes")


def sources(map_made: str, tourism_made: str) -> list[dict[str, str]]:
    licence = "政府資料開放授權條款-第1版"

    def downloaded(name: str) -> str:
        return f"{date.fromtimestamp((CACHE / name).stat().st_mtime)}"

    return [
        {
            "name": "臺北市政府工務局大地工程處",
            "english": "Taipei's Geotechnical Engineering Office",
            "url": "https://data.gov.tw/dataset/145689",
            "licence": licence,
            "date": downloaded("trails.csv"),
        },
        {
            "name": "交通部觀光署 觀光資訊資料庫",
            "english": "Tourism Administration, Taiwan",
            "url": "https://data.gov.tw/dataset/7777",
            "licence": licence,
            "date": tourism_made,
        },
        {
            "name": "臺北市公共運輸處",
            "english": "Taipei's Public Transportation Office",
            "url": "https://data.gov.tw/dataset/129028",
            "licence": licence,
            "date": downloaded("blobbus-GetTimeTable.gz"),
        },
        {
            "name": "臺北市公共運輸處 新北市預定班表",
            "english": "Taipei's Public Transportation Office, New Taipei's timetables",
            "url": "https://data.gov.tw/dataset/129020",
            "licence": licence,
            "date": downloaded("ntpcbus-GetTimeTable.gz"),
        },
        {
            "name": "內政部地政司",
            "english": "Ministry of the Interior",
            "url": "https://data.gov.tw/dataset/178729",
            "licence": licence,
            "date": TERRAIN_FROM,
        },
        {
            "name": "© OpenStreetMap contributors",
            "english": "© OpenStreetMap contributors",
            "url": "https://www.openstreetmap.org/copyright",
            "licence": "ODbL-1.0",
            "date": map_made,
        },
    ]


if __name__ == "__main__":
    main()
