import random
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from adventopia import draw
from adventopia.draw import CLOSED, Outing
from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY
from adventopia.hikes import load as load_hikes
from adventopia.outside import Closure, News, Notice
from adventopia.places import Place, load
from adventopia.when import DARK, RAIN, STORM, WARNING, Alert
from tests.weather import MONDAY, forecast

STATIONS = {station.key: station for station in load().worth}
HIKES = load_hikes().hikes
OPEN = {hike.id for hike in HIKES.values() if not hike.closed}
ROCKY = {hike.id for hike in HIKES.values() if hike.note}
OVER_THERE = {hike.id for hike in HIKES.values() if NEW_TAIPEI in hike.cities}  # one of them also in Taipei


def test_a_draw_is_never_one_of_the_recent_stations() -> None:
    recent = list(STATIONS)[: draw.REMEMBERED]
    assert stations(recent) == STATIONS.keys() - set(recent)


def stations(recent: Sequence[str] = (), times: int = 2000) -> set[str]:
    """The keys of what may come up."""
    return {draw.order(STATIONS.values(), recent)[0].key for _ in range(times)}


def test_when_only_recent_stations_are_left_the_oldest_comes_first() -> None:
    first, second, *others = STATIONS
    assert stations([first, *others, second], times=50) == {second}
    assert stations([*others, first], times=50) == {second}
    order = [station.key for station in draw.order(STATIONS.values(), [first, second])]
    assert order[-2:] == [second, first] and sorted(order) == sorted(STATIONS)


def test_a_station_without_a_place_has_one_empty_page() -> None:
    empty = [station for station in load().stations.values() if not station.walks]
    assert empty and all((draw.pages(one), draw.page(one, 7, 0)) == (1, []) for one in empty)


def test_the_pages_have_each_place_once() -> None:
    for station in STATIONS.values():
        for seed in range(20):
            pages = [draw.page(station, seed, number) for number in range(draw.pages(station))]
            assert all(1 <= len(page) <= draw.SHOWN for page in pages)
            assert Counter(walk for page in pages for walk in page) == Counter(station.walks), station.name


def test_a_button_gives_the_same_page_each_time() -> None:
    for station in STATIONS.values():
        assert draw.page(station, 7, 1) == draw.page(station, 7, 1) == draw.page(station, 7, 1 + draw.pages(station))


def test_the_first_page_has_the_best_and_different_kinds() -> None:
    longshan = next(station for station in STATIONS.values() if station.name == "龍山寺")
    first = [[place for place, _ in draw.page(longshan, seed, 0)] for seed in range(200)]
    assert all(len({place.kind for place in page}) == draw.SHOWN for page in first)
    assert sum(page_has(page, "艋舺龍山寺") for page in first) > 180  # now and then, three other great ones beat it


def page_has(page: list[Place], name: str) -> bool:
    return name in [place.name for place in page]


# ---- Hikes ----


def news(
    rain: Collection[int] = (),
    storm: Collection[int] = (),
    *alerts: Alert,
    notices: tuple[Notice, ...] = (),
    park: tuple[Notice, ...] = (),
    scenic: tuple[Notice, ...] = (),
    closures: tuple[Closure, ...] = (),
) -> News:
    return News(forecast(rain, storm), alerts, notices, park, scenic, closures)


def notice(text: str, days_ago: float) -> Notice:
    return Notice("公告", text, "https://www.geo.gov.taipei/", MONDAY - timedelta(days=days_ago))


def outings(news: News, recent: Collection[str] = (), now: datetime = MONDAY) -> dict[str, Outing]:
    """All that may come up, by the hike's id: one after the other of those that chance has to choose from."""
    found: dict[str, Outing] = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(random, "choice", lambda those: those[min(len(found), len(those) - 1)])
        while (outing := draw.hike(HIKES.values(), list(recent), now, news)) and outing.hike.id not in found:
            found[outing.hike.id] = outing
    return found


def test_on_a_fine_morning_any_open_hike_comes_up_for_today() -> None:
    found = outings(news())
    assert found.keys() == OPEN and "xiangshan" not in found
    assert all(outing.window.day == outing.today == MONDAY.date() for outing in found.values())
    assert all(outing.skipped == () and not outing.wet for outing in found.values())


def test_a_chat_gets_its_recent_hikes_again_only_when_nothing_else_is_left() -> None:
    recent = sorted(OPEN)[:10]
    assert outings(news(), recent).keys() == OPEN - set(recent)
    assert outings(news(), sorted(OPEN)).keys() == OPEN


def test_the_first_day_that_will_do_and_why_not_sooner() -> None:
    evening = MONDAY.replace(hour=19)
    found = outings(news(), now=evening).values()
    assert {(outing.window.day - outing.today, outing.skipped) for outing in found} == {(timedelta(days=1), (DARK,))}
    tomorrow = range(24, 48, 3)
    found = outings(news(rain=tomorrow), now=evening).values()
    assert {(outing.window.day - outing.today, outing.skipped) for outing in found} == {
        (timedelta(days=2), (DARK, RAIN))
    }
    found = outings(news(storm=[6, 30])).values()  # in the morning, on both days
    assert {outing.skipped for outing in found} == {(STORM, STORM)}


def test_when_it_rains_for_three_days_only_the_easy_hikes_come_up() -> None:
    found = outings(news(rain=range(0, 96, 3)))
    assert found.keys() == OPEN - ROCKY and all(outing.wet for outing in found.values())
    assert outings(news(rain=range(0, 96, 3)), sorted(OPEN - ROCKY)).keys() == OPEN - ROCKY


def test_no_hike_in_storms_or_when_nobody_knows() -> None:
    typhoon = Alert("陸上颱風警報", MONDAY - timedelta(hours=9), MONDAY + timedelta(days=3), TAIPEI_CITY)
    assert outings(news((), (), typhoon, replace(typhoon, city=NEW_TAIPEI))) == {}
    assert outings(news((), (), typhoon)).keys() == OVER_THERE - {"daxiangshan"}
    assert outings(news(storm=range(0, 96, 3))) == {}
    known = news()
    assert outings(replace(known, forecast=None)) == outings(replace(known, alerts=None)) == {}


@pytest.mark.parametrize("city", (TAIPEI_CITY, NEW_TAIPEI))
def test_a_warning_that_does_not_rule_it_out_is_told(city: str) -> None:
    wind = Alert("陸上強風特報", MONDAY, MONDAY + timedelta(days=1), city)
    later = Alert("濃霧特報", MONDAY + timedelta(days=2), MONDAY + timedelta(days=3), city)
    windy = {hike.id for hike in HIKES.values() if city in hike.cities}
    found = outings(news((), (), wind, later))
    assert found.keys() == OPEN - (ROCKY & windy)
    for id, outing in found.items():
        assert outing.alerts == ((wind,) if id in windy else ()), id
    found = outings(news((), (), wind), OPEN - (ROCKY & windy))
    assert found.keys() == ROCKY & windy  # none of them today or tomorrow
    assert {outing.skipped for outing in found.values()} == {(WARNING, WARNING)}


def test_a_hike_that_a_new_notice_names_is_left_out() -> None:
    new, old = notice("天母古道、貴子坑與白石湖吊橋封閉", 13), notice("虎山步道施工", 15)
    found = outings(news(notices=(new, old)))
    assert found.keys() == OPEN - {"tianmu", "guizikeng", "daluntoushan", "zhongyongshan"}
    assert found["hushan"].notices == (old,) and found["maokong"].notices == ()
    assert outings(replace(news(), notices=None))["hushan"].notices is None


def test_the_parks_notices_close_only_the_hikes_in_the_park() -> None:
    new, old = notice("橫嶺古道、中正山與貴子坑封閉", 13), notice("坪頂古圳步道施工", 15)
    found = outings(news(park=(new, old)))
    assert found.keys() == OPEN - {"hengling", "zhongzhengshan"}
    assert found["pingding"].park == (old,) and found["pingding"].notices == () == found["zhuzihu"].park
    unread = outings(replace(news(notices=(new,)), park=None))  # the city's still count, and all others come up
    assert unread.keys() == OPEN - {"hengling", "zhongzhengshan", "guizikeng"}
    assert unread["pingding"].park is None and unread["pingding"].notices == ()


def test_the_scenic_areas_notices_close_only_the_hike_in_it() -> None:
    new, old = notice("硬漢嶺與橫嶺古道封閉", 13), notice("楓櫃斗湖步道施工", 15)
    assert outings(news(scenic=(new, old))).keys() == OPEN - {"guanyinshan"}
    assert draw.why_not(HIKES["guanyinshan"], MONDAY, news(scenic=(new,))) == draw.NOTICED
    found = outings(news(notices=(notice("硬漢嶺封閉", 1),), scenic=(old,)))  # Taipei's say nothing about it
    assert found.keys() == OPEN and found["guanyinshan"].scenic == (old,) and found["hengling"].scenic == ()
    assert outings(replace(news(), scenic=None))["guanyinshan"].scenic is None


def closure(text: str, district: str = "新店區", until: int | None = None) -> Closure:
    """Until so many days from Monday."""
    return Closure(NEW_TAIPEI + district, text, None if until is None else MONDAY.date() + timedelta(days=until))


def test_new_taipeis_list_closes_the_hikes_that_it_names() -> None:
    lines = (
        closure("獅頭山步道封閉中"),
        closure("鳶山步道封閉", "三峽區", 2),
        closure("青龍嶺步道封閉", "樹林區", 0),
        closure("孫龍步道封閉", "鶯歌區", -1),
        closure("獅頭山公園的南勢角山與象山封閉", "金山區"),  # the same names in another district
    )
    found = outings(news(closures=lines))
    assert found.keys() == OPEN - {"shitoushan", "daxiangshan", "yuanshan", "qinglongling"}
    assert found["yinggeshi"].closures == (lines[3],) and found["yinggeshi"].skipped == ()
    assert found["hongludi"].closures == () == found["hushan"].closures
    late = outings(news(closures=lines, storm=[6]))  # nothing for today, so it's a day later for all
    assert late.keys() == found.keys() | {"qinglongling"} and late["qinglongling"].skipped == (CLOSED,)
    unread = outings(replace(news(), closures=None))
    assert unread.keys() == OPEN and unread["hongludi"].closures is None


def test_a_closure_that_leaves_the_hikes_own_part_open() -> None:
    """The city's line on 2026-12-27. The hike takes the green line, and the map leaves the blue one out."""
    line = closure("和美山步道因跨橋棧道損壞，部分路段將暫時封閉（藍線從迎賓平台至詩歌廣場，綠線不受影響）。")
    hill = HIKES["hemeishan"]
    outing = draw.hike([hill], [], MONDAY, news(closures=(line,)))
    assert outing is not None and outing.closures == (line,)
    for text in ("和美山步道因跨橋棧道損壞，全線封閉。", "碧潭吊橋封閉整修"):
        assert draw.hike([hill], [], MONDAY, news(closures=(line, closure(text)))) is None, text


def test_without_the_forecast_for_a_city_only_the_others_hikes_come_up() -> None:
    known = {district: slots for district, slots in forecast().items() if not district.startswith(NEW_TAIPEI)}
    found = outings(replace(news(), forecast=known))
    assert found.keys() == OPEN - OVER_THERE
    known = {district: slots for district, slots in forecast().items() if district.startswith(NEW_TAIPEI)}
    found = outings(replace(news(), forecast=known))
    assert found.keys() == OVER_THERE - {"daxiangshan"}  # which goes on to Taipei


@pytest.mark.parametrize(
    ("words", "ids"),
    [  # from the park's notices of 2026, and its page about the state of its trails
        ("龍鳳谷親水公園12/29起進行無障礙環境改善 施工期間暫停開放", {"yangfeng"}),
        ("中正山步道(中正山第1登山口至中正山停車場)", {"zhongzhengshan"}),
        ("坪頂古圳步道", {"pingding"}),
        ("守護百年歷史記憶！竹子湖蓬萊米原種田故事館12/1起閉館整修", set()),  # a museum
        ("連續假期期間，時逢竹子湖繡球花季，上山管制自7時至16時", set()),
        ("往擎天崗嶺頭喦的步道封閉，請改搭公車至頂半嶺站", set()),  # a shrine, and a bus stop
        ("七星山主峰步道部分路段封閉施工 遊客請改道通行", set()),
    ],
)
def test_the_words_for_the_parks_notices(words: str, ids: set[str]) -> None:
    known = news(park=(notice(words, 1),))
    hikes = [replace(hike, closed=None) for hike in HIKES.values()]
    assert {hike.id for hike in hikes if draw.hike([hike], [], MONDAY, known) is None} == ids


@pytest.mark.parametrize(
    ("words", "shut"),
    [  # from the scenic area's notices of 2023 and 2026 that say that something is closed
        ("觀音山登山步道系統 【暫停開放】 風大落石危險，拉封鎖線", True),
        ("觀音山：為維遊客安全，觀音山登山步道今日採預警性封閉", True),
        ("觀音山牛港稜支線步道發生土石崩落", True),  # not on the way, but the same rain fell on it
        ("野柳地質公園第一區燭台石景觀區暫時封閉", False),
        ("和平島地質公園關閉沙灘及水域", False),
    ],
)
def test_the_words_for_the_scenic_areas_notices(words: str, shut: bool) -> None:
    known = news(scenic=(notice(words, 1),))
    assert (draw.hike([HIKES["guanyinshan"]], [], MONDAY, known) is None) == shut


def test_the_first_of_some_hikes_in_their_order() -> None:
    hikes = [HIKES[id] for id in ("xiangshan", "jinmianshan", "hushan", "maokong")]  # closed, and rocky

    def first(news: News) -> tuple[str, bool] | None:
        outing = draw.first_hike(hikes, MONDAY, news)
        return (outing.hike.id, outing.wet) if outing else None

    assert first(news()) == ("jinmianshan", False)
    assert first(news(notices=(notice("金面山步道封閉", 1),))) == ("hushan", False)
    assert first(news(rain=range(0, 96, 3))) == ("hushan", True)  # rocks are no place for the rain
    assert first(news(storm=range(0, 96, 3))) is None is first(replace(news(), forecast=None))
    # A dry one comes before a nearer one in the rain.
    wet = dict.fromkeys(("臺北市信義區", "臺北市內湖區"), forecast(rain=range(0, 96, 3))["臺北市信義區"])
    assert first(replace(news(), forecast={**forecast(), **wet})) == ("maokong", False)


def test_what_is_against_a_hike() -> None:
    hill = HIKES["hushan"]
    for closed, why in ((1, draw.WEATHER), (2, CLOSED)):  # days from now: until the day after tomorrow counts
        there = replace(hill, closed=MONDAY.date() + timedelta(days=closed))
        assert draw.why_not(there, MONDAY, news()) == why
    assert draw.why_not(hill, MONDAY, news(notices=(notice("虎山步道封閉", 13),))) == draw.NOTICED
    assert draw.why_not(hill, MONDAY, news(notices=(notice("虎山步道封閉", 15),))) == draw.WEATHER
    assert draw.why_not(HIKES["hengling"], MONDAY, news(park=(notice("橫嶺古道封閉", 1),))) == draw.NOTICED
    there = HIKES["daxiangshan"]
    for until, why in ((None, CLOSED), (2, CLOSED), (1, draw.WEATHER)):
        assert draw.why_not(there, MONDAY, news(closures=(closure("大香山步道封閉", until=until),))) == why
    for city in (TAIPEI_CITY, NEW_TAIPEI):
        half = {district: slots for district, slots in forecast().items() if district.startswith(city)}
        assert draw.why_not(there, MONDAY, replace(news(), forecast=half)) == draw.UNREAD
        shut = replace(news(closures=(closure("大香山步道封閉"),)), forecast=half)
        assert draw.why_not(there, MONDAY, shut) == CLOSED


def test_a_long_closure_ends() -> None:
    hill = replace(HIKES["hushan"], closed=MONDAY.date())
    outing = draw.hike([hill], [], MONDAY, news())
    assert outing is not None and outing.skipped == (CLOSED,)
    assert draw.hike([replace(hill, closed=MONDAY.date() + timedelta(days=2))], [], MONDAY, news()) is None


# ---- On a day that somebody chose ----


def on(ahead: int, *ids: str, news: News, recent: Collection[str] = (), now: datetime = MONDAY) -> Outing | None:
    """So many days from Monday."""
    hikes = [HIKES[id] for id in ids or HIKES]
    return draw.hike(hikes, list(recent), now, news, chosen=MONDAY.date() + timedelta(days=ahead))


@pytest.mark.parametrize("ahead", (0, 1, 2, 3, 4, 60))
def test_a_hike_is_on_the_chosen_day_and_no_other(ahead: int) -> None:
    for _ in range(20):
        found = on(ahead, news=news())
        assert found is not None and found.chosen and found.skipped == () and not found.wet
        assert found.window.day == MONDAY.date() + timedelta(days=ahead)
        assert found.window.known == (ahead <= 3) == bool(found.window.rain)
        assert found.window.last + found.hike.time <= found.window.sunset - timedelta(minutes=30)


def test_the_chosen_day_has_the_same_rules_for_the_weather() -> None:
    stormy, rainy = news(storm=[30]), news(rain=range(24, 48, 3))  # on Tuesday, the storm at six
    assert on(1, "hushan", news=stormy) is None
    assert on(2, "hushan", news=stormy) is not None
    wet = on(1, "hushan", news=rainy)
    assert wet is not None and wet.wet and wet.chosen
    assert on(1, "jinmianshan", news=rainy) is None  # rocks
    assert on(0, "hushan", news=news(), now=MONDAY.replace(hour=16)) is None  # too late


def test_a_day_that_the_forecast_reaches_only_in_part() -> None:
    """The real one ends at noon or at six on the fourth day."""

    def until(hour: int, storm: Collection[int] = ()) -> News:
        cut = {
            district: [slot for slot in slots if slot.end <= MONDAY.replace(hour=0) + timedelta(hours=hour)]
            for district, slots in forecast(storm=storm).items()
        }
        return replace(news(), forecast=cut)

    found = on(3, "hushan", news=until(72 + 12))
    assert found is not None and not found.window.known and len(found.window.rain) == 2
    assert on(3, "hushan", news=until(72 + 12, storm=[72 + 6])) is None  # what it says still counts
    assert draw.why_not(HIKES["hushan"], MONDAY, until(84, [78]), MONDAY.date() + timedelta(days=3)) == STORM
    assert on(2, "hushan", news=until(48 + 12)) is None  # but a day that it should reach must be known


def test_without_a_forecast_only_a_far_day_will_do() -> None:
    for blind in (replace(news(), forecast=None), replace(news(), alerts=None)):
        for ahead in range(5):
            assert (on(ahead, news=blind) is not None) == (ahead >= draw.DAYS)
            day = MONDAY.date() + timedelta(days=ahead)
            assert draw.unread(blind, MONDAY, day) == (ahead < draw.DAYS)
        assert draw.unread(blind, MONDAY)
    assert not draw.unread(news(), MONDAY)


def test_what_is_against_a_hike_on_the_chosen_day() -> None:
    def why(id: str, ahead: int, known: News, hour: int = 9, dry: bool = False) -> str:
        day = MONDAY.date() + timedelta(days=ahead)
        return draw.why_not(HIKES[id], MONDAY.replace(hour=hour), known, day, dry)

    assert why("hushan", 0, news(), hour=16) == DARK
    assert why("hushan", 1, news(storm=range(24, 48, 3))) == STORM
    assert why("jinmianshan", 1, news(rain=range(24, 48, 3))) == RAIN
    assert why("hushan", 1, news(rain=range(24, 48, 3)), dry=True) == RAIN  # no half day for that
    assert (
        why("hushan", 1, news(storm=[33]), dry=True) == STORM
    )  # it would do before nine, but the half day begins then
    wind = Alert("陸上強風特報", MONDAY, MONDAY + timedelta(days=2), TAIPEI_CITY)
    assert why("jinmianshan", 1, news((), (), wind)) == WARNING
    assert why("hushan", 1, replace(news(), forecast=None)) == draw.UNREAD
    assert why("hushan", 30, news(notices=(notice("虎山步道封閉", 1),))) == draw.NOTICED
    shut = news(closures=(closure("大香山步道封閉", until=10),))
    assert why("daxiangshan", 10, shut) == CLOSED
    assert on(10, "daxiangshan", news=shut) is None and on(11, "daxiangshan", news=shut) is not None


def test_the_nearest_hike_on_the_chosen_day() -> None:
    hikes, day = [HIKES[id] for id in ("jinmianshan", "hushan")], MONDAY.date() + timedelta(days=1)
    rainy = news(rain=range(24, 48, 3))
    found = draw.first_hike(hikes, MONDAY, rainy, day)
    assert found is not None and (found.hike.id, found.window.day) == ("hushan", day)
    assert draw.why_not(hikes[0], MONDAY, rainy, day) == RAIN
