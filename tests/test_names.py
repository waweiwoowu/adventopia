"""Which station somebody means by what they typed."""

import re

import pytest

from adventopia.names import MOST, SIMILAR, Names
from adventopia.places import load

STATIONS = load().stations.values()
NAMES = Names(STATIONS)


def fitting(text: str) -> list[str]:
    stations, fit = NAMES.find(text)
    return [station.name for station in stations] if fit else []


def similar(text: str) -> list[str]:
    """If none fits."""
    stations, fit = NAMES.find(text)
    return [] if fit else [station.name for station in stations]


def wide(text: str) -> str:
    """As a Chinese keyboard can also write letters and numbers."""
    return "".join(chr(ord(letter) + 0xFEE0) if "!" <= letter <= "~" else letter for letter in text)


def test_each_station_by_its_names_and_numbers() -> None:
    for station in STATIONS:
        name, english = station.name, station.english
        said = [name, f"{name}站", f"捷運{name}站", f" {name}！", name.replace("台", "臺"), *name.split("/")]
        said += [english, english.upper(), f"{english} station", f"MRT {english}", *english.split("/"), wide(english)]
        for code in station.codes:
            said += [code, code.lower(), wide(code), f"{code}站", re.sub(r"^([A-Z]+)0", r"\1", code)]  # O04 is O4
        for text in said:
            assert NAMES.exact(text) is station and NAMES.find(text) == ([station], True), text


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("北車", ["台北車站"]),
        ("101", ["台北101/世貿"]),
        ("小巨蛋站", ["台北小巨蛋"]),
        ("鶯歌站", ["鶯歌車站"]),
        ("Taipei Main", ["台北車站"]),
        ("main station", ["台北車站"]),
        ("ZOO", ["動物園"]),
        ("中山", ["中山"]),  # and not those that only begin with it
        ("中山國", ["中山國中", "中山國小"]),
        ("國小", ["中山國小", "三重國小", "新和國小"]),
        ("hospital", ["萬芳醫院", "台大醫院", "亞東醫院", "耕莘安康院區"]),
        # A sentence with a name in it, and nothing longer.
        ("西門町", ["西門"]),
        ("新北投溫泉", ["新北投"]),
        ("木柵動物園", ["木柵", "動物園"]),
        ("我想去頂溪附近爬山", ["頂溪"]),
        ("a hike near Dingxi, please", ["頂溪"]),
        ("從 O04 到淡水", ["頂溪", "淡水"]),
    ],
)
def test_a_part_of_a_name_or_a_name_in_a_sentence(text: str, names: list[str]) -> None:
    assert fitting(text) == names
    assert (NAMES.exact(text) is not None) == (text == "中山")


@pytest.mark.parametrize(
    ("slip", "name"),
    [
        ("台北火車站", "台北車站"),
        ("台北车站", "台北車站"),
        ("市府", "市政府"),
        ("回龍", "迴龍"),
        ("Dinxi", "頂溪"),
        ("Banciao", "板橋"),
        ("Minquan West Road", "民權西路"),
    ],
)
def test_a_slip_brings_similar_names_and_the_right_one_first(slip: str, name: str) -> None:
    assert similar(slip)[0] == name


def test_the_right_one_is_among_a_few_similar_names() -> None:
    for slip, name in (("丁溪", "頂溪"), ("頂西", "頂溪"), ("Danshui", "淡水"), ("Ximending", "西門")):
        assert name in similar(slip) and len(similar(slip)) <= SIMILAR, slip


@pytest.mark.parametrize(
    "text",
    ["謝謝", "你好", "天氣如何", "hi", "hello", "ok", "R99", "捷運站", "站", "MRT station", "👍", "?!", "", "a" * 4096],
)
def test_what_is_no_station(text: str) -> None:
    assert NAMES.find(text) == ([], False) and NAMES.exact(text) is None


def test_a_part_of_too_many_names_says_nothing() -> None:
    assert len([station for station in STATIONS if station.english.startswith("X")]) > 3 and fitting("x") == []
    everything = " ".join(station.name for station in STATIONS)
    assert len(fitting(everything)) == MOST


def test_no_two_stations_have_the_same_name() -> None:
    said = [text for station in STATIONS for text in {station.name, station.english, *station.name.split("/")}]
    assert len({NAMES.exact(text) for text in said}) == len(STATIONS) and len(said) == len(set(said))
