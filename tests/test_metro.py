"""The metro's network, by the stations in places.json. The rides were counted by hand, from the stations' numbers."""

from itertools import pairwise

import pytest

from adventopia.hikes import load as load_hikes
from adventopia.metro import BRANCHES, Metro, Ride
from adventopia.places import LINES, load

STATIONS = load().stations
NAMED = {station.name: station for station in STATIONS.values()}
HIKES = load_hikes()
METRO = Metro(STATIONS.values())


def test_each_line_has_its_stations_in_their_order() -> None:
    assert list(METRO.lines) == list(LINES) and all(METRO.lines.values())
    assert {station.key for line in METRO.lines.values() for station in line} == STATIONS.keys()
    ends = {line: (stations[0].name, stations[-1].name) for line, stations in METRO.lines.items()}
    assert ends["R"] == ("廣慈/奉天宮", "淡水") and ends["BL"] == ("頂埔", "南港展覽館")
    names = [station.name for station in METRO.lines["R"]]
    assert names[names.index("北投") :][:3] == ["北投", "新北投", "復興崗"]
    orange = [station.name for station in METRO.lines["O"]]
    assert orange[-6:] == ["迴龍", "三重國小", "三和國中", "徐匯中學", "三民高中", "蘆洲"]


@pytest.mark.parametrize(
    ("start", "end", "stops", "changes"),
    [
        ("台北車站", "台北車站", 0, 0),
        ("台北車站", "劍潭", 5, 0),
        ("頂溪", "景美", 5, 1),
        ("動物園", "大安", 8, 0),
        ("石牌", "景美", 16, 1),
        ("板橋", "劍潭", 10, 1),
        ("南勢角", "迴龍", 12, 2),  # quicker by the Circular Line than the 20 stops without a change
        # The trains to 新北投 and 小碧潭 only go to and fro.
        ("新北投", "北投", 1, 0),
        ("新北投", "石牌", 4, 1),
        ("小碧潭", "大坪林", 2, 1),
        # Those to 蘆洲 and 迴龍 come from 南勢角, and part at 大橋頭.
        ("南勢角", "蘆洲", 16, 0),
        ("大橋頭", "迴龍", 9, 0),
        ("迴龍", "蘆洲", 14, 1),
        ("台北橋", "三重國小", 2, 1),
        # The same at 濱海沙崙, in 淡海.
        ("紅樹林", "淡水漁人碼頭", 11, 0),
        ("崁頂", "淡水漁人碼頭", 5, 1),
        ("雙城", "大坪林", 9, 1),
        ("林口", "泰山貴和", 3, 0),  # past A7 and A8, which are in Taoyuan
        ("林口", "台北車站", 8, 0),
        ("鶯桃福德", "永寧", 12, 1),
    ],
)
def test_a_ride(start: str, end: str, stops: int, changes: int) -> None:
    there, back = (METRO.rides(NAMED[one])[NAMED[other].key] for one, other in ((start, end), (end, start)))
    assert there == back == Ride(stops, changes)


def test_each_station_reaches_all_others() -> None:
    for station in STATIONS.values():
        assert METRO.rides(station).keys() == STATIONS.keys(), station.name


def test_only_the_known_branches_have_numbers_of_their_own() -> None:
    """If this fails after new data, a line has a new branch: it needs a row in BRANCHES."""
    codes = {code for station in STATIONS.values() for code in station.codes}
    branches = {code for fork, codes, _ in BRANCHES for code in (fork, *codes)}
    assert branches <= codes
    for line in LINES:
        main = sorted(
            int(code.removeprefix(line))
            for code in codes - {code for _, own, _ in BRANCHES for code in own}
            if code.removeprefix(line).isdigit()
        )
        assert main and all(after - before <= 3 for before, after in pairwise(main)), line  # A7 and A8 are Taoyuan's


def test_the_nearest_stations_come_first() -> None:
    near = METRO.nearest(NAMED["石牌"], [NAMED["淡水"], NAMED["石牌"], NAMED["景美"], NAMED["芝山"]])
    assert [station.name for station, _ in near] == ["石牌", "芝山", "淡水", "景美"]
    assert [way.ride.stops for _, way in near] == [0, 2, 9, 16] and {way.station.name for _, way in near} == {"石牌"}


def hikes(start: str) -> list[str]:
    return [hike.name for hike, _ in METRO.nearest_hikes(NAMED[start], HIKES.hikes.values())]


def test_a_stations_own_hikes_come_first_then_the_nearest() -> None:
    assert hikes("頂溪")[:2] == ["烘爐地–南勢角山", "仙跡岩"]  # three stops, and five with a change
    assert hikes("新店")[:3] == ["獅頭山", "獅頭山–大香山–貓空", "和美山–碧潭"]  # as the table has them
    assert set(hikes("新北投")[:2]) == {"軍艦岩–丹鳳山", "中正山"}  # which end there
    assert hikes("象山")[:2] == ["象山", "土庫岳–更寮古道"]  # the second only by bus
    assert set(hikes("石牌")[:5]) == {"軍艦岩–丹鳳山", "竹子湖", "陽峰古道–龍鳳谷", "天母古道", "橫嶺古道–半嶺步道"}
    for station in STATIONS.values():
        near = METRO.nearest_hikes(station, HIKES.hikes.values())
        here = [station.key in (hike.start.key, hike.end.key) for hike, _ in near]
        assert here == sorted(here, reverse=True) and any(here) == (station.key in HIKES.stations), station.name
        assert len(near) == len(HIKES.hikes)
        assert all((way.ride.stops == 0) == (hike.start.key == station.key) for hike, way in near), station.name


def test_a_bus_that_seldom_comes_makes_a_hike_farther() -> None:
    assert hikes("劍潭")[:4] == ["劍潭山–老地方–文間山", "橫嶺古道–半嶺步道", "天母古道", "坪頂古圳–平溪步道"]
