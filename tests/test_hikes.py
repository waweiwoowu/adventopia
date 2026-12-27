"""hikes.json and the pictures, those in the repo: what the build promises, and that they were built after the table's
last change."""

import csv
import json
import re
from datetime import date, time
from importlib.resources import files
from pathlib import Path

from PIL import Image

from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY, End, load
from adventopia.places import LINES, line_of
from places import maps

HIKES = load()
DATA = json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))
LEFT_OUT = dict(DATA["left_out"])
with (Path(__file__).parents[1] / "places" / "hikes.csv").open(encoding="utf-8-sig", newline="") as file:
    TABLE = {row["id"]: row for row in csv.DictReader(file)}


def test_it_says_what_the_table_says() -> None:
    assert LEFT_OUT.keys() < TABLE.keys() and all(LEFT_OUT.values())
    assert list(HIKES.hikes) == [id for id in TABLE if id not in LEFT_OUT], "run places/hikes.py again"

    def ride(end: End, start: bool) -> str:
        if not end.lines:
            return end.station
        parts = [end.station, " ".join(name for name, _ in end.lines), f"{end.name}|{end.english}"]
        return " > ".join(parts if start else reversed(parts))

    for hike in HIKES.hikes.values():
        row = TABLE[hike.id]
        now = {
            **{key: getattr(hike, key) for key in ("id", "name", "english", "why", "why_english")},
            **{key: getattr(hike, key) for key in ("note", "note_english")},
            "trails": " ".join(hike.trails),
            "start": ride(hike.start, True),
            "end": ride(hike.end, False),
            "closed": f"{hike.closed or ''}",
            "notices": " ".join(hike.notices),
            "park": " ".join(hike.park),
            "scenic": " ".join(hike.scenic),
            "closures": " ".join(hike.closures),
            "still_open": " ".join(hike.still_open),
        }
        assert now == {key: row[key] for key in row if key not in ("districts", "via")}, "run places/hikes.py again"
        assert set(row["districts"].split()) <= set(hike.districts), "run places/hikes.py again"
        assert [f"{stop.name}|{stop.english}".strip("|") for stop in hike.via] == [
            part.strip().rsplit(" ", 2)[0] if "|" in part else "" for part in row["via"].split(";")
        ]


def test_each_hike_is_a_few_hours_and_not_a_mountain() -> None:
    assert len(HIKES.hikes) >= 25
    for hike in HIKES.hikes.values():
        assert 60 <= hike.minutes <= 240 and hike.minutes % 10 == 0, hike.name
        assert 2000 <= hike.metres <= 8000 and hike.up <= 500 and hike.down <= 700, hike.name


def test_each_has_the_words_for_the_lists_of_its_cities() -> None:
    for hike in HIKES.hikes.values():
        assert hike.districts, hike.name
        assert all(re.fullmatch(rf"({TAIPEI_CITY}|{NEW_TAIPEI})\w\w區", district) for district in hike.districts)
        assert bool(hike.notices) == (TAIPEI_CITY in hike.cities), hike.name
        assert bool(hike.closures) == (NEW_TAIPEI in hike.cities), hike.name
        assert bool(hike.scenic) == any(trail.startswith("A15011000H_") for trail in hike.trails), hike.name
    assert {city for hike in HIKES.hikes.values() for city in hike.cities} == {TAIPEI_CITY, NEW_TAIPEI}
    # The city mends this one, but has no number for it.
    assert [hike.id for hike in HIKES.hikes.values() if not hike.trails] == ["waiwazishan"]


def test_each_begins_and_ends_at_a_metro_station_or_a_bus_that_often_goes_there() -> None:
    for hike in HIKES.hikes.values():
        for end in (hike.start, hike.end):
            assert end.codes and all(line_of(code) in LINES for code in end.codes), hike.name
            assert 0 < end.every <= 60 if end.lines else (end.every, end.name) == (0, end.station), hike.name
            assert (end.last is not None) == bool(end.lines and end is hike.end), hike.name
            assert end.last is None or end.last >= time(19), hike.name  # so nobody who is down before dark misses it
            assert 24.93 < end.at[0] < 25.2 and 121.35 < end.at[1] < 121.65, hike.name


def test_each_name_is_in_english_too() -> None:
    for hike in HIKES.hikes.values():
        stops = [stop for stop in hike.via if stop.name]
        assert stops, hike.name
        names = [hike.start.english, hike.end.english, *(stop.english for stop in stops)]
        for text in (hike.english, hike.why_english, *names):
            assert re.fullmatch(r"[\x20-\x7eü]+", text), (hike.name, text)
        assert bool(hike.note) == bool(hike.note_english), hike.name


def test_no_name_is_there_twice() -> None:
    for names in ([hike.name for hike in HIKES.hikes.values()], [hike.english for hike in HIKES.hikes.values()]):
        assert len(set(names)) == len(names)


def test_each_has_its_own_picture_which_shows_the_way_as_it_is_now() -> None:
    pictures = {path.stem: path for path in maps.MAPS.iterdir()}
    assert HIKES.hikes.keys() <= pictures.keys() <= TABLE.keys(), "run places/hikes.py again"
    for hike in DATA["hikes"]:
        assert maps.drawn_for(pictures[hike["id"]]) == maps.purpose(hike), f"{hike['name']}: run places/hikes.py again"
    for id, hike in HIKES.hikes.items():
        assert hike.picture == pictures[id].read_bytes() and len(hike.picture) < 600_000, id
        with Image.open(pictures[id]) as picture:
            assert picture.format == "JPEG" and max(picture.size) == 1280 and min(picture.size) >= 1000, id


def test_the_long_closures() -> None:
    closed = {hike.id: hike.closed for hike in HIKES.hikes.values() if hike.closed}
    assert closed == {"xiangshan": date(2027, 4, 13), "yangfeng": date(2027, 2, 28)}
