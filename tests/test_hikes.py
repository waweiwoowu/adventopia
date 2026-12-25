"""hikes.json, the one in the repo: what the build promises, and that it was built after the table's last change."""

import csv
import json
import re
from datetime import date
from importlib.resources import files
from pathlib import Path

from adventopia.hikes import End, load
from adventopia.places import LINES, line_of

HIKES = load()
LEFT_OUT = dict(json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))["left_out"])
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
            "trails": " ".join(map(str, hike.trails)),
            "start": ride(hike.start, True),
            "end": ride(hike.end, False),
            "closed": f"{hike.closed or ''}",
            "notices": " ".join(hike.notices),
            "park": " ".join(hike.park),
        }
        assert now == {key: value for key, value in row.items() if key != "via"}, "run places/hikes.py again"
        assert [f"{stop.name}|{stop.english}".strip("|") for stop in hike.via] == [
            part.strip().rsplit(" ", 2)[0] if "|" in part else "" for part in row["via"].split(";")
        ]


def test_each_hike_is_a_few_hours_and_not_a_mountain() -> None:
    assert HIKES.of >= 150 and len(HIKES.hikes) >= 20
    for hike in HIKES.hikes.values():
        assert 60 <= hike.minutes <= 240 and hike.minutes % 10 == 0, hike.name
        assert 2000 <= hike.metres <= 8000 and hike.up <= 500 and hike.down <= 700, hike.name
        assert hike.trails and hike.districts and hike.notices, hike.name


def test_each_begins_and_ends_at_a_metro_station_or_a_bus_that_often_goes_there() -> None:
    for hike in HIKES.hikes.values():
        for end in (hike.start, hike.end):
            assert end.codes and all(line_of(code) in LINES for code in end.codes), hike.name
            assert 0 < end.every <= 60 if end.lines else (end.every, end.name) == (0, end.station), hike.name
            assert 24.95 < end.at[0] < 25.2 and 121.45 < end.at[1] < 121.65, hike.name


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


def test_the_long_closures() -> None:
    closed = {hike.id: hike.closed for hike in HIKES.hikes.values() if hike.closed}
    assert closed == {"xiangshan": date(2027, 4, 13), "yangfeng": date(2027, 2, 28)}
