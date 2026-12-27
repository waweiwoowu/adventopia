"""Says what new data changes for whoever uses the bot, as the text of a pull request.

    uv run --no-sync python -m places.changes

It compares places.json, hikes.json and review.csv with those of the last commit. It says nothing if only dates, a
walk's minutes or a few metres of a hike differ: that isn't worth a pull request, and comes along with the next one."""

import csv
import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from adventopia.places import worth_a_trip
from places import build, hikes
from places.build import ROOT

MAPS = "https://www.google.com/maps/search/?"
LONGER = 0.05  # the part of a hike's length by which it must differ to be another way

type Data = dict[str, Any]


def stations_and_places(old: Data, new: Data) -> list[str]:
    stations = [{station["codes"][0]: station["name"] for station in data["stations"]} for data in (old, new)]
    worth = [_worth(data) for data in (old, new)]
    places = [{place["id"]: place["name"] for place in data["places"]} for data in (old, new)]
    closed = [dict(data["closed"]) for data in (old, new)]
    gone, come = _less(places[0], places[1]), _less(places[1], places[0])
    return [
        *_line("Closed, says the source, so not shown", [name for id, name in gone.items() if id in closed[1]]),
        *_line("Open again", [name for id, name in come.items() if id in closed[0]]),
        *_line(
            "Not shown any more: gone from the sources, or over 15 minutes away",
            [name for id, name in gone.items() if id not in closed[1]],
        ),
        *_line("Shown now", [name for id, name in come.items() if id not in closed[0]]),
        *_line("Stations that are gone", _less(stations[0], stations[1]).values()),
        *_line("New stations", _less(stations[1], stations[0]).values()),
        *_line("Stations not worth a trip any more", _less(worth[0], worth[1]).values()),
        *_line("Stations worth a trip now", _less(worth[1], worth[0]).values()),
    ]


def _worth(data: Data) -> dict[str, str]:
    """The names of the stations worth a trip, by key."""
    stars = {place["id"]: place["stars"] for place in data["places"]}
    return {
        station["codes"][0]: station["name"]
        for station in data["stations"]
        if worth_a_trip(stars[id] for id, _ in station["walks"] if id in stars)
    }


def hikes_(old: Data, new: Data) -> list[str]:
    before, after = ({hike["id"]: hike for hike in data["hikes"]} for data in (old, new))
    why = dict(new["left_out"])
    found = [
        f"- **{hike['name']} is left out:** {why.get(id, 'no reason')}" for id, hike in _less(before, after).items()
    ]
    found += _line("Hikes that are back, or new", [hike["name"] for hike in _less(after, before).values()])
    for id, now in after.items():
        if id not in before:
            continue
        was = before[id]
        says = []
        if abs(now["metres"] - was["metres"]) > LONGER * was["metres"]:
            says.append(f"{was['metres'] / 1000:.1f} km is now {now['metres'] / 1000:.1f} km")
        for end in ("start", "end"):
            if was[end]["every"] != now[end]["every"]:
                lines = "/".join(chinese for chinese, _ in now[end]["lines"])
                says.append(f"{lines} at the {end} came every {was[end]['every']} minutes, now {now[end]['every']}")
        if was["end"]["last"] != now["end"]["last"]:
            last = [end["last"] or "none" for end in (was["end"], now["end"])]
            says.append(f"the last bus home left its terminal at {last[0]}, now {last[1]}")
        if says:
            found.append(f"- **{now['name']}:** {'; '.join(says)}")
    return found


def new_sights(old: str, new: str) -> list[str]:
    """The rows that review.csv didn't have."""
    before, after = ({row["id"]: row for row in csv.DictReader(io.StringIO(text))} for text in (old, new))
    return [
        f"- [{row['name']}]({MAPS}{urlencode({'api': 1, 'query': row['name']})}): {row['note']}"
        for row in _less(after, before).values()
    ]


def _less(some: Data, others: Data) -> Data:
    return {key: value for key, value in some.items() if key not in others}


def _line(says: str, names: Any) -> list[str]:
    return [f"- **{says}:** {'、'.join(sorted(names))}"] if names else []


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    def both(path: Path) -> tuple[str, str]:
        """The file as the last commit has it, and as it is."""
        name = f"HEAD:{path.relative_to(ROOT).as_posix()}"
        shown = subprocess.run(["git", "show", name], cwd=ROOT, capture_output=True, check=True)
        return shown.stdout.decode("utf-8-sig"), path.read_text(encoding="utf-8-sig")

    places = stations_and_places(*map(json.loads, both(build.OUTPUT)))
    ways = hikes_(*map(json.loads, both(hikes.OUTPUT)))
    sights = new_sights(*both(build.REVIEW))
    if places:
        print("## Stations and places\n", *places, "", sep="\n")
    if ways:
        print("## Hikes\n", *ways, "", sep="\n")
    if sights:
        print("## New sights that nobody has rated\n", *sights, "", sep="\n")
        print("They aren't shown. If that's right, there is nothing to do but merge. To show one, give it stars in")
        print("`places/review.csv` and run `places/build.py`.\n")


if __name__ == "__main__":
    main()
