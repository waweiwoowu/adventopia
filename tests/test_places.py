"""places.json, the one in the repo: what the build promises, and that it was built after the last change of the
review."""

import csv
import re
from collections import Counter
from pathlib import Path

from adventopia.places import KINDS, LINES, line_of, load

PLACES = load()
SHOWN = {place.id: place for station in PLACES.stations.values() for place, _ in station.walks}


def test_all_stations_are_in_it_and_most_are_worth_a_trip() -> None:
    assert len(PLACES.stations) >= 155 and len({station.name for station in PLACES.stations.values()}) >= 155
    assert len(PLACES.stations) / 2 < len(PLACES.worth) < len(PLACES.stations)
    for station in PLACES.stations.values():
        stars = [place.stars for place, _ in station.walks]
        assert (station in PLACES.worth) == (3 in stars or len(stars) > 1), station.name
        assert all(line_of(code) in LINES for code in station.codes), station.name
        assert re.fullmatch(r"[\x20-\x7e]+", station.english), station.name


def test_each_walk_is_within_15_minutes_and_the_nearest_comes_first() -> None:
    for station in PLACES.stations.values():
        minutes = [minutes for _, minutes in station.walks]
        assert minutes == sorted(minutes) and all(1 <= each <= 15 for each in minutes), station.name


def test_no_place_is_in_it_twice() -> None:
    for names in ([p.name for p in SHOWN.values()], [p.english.lower() for p in SHOWN.values()]):
        assert [name for name, times in Counter(names).items() if times > 1] == []


def test_each_place_has_an_english_name() -> None:
    for place in SHOWN.values():
        assert re.fullmatch(r"[\x20-\x7eé]+", place.english), place.name
        assert place.kind in KINDS and re.match("臺北市|新北市", place.town), place.name


def test_nothing_that_its_source_marks_as_closed_is_in_it() -> None:
    assert PLACES.closed and not PLACES.closed.keys() & SHOWN.keys()
    assert not set(PLACES.closed.values()) & {place.name for place in SHOWN.values()}


def test_it_says_what_the_review_says() -> None:
    with (Path(__file__).parents[1] / "places" / "review.csv").open(encoding="utf-8-sig", newline="") as file:
        review = {row["id"]: row for row in csv.DictReader(file)}
    for place in SHOWN.values():
        row = review[place.id]
        now = (row["stars"], row["kind"], row["name"], row["english"])
        assert now == (str(place.stars), place.kind, place.name, place.english), "run places/build.py again"
