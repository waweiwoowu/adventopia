import pytest

from adventopia import texts
from adventopia.badges import LEVELS, Tally, tally
from adventopia.hikes import load as load_hikes
from adventopia.places import LINES, load
from tests.test_texts import bare

HIKES, STATIONS = load_hikes().hikes, load().stations
HUSHAN = HIKES["hushan"]


def of(*ideas: str) -> Tally:
    return tally(ideas, HIKES, STATIONS)


def test_a_hike_counts_once_but_every_climb_counts() -> None:
    twice = of("i:hushan", "j:hushan")  # by itself, and as half a day
    assert (twice.hikes, twice.stations, twice.lines) == (1, 0, 0)
    assert (twice.metres, twice.climb) == (2 * HUSHAN.metres, 2 * round(HUSHAN.up, -1))
    assert twice.badges == [("hikes", 1)]


def test_a_station_counts_once_with_all_its_lines() -> None:
    main = next(station for station in STATIONS.values() if station.name == "台北車站")
    done = of("o:R28:7:0", "s:R28:Q1+Q2", f"o:{main.key}:7:0")
    assert (done.stations, done.hikes, done.climb) == (2, 0, 0)
    assert done.lines == len({"R", *(code.rstrip("0123456789") for code in main.codes)}) > 1


def test_what_the_data_no_longer_has_still_counts() -> None:
    done = of("i:gone", "i:hushan", "s:X99:Q1")
    assert (done.hikes, done.all_hikes) == (2, len(HIKES) + 1)
    assert (done.stations, done.all_stations) == (1, len(STATIONS) + 1)
    assert done.metres == HUSHAN.metres


def test_every_badge_can_be_earned() -> None:
    everything = of(*(f"i:{id}" for id in HIKES), *(f"o:{key}:7:0" for key in STATIONS))
    assert everything.badges == [(what, level) for what, levels in LEVELS.items() for level in levels]
    assert everything.lines == len(LINES) and all(everything.next(what) is None for what in LEVELS)


def test_a_badge_comes_at_its_level_and_not_before() -> None:
    ids = list(HIKES)
    before, after = (of(*(f"i:{id}" for id in ids[:count])) for count in (4, 5))
    assert ("hikes", 5) not in before.badges and before.next("hikes") == 5
    assert ("hikes", 5) in after.badges and after.next("hikes") == 10


def test_nothing_done_yet() -> None:
    assert bare(texts.badges(of(), "zh")) == [
        "🏅 成就",
        "",
        "⛰️ 38 座山爬過 0 座",
        "下一個：第一座山",
        "",
        "🧗 一共爬升 0 公尺",
        "下一個：台北 101 的高度，還差 508 公尺",
        "",
        "🚇 155 站去過 0 站",
        "下一個：第一站",
        "",
        "🗺 10 條線去過 0 條",
        "下一個：5 條線，還差 5 條",
        "",
        "從計畫那天起，按計畫下面的 🏁 去過了，就會算進來。",
    ]


def test_the_badges_in_words() -> None:
    done = Tally(hikes=6, climb=1540, stations=12, lines=5, metres=31240, all_hikes=38, all_stations=155)
    assert bare(texts.badges(done, "zh"))[2:-2] == [
        "⛰️ 38 座山爬過 6 座，走了 31.2 公里",
        "🏅 第一座山 · 5 座山",
        "下一個：10 座山，還差 4 座",
        "",
        "🧗 一共爬升 1,540 公尺",
        "🏅 台北 101 的高度 · 七星山的高度",
        "下一個：玉山的高度，還差 2,412 公尺",
        "",
        "🚇 155 站去過 12 站",
        "🏅 第一站 · 5 站 · 10 站",
        "下一個：25 站，還差 13 站",
        "",
        "🗺 10 條線去過 5 條",
        "🏅 5 條線",
        "下一個：10 條線，還差 5 條",
    ]
    english = bare(texts.badges(done, "en"))
    assert english[2:5] == ["⛰️ 6 of 38 hikes, 31.2 km on foot", "🏅 First hike · 5 hikes", "Next: 10 hikes, 4 to go"]
    assert english[7:9] == [
        "🏅 As high as Taipei 101 · As high as Mt. Qixing",
        "Next: As high as Yushan, 2,412 m to go",
    ]


@pytest.mark.parametrize("language", ["zh", "en"])
def test_new_badges_fit_where_telegram_shows_them(language: str) -> None:
    for badge in ((what, level) for what, levels in LEVELS.items() for level in levels):
        # One tap brings two at the most: a hike counts for hikes and metres, and a station for stations and lines.
        said = f"{texts.SAYS[language]['noted']} {texts.new_badges([badge, ('climb', 8849)], language)}"
        assert len(said) <= 200, said
