"""Writes src/adventopia/places.json: the stations, and the places within 15 minutes on foot.

    uv run --no-sync python places/build.py [--fresh] [--unattended]

It takes
- the official sights from the Tourism Administration's database (data.gov.tw 7777);
- the stations, and sights with a Wikidata entry, from OpenStreetMap (Geofabrik's map of Taiwan);
- the walks from OSRM, a route planner, which it runs in Docker on that same map;
- what only a person can say from places/review.csv: which sights are worth it, what they are called, the doubles.

In review.csv, stars are 3 for a place that is worth the trip by itself, 2 for one that is good to see when you're
there, and 0 for one that is left out; the note says why. A station is worth a trip with one 3, or two 2s. Chance draws
only those, but all are in places.json, since people can also choose one. A sight that isn't in the file yet is listed
and left out. So is one that its source marks as closed, for as long as the source says so: rate it as if it were open.
Fill in point ("latitude longitude") only where the source's own is wrong.

It needs Docker. What it downloads and makes stays in .cache (1.7 GB); --fresh gets it all again, which takes two or
three minutes. If a step fails, places.json stays as it was. places/hikes.py makes the hikes, on the same map.

With --unattended, as .github/workflows/data.yml runs it every month, it also adds a sight that isn't in review.csv yet
to it, with 0 stars. So a person can rate it there, and the next run doesn't take it for new."""

import csv
import json
import math
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from http.client import HTTPException
from pathlib import Path
from typing import Any

import osmium
from osmium.filter import IdFilter, KeyFilter

from adventopia.places import KINDS, LINES, line_of, worth_a_trip

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
REVIEW = ROOT / "places" / "review.csv"
OUTPUT = ROOT / "src" / "adventopia" / "places.json"

TOURISM = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Attraction-json.zip"
WAITS = (10, 60, 180)  # seconds before each new try, if a download fails
MAP = "https://download.geofabrik.de/asia/taiwan-latest.osm.pbf"
OSRM = "ghcr.io/project-osrm/osrm-backend:v26.11.0-debian"
# Whatever else runs on this PC goes first. GitHub's has fewer processors, and Docker refuses more than there are.
LIMITS = ["--cpus", f"{min(8, os.cpu_count() or 1)}", "--cpu-shares", "256", "--memory", "8g"]

CITIES = ("臺北市", "新北市")
SOUTH, WEST, NORTH, EAST = 24.90, 121.30, 25.25, 121.70  # all their stations, and none of another city's metro but
TAOYUAN = {"A7", "A8"}  # these two of the Airport MRT
SIGHTS = {"attraction", "gallery", "museum", "theme_park", "viewpoint", "zoo"}  # OpenStreetMap's tourism=…

FARTHEST = 15  # minutes on foot
REACH = FARTHEST / 60 * 5000  # metres: OSRM walks 5 km/h, so nothing farther than this in a straight line is in time

# How a source says that a place is closed for now: in its name, in its hours, or first thing in its text.
CLOSED = re.compile(
    "暫不開放|暫停開放|暫時關閉|暫時封閉|暫停營業|停止開放|停止營[業運]|整修中|修繕中|閉館進行|歇業|已關閉"
)
CLOSED_STATUS = {0, 3}  # for good, and for now (觀光資料標準 V2.1, ServiceStatusEnum)

type Point = tuple[float, float]  # latitude, longitude


@dataclass
class Sight:
    id: str  # the tourism database's, or Wikidata's
    name: str
    at: Point
    town: str = ""
    closed: bool = False


@dataclass
class Station:
    name: str
    english: str
    codes: set[str] = field(default_factory=set)
    points: list[Point] = field(default_factory=list)  # one for each line's part of the station
    walks: dict[str, int] = field(default_factory=dict)  # a sight's id: minutes on foot

    def nearest_first(self) -> list[tuple[str, int]]:
        return sorted(self.walks.items(), key=lambda walk: (walk[1], walk[0]))


@dataclass
class Review:
    stars: int
    kind: str
    name: str
    english: str
    point: Point | None


def metres(a: Point, b: Point) -> float:
    """In a straight line."""
    east = (b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2)) * 111_320
    return math.hypot(east, (b[0] - a[0]) * 110_540)


# ---- What it downloads ----


def download(url: str, name: str, fresh: bool) -> Path:
    path = CACHE / name
    if fresh or not path.exists():
        print(f"Downloading {url}")
        CACHE.mkdir(exist_ok=True)
        part = path.with_suffix(".part")
        request = urllib.request.Request(url, headers={"User-Agent": "places-script/1.0"})
        # The certificate is checked, but not for the key identifier that the tourism database's lacks: since 3.13
        # Python refuses it for that, unlike browsers.
        checks = ssl.create_default_context()
        checks.verify_flags &= ~ssl.VERIFY_X509_STRICT
        for wait in (*WAITS, None):
            try:
                with urllib.request.urlopen(request, timeout=60, context=checks) as answer, part.open("wb") as file:
                    while chunk := answer.read(1 << 20):
                        file.write(chunk)
                break
            except (OSError, HTTPException) as problem:
                refused = isinstance(problem, urllib.error.HTTPError) and problem.code < 500
                if wait is None or refused:
                    raise
                print(f"  {problem}: once more in {wait} seconds")
                time.sleep(wait)
        part.replace(path)
    return path


# ---- The tourism database ----


def official(path: Path) -> tuple[str, list[Sight]]:
    """When the database was made, and its sights in the two cities."""
    with zipfile.ZipFile(path) as archive:
        data = json.loads(archive.read("AttractionList.json").decode("utf-8-sig"))
    sights = []
    for record in data["Attractions"]:
        address = record["PostalAddress"] or {}
        if address.get("City") in CITIES:
            name = record["AttractionName"].strip()
            says = f"{name} {(record['Description'] or '')[:100]} {record['ServiceTimeInfo'] or ''}"
            sights.append(
                Sight(
                    record["AttractionID"].removeprefix("Attraction_"),
                    name,
                    (record["PositionLat"], record["PositionLon"]),
                    address["City"] + (address.get("Town") or ""),
                    record["ServiceStatus"] in CLOSED_STATUS or bool(CLOSED.search(says)),
                )
            )
    return data["UpdateTime"], sights


# ---- OpenStreetMap ----


def mapped(path: Path, reviewed: Iterable[str]) -> tuple[str, list[Station], list[Sight]]:
    """When the map was made, the stations, and the sights with a Wikidata entry: those it calls a sight, and those
    that are in the review, whatever it calls them."""
    reader = osmium.io.Reader(str(path))
    made = reader.header().get("osmosis_replication_timestamp")
    reader.close()

    wanted = set(reviewed)
    stations: dict[str, Station] = {}
    sights: dict[str, Sight] = {}
    for tags, at in _objects(path, lambda tags: _is_station(tags) or _is_sight(tags, wanted)):
        if _is_station(tags):
            if not (SOUTH < at[0] < NORTH and WEST < at[1] < EAST) or tags["ref"] in TAOYUAN:
                continue
            name = tags["name"].replace("臺", "台")
            english = tags["name:en"].removesuffix(" Station").replace("main station", "Main Station")
            station = stations.setdefault(name, Station(name, english))
            station.codes.update(tags["ref"].split(";"))
            station.points.append(at)
        else:
            says = " ".join(tags.get(key, "") for key in ("name", "description", "note", "opening_hours"))
            closed = bool(CLOSED.search(says)) or tags.get("opening_hours") in ("closed", "off")
            sights.setdefault(tags["wikidata"], Sight(tags["wikidata"], tags["name"], at, closed=closed))
    return made, list(stations.values()), list(sights.values())


def _is_station(tags: dict[str, str]) -> bool:
    metro = tags.get("station") in ("subway", "light_rail") or "捷運" in tags.get("network", "")
    return tags.get("railway") == "station" and metro and "name" in tags and "ref" in tags


def _is_sight(tags: dict[str, str], reviewed: set[str]) -> bool:
    if "wikidata" not in tags or "name" not in tags or "railway" in tags or tags.get("type") == "public_transport":
        return False  # a station and its stops can have the entry of the sight they're named after
    return tags.get("tourism") in SIGHTS or tags["wikidata"] in reviewed


def _objects(path: Path, wanted: Any) -> Iterator[tuple[dict[str, str], Point]]:
    """The tags and the middle of every node, way and relation that is wanted. One pass for each type, since the file
    has the points of a line before the line, and a line before the area it's part of."""

    def read(kind: Any, only: Any) -> Any:
        return osmium.FileProcessor(str(path), kind).with_filter(only)

    keys = KeyFilter("wikidata", "railway")
    found: list[tuple[dict[str, str], set[int], set[int]]] = []  # its tags, the ways it's made of, their nodes
    for relation in read(osmium.osm.RELATION, keys):
        if wanted(tags := dict(relation.tags)):
            found.append((tags, {member.ref for member in relation.members if member.type == "w"}, set()))
    parts = {way: nodes for _, ways, nodes in found for way in ways}
    for way in read(osmium.osm.WAY, keys):
        if wanted(tags := dict(way.tags)):
            found.append((tags, set(), {node.ref for node in way.nodes}))
    if parts:
        for way in read(osmium.osm.WAY, IdFilter(parts)):
            parts[way.id].update(node.ref for node in way.nodes)
    ids = {node for _, _, nodes in found for node in nodes}
    where = {
        node.id: (node.location.lat, node.location.lon) for node in read(osmium.osm.NODE, IdFilter(ids)) if node.id
    }
    for tags, _, nodes in found:
        if points := [where[node] for node in nodes if node in where]:
            yield tags, tuple((min(axis) + max(axis)) / 2 for axis in zip(*points, strict=True))
    for node in read(osmium.osm.NODE, keys):
        if wanted(tags := dict(node.tags)):
            yield tags, (node.location.lat, node.location.lon)


# ---- The walks ----


@contextmanager
def planner(fresh: bool) -> Iterator[str]:
    """OSRM on this map: its address, for as long as it's needed."""

    def docker(*arguments: str) -> str:
        done = subprocess.run(["docker", *arguments], capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            raise SystemExit(f"docker {' '.join(arguments[:2])} failed:\n{(done.stderr or done.stdout)[-2000:]}")
        return done.stdout.strip()

    here = ["-v", f"{CACHE}:/data", *LIMITS]
    if fresh or not (CACHE / "taiwan.osrm.cell_metrics").exists():
        print("Making the walking network, about 90 seconds")
        docker("run", "--rm", *here, OSRM, "osrm-extract", "-p", "/opt/foot.lua", "/data/taiwan.osm.pbf")
        docker("run", "--rm", *here, OSRM, "osrm-partition", "/data/taiwan.osrm")
        docker("run", "--rm", *here, OSRM, "osrm-customize", "/data/taiwan.osrm")
    serve = ["osrm-routed", "--algorithm", "mld", "/data/taiwan.osrm"]
    container = docker("run", "-d", "--rm", "-p", "127.0.0.1::5000", *here, OSRM, *serve)
    try:
        yield "http://" + docker("port", container, "5000").splitlines()[0]
    finally:
        docker("rm", "-f", container)


def ask(question: str) -> Any:
    """The planner's answer. It reads its files first, so the first question can take a while."""
    for attempt in range(60):
        try:
            with urllib.request.urlopen(question, timeout=30) as answer:
                return json.load(answer)
        except urllib.error.HTTPError:
            raise  # it is there, and refuses the question
        except ConnectionError, urllib.error.URLError:
            if attempt == 59:
                raise
            time.sleep(1)


def walk(url: str, station: Station, sights: list[Sight]) -> None:
    """Fills in the station's walks: the minutes to each sight in time, from the nearest of its lines' parts."""
    near = [sight for sight in sights if min(metres(point, sight.at) for point in station.points) <= REACH]
    if not near:
        return
    points = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in [*station.points, *(sight.at for sight in near)])
    sources = ";".join(str(i) for i in range(len(station.points)))
    rows = ask(f"{url}/table/v1/foot/{points}?sources={sources}")["durations"]
    for i, sight in enumerate(near, len(station.points)):
        times = [row[i] for row in rows if row[i] is not None]
        if times and min(times) <= FARTHEST * 60:
            station.walks[sight.id] = max(1, round(min(times) / 60))


# ---- Together ----


def read_review() -> dict[str, Review]:
    with REVIEW.open(encoding="utf-8-sig", newline="") as file:  # -sig: Excel opens it as it should
        rows = list(csv.DictReader(file))
    review = {}
    for row in rows:
        stars, kind = int(row["stars"]), row["kind"]
        if row["id"] in review or stars not in (0, 2, 3) or (stars and not (kind in KINDS and row["english"])):
            raise SystemExit(
                f"review.csv: look at {row['id']} {row['name']}: twice, or its stars, kind or English name"
            )
        latitude, _, longitude = (row["point"] or "").partition(" ")
        point = (float(latitude), float(longitude)) if longitude else None
        review[row["id"]] = Review(stars, kind, row["name"], row["english"], point)
    return review


def add_to_review(new: list[tuple[str, str, str]]) -> None:
    """Sights that nobody has rated: the id, the name and a note of each."""
    with REVIEW.open("a", encoding="utf-8", newline="") as file:
        rows = csv.writer(file, lineterminator="\n")
        rows.writerows([id, 0, "", name, "", "", note] for id, name, note in new)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    fresh = "--fresh" in sys.argv[1:]
    review = read_review()
    tourism_made, sights = official(download(TOURISM, "tourism.zip", fresh))
    map_made, stations, more = mapped(download(MAP, "taiwan.osm.pbf", fresh), review)
    if new := sorted(code for station in stations for code in station.codes if line_of(code) not in LINES):
        raise SystemExit(f"A new line, {', '.join(new)}: give it a name in src/adventopia/places.py first")

    for sight in more:  # the map seldom says in which district something is: the nearest official sight's, then
        sight.town = min(sights, key=lambda other: metres(other.at, sight.at)).town
    sights += more
    for sight in sights:
        if sight.id in review:
            sight.at = review[sight.id].point or sight.at
    with planner(fresh) as url, ThreadPoolExecutor(8) as threads:
        list(threads.map(lambda station: walk(url, station, sights), stations))

    reached: dict[str, tuple[int, str]] = {}  # the walk from the nearest station
    for station in stations:
        for id, minutes in station.walks.items():
            reached[id] = min(reached.get(id, (99, "")), (minutes, station.name))
    by_id = {sight.id: sight for sight in sights if sight.id in reached}
    closed = {id: review[id].name if id in review else sight.name for id, sight in by_id.items() if sight.closed}
    good = {id: row for id, row in review.items() if row.stars and id in by_id and id not in closed}
    for station in stations:
        station.walks = {id: minutes for id, minutes in station.nearest_first() if id in good}
    stations.sort(key=lambda station: min((list(LINES).index(line_of(code)), code) for code in station.codes))
    shown = sorted({id for station in stations for id in station.walks})
    worth = [station for station in stations if worth_a_trip(good[id].stars for id in station.walks)]

    write(
        OUTPUT,
        {
            "made": f"{date.today()}",
            "licence": "ODbL-1.0",
            "sources": [
                {
                    "name": "交通部觀光署 觀光資訊資料庫",
                    "english": "Tourism Administration, Taiwan",
                    "url": "https://data.gov.tw/dataset/7777",
                    "licence": "政府資料開放授權條款-第1版",
                    "date": tourism_made[:10],
                },
                {
                    "name": "© OpenStreetMap contributors",
                    "english": "© OpenStreetMap contributors",
                    "url": "https://www.openstreetmap.org/copyright",
                    "licence": "ODbL-1.0",
                    "date": map_made[:10],
                },
            ],
            "stations": [
                {
                    "name": station.name,
                    "english": station.english,
                    "codes": sorted(station.codes),
                    "walks": list(station.walks.items()),
                }
                for station in stations
            ],
            "places": [
                {
                    "id": id,
                    "name": good[id].name,
                    "english": good[id].english,
                    "kind": good[id].kind,
                    "stars": good[id].stars,
                    "town": by_id[id].town,
                    "at": [round(degrees, 5) for degrees in by_id[id].at],  # to a metre
                }
                for id in shown
            ],
            "closed": sorted(closed.items()),
        },
    )
    print(f"{OUTPUT.relative_to(ROOT)}: {len(stations)} stations, {len(worth)} worth a trip, with {len(shown)} places")
    print(f"Marked as closed, so left out: {', '.join(sorted(closed.values())) or 'none'}")
    gone = [f"{row.name} ({id})" for id, row in review.items() if row.stars and id not in reached]
    print(f"In review.csv, but gone from the sources or too far: {', '.join(gone) or 'none'}")
    unrated = [id for id in reached if id not in review and id not in closed]
    print(f"Not in review.csv yet, so left out: {len(unrated) or 'none'}")
    where = {id: f"{by_id[id].town}, {reached[id][0]} minutes from {reached[id][1]}" for id in unrated}
    rated = {row.name: id for id, row in review.items() if row.stars}
    for id in unrated:  # one source often lists what the other has already
        if other := rated.get(by_id[id].name):
            where[id] += f"; probably the same as {other}, which is rated"
    for id in unrated:
        print(f"  {id}  {by_id[id].name}  {where[id]}")
    if "--unattended" in sys.argv[1:]:
        add_to_review([(id, by_id[id].name, f"new on {date.today()}, not rated yet: {where[id]}") for id in unrated])


def write(output: Path, data: dict[str, Any]) -> None:
    """One station, place or hike on each line, so that a change can be read in Git."""

    def value(item: Any) -> str:
        if isinstance(item, list) and item:
            return "[\n    " + ",\n    ".join(json.dumps(one, ensure_ascii=False) for one in item) + "\n  ]"
        return json.dumps(item, ensure_ascii=False)

    text = "{\n" + ",\n".join(f'  "{key}": {value(item)}' for key, item in data.items()) + "\n}\n"
    part = output.with_suffix(".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    part.replace(output)


if __name__ == "__main__":
    main()
