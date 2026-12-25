"""The pictures' geometry. The pictures themselves are in test_hikes.py."""

import copy
import json
import math
from importlib.resources import files
from itertools import pairwise

import pytest

from places import maps
from places.build import Point, metres

HIKES = json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))["hikes"]


def stops(hike: dict[str, object]) -> list[Point]:
    start, via, end = hike["start"], hike["via"], hike["end"]
    assert isinstance(start, dict) and isinstance(via, list) and isinstance(end, dict)
    return [tuple(start["at"]), *(tuple(stop[2:]) for stop in via), tuple(end["at"])]


@pytest.mark.parametrize("hike", HIKES, ids=lambda hike: hike["id"])
def test_the_way_is_inside_the_picture_with_north_up_and_one_scale(hike: dict[str, object]) -> None:
    line = stops(hike)
    frame = maps.Frame(line)
    wide, high = frame.size
    assert max(wide, high) == maps.SIZE * maps.FINE and 0.79 < wide / high < 1.26
    for at in line:
        x, y = frame(at)
        assert 0.1 * wide < x < 0.9 * wide and 0.1 * high < y < 0.9 * high
        assert frame.where(x, y) == pytest.approx(at)
    for a, b in pairwise(line):
        assert math.dist(frame(a), frame(b)) == pytest.approx(metres(a, b) * frame.scale, rel=0.001, abs=0.5)
    assert frame((line[0][0] + 0.001, line[0][1]))[1] < frame(line[0])[1]


def test_a_picture_is_drawn_again_only_if_something_on_its_way_changed() -> None:
    hike = HIKES[0]
    now = maps.purpose(hike)

    def after(**changes: object) -> str:
        return maps.purpose({**copy.deepcopy(hike), **changes})

    assert after(why="another reason", minutes=10, closed="2027-01-01", notices=[]) == now
    assert after(start={**hike["start"], "every": 99}) == now
    assert after(metres=hike["metres"] + 1) != now and after(via=hike["via"][1:]) != now
    assert after(end={**hike["end"], "name": "another"}) != now
