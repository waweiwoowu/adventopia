"""What places/changes.py says about new data, and when it says nothing."""

import copy
import json
from importlib.resources import files
from typing import Any

import pytest

from places.changes import hikes_, new_sights, stations_and_places

PLACES, HIKES = (
    json.loads(files("adventopia").joinpath(name).read_text(encoding="utf-8")) for name in ("places.json", "hikes.json")
)


@pytest.fixture
def places() -> Any:
    return copy.deepcopy(PLACES)


@pytest.fixture
def hikes() -> Any:
    return copy.deepcopy(HIKES)


def test_nothing_to_say_about_dates_a_walks_minutes_or_a_few_metres(places: Any, hikes: Any) -> None:
    places["made"] = hikes["made"] = places["sources"][0]["date"] = "2030-01-01"
    places["stations"][0]["walks"][0][1] += 1
    hikes["hikes"][0]["metres"] += 100
    assert stations_and_places(PLACES, places) == hikes_(HIKES, hikes) == []


def test_a_place_closes_opens_goes_and_comes(places: Any) -> None:
    needed = {id for station in places["stations"] if len(station["walks"]) < 4 for id, _ in station["walks"]}
    closes, goes = [place for place in places["places"] if place["id"] not in needed][:2]
    places["places"] = [place for place in places["places"] if place not in (closes, goes)]
    places["closed"].append([closes["id"], closes["name"]])
    now = stations_and_places(PLACES, places)
    assert len(now) == 2 and now[0].startswith("- **Closed") and now[0].endswith(f" {closes['name']}")
    assert now[1].startswith("- **Not shown any more") and now[1].endswith(f" {goes['name']}")
    back = stations_and_places(places, PLACES)
    assert back == [f"- **Open again:** {closes['name']}", f"- **Shown now:** {goes['name']}"]


def test_a_station_is_not_worth_a_trip_any_more(places: Any) -> None:
    station = next(one for one in places["stations"] if len(one["walks"]) == 2)
    station["walks"] = []
    assert stations_and_places(PLACES, places) == [f"- **Stations not worth a trip any more:** {station['name']}"]
    assert stations_and_places(places, PLACES) == [f"- **Stations worth a trip now:** {station['name']}"]


def test_a_new_station(places: Any) -> None:
    gone = next(one for one in places["stations"] if not one["walks"])
    places["stations"].remove(gone)
    assert stations_and_places(places, PLACES) == [f"- **New stations:** {gone['name']}"]
    assert stations_and_places(PLACES, places) == [f"- **Stations that are gone:** {gone['name']}"]


def test_a_hike_is_left_out_and_comes_back(hikes: Any) -> None:
    gone = hikes["hikes"].pop(0)
    hikes["left_out"].append([gone["id"], "the map calls a part of it closed"])
    assert hikes_(HIKES, hikes) == [f"- **{gone['name']} is left out:** the map calls a part of it closed"]
    assert hikes_(hikes, hikes) == []  # it stays away, which is no news
    assert hikes_(hikes, HIKES) == [f"- **Hikes that are back, or new:** {gone['name']}"]


def test_the_last_bus_home_changes(hikes: Any) -> None:
    hike = next(hike for hike in hikes["hikes"] if hike["end"]["lines"])
    was, hike["end"]["last"] = hike["end"]["last"], "19:10"
    says = f"- **{hike['name']}:** the last bus home left its terminal at {was}, now 19:10"
    assert hikes_(HIKES, hikes) == [says]


def test_a_hikes_bus_and_way_change(hikes: Any) -> None:
    hike = next(hike for hike in hikes["hikes"] if hike["start"]["lines"])
    bus, was = hike["start"]["lines"][0][0], hike["start"]["every"]
    hike["start"]["every"], hike["metres"] = 60, hike["metres"] * 2
    (says,) = hikes_(HIKES, hikes)
    assert says.startswith(f"- **{hike['name']}:** ") and " km is now " in says
    assert bus in says and says.endswith(f"at the start came every {was} minutes, now 60")


def test_a_new_sight() -> None:
    old = "id,stars,kind,name,english,point,note\nQ1,2,park,甲,A,,\n"
    assert new_sights(old, old) == []
    (says,) = new_sights(old, old + "Q2,0,,乙,,,6 minutes from 龍山寺\n")
    assert says == "- [乙](https://www.google.com/maps/search/?api=1&query=%E4%B9%99): 6 minutes from 龍山寺"
