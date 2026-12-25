from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from adventopia import draw
from adventopia.draw import CLOSED, Outing
from adventopia.hikes import load as load_hikes
from adventopia.outside import News, Notice
from adventopia.places import Place, load
from adventopia.when import DARK, RAIN, STORM, WARNING, Alert
from tests.weather import MONDAY, forecast

STATIONS = load().stations
HIKES = load_hikes().hikes
OPEN = {hike.id for hike in HIKES.values() if not hike.closed}
ROCKY = {hike.id for hike in HIKES.values() if hike.note}


def test_a_draw_is_never_one_of_the_recent_stations() -> None:
    recent = list(STATIONS)[: draw.REMEMBERED]
    assert stations(recent) == STATIONS.keys() - set(recent)


def stations(
    recent: Sequence[str] = (), never: Collection[str] = (), without: Collection[str] = (), times: int = 2000
) -> set[str]:
    """The keys of what may come up."""
    drawn = [draw.station(STATIONS.values(), recent, never, without) for _ in range(times)]
    return {station.key for station in drawn if station}


def test_what_a_chat_excludes_does_not_come_up() -> None:
    never = list(STATIONS)[10:20]
    assert stations(never=never) == STATIONS.keys() - set(never)
    great = {place.id for station in STATIONS.values() for place, _ in station.walks if place.stars == 3}
    left = stations(without=great)
    assert left and left < STATIONS.keys()
    for station in STATIONS.values():  # two good places are left, or it isn't worth a trip any more
        good = sum(place.id not in great for place, _ in station.walks)
        assert (station.key in left) == (good >= 2) == draw.worth_a_trip(station, great), station.name


def test_every_station_is_worth_a_trip_by_the_same_rule_as_in_the_build() -> None:
    assert all(draw.worth_a_trip(station) for station in STATIONS.values())


def test_when_only_recent_stations_are_left_the_oldest_comes_and_then_none() -> None:
    first, second, *others = STATIONS
    assert stations([first, second], others, times=50) == {second}
    assert stations([first], others, times=50) == {second}
    assert draw.station(STATIONS.values(), [first], list(STATIONS)) is None


def test_the_pages_leave_out_what_the_chat_excludes_and_the_others_stay() -> None:
    for station in STATIONS.values():
        for seed in range(5):
            for number in range(draw.pages(station)):
                before = draw.page(station, seed, number)
                for gone, _ in before:
                    after = draw.page(station, seed, number, {gone.id})
                    earlier = [walk for n in range(number) for walk in draw.page(station, seed, n)]
                    assert earlier == [walk for n in range(number) for walk in draw.page(station, seed, n, {gone.id})]
                    if number < draw.pages(station, {gone.id}):
                        assert gone not in [place for place, _ in after]
                        assert len(after) == draw.SHOWN or number == draw.pages(station, {gone.id}) - 1
        everything = {place.id for place, _ in station.walks}
        assert draw.page(station, 1, 0, everything) == [] and draw.pages(station, everything) == 0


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
) -> News:
    return News(forecast(rain, storm), alerts, notices, park)


def notice(text: str, days_ago: float) -> Notice:
    return Notice("公告", text, "https://www.geo.gov.taipei/", MONDAY - timedelta(days=days_ago))


def outings(news: News, recent: Collection[str] = (), now: datetime = MONDAY, times: int = 300) -> dict[str, Outing]:
    """What may come up, by the hike's id."""
    drawn = [draw.hike(HIKES.values(), list(recent), now, news) for _ in range(times)]
    return {outing.hike.id: outing for outing in drawn if outing}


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
    typhoon = Alert("陸上颱風警報", MONDAY - timedelta(hours=9), MONDAY + timedelta(days=3))
    assert outings(news((), (), typhoon)) == outings(news(storm=range(0, 96, 3))) == {}
    known = news()
    assert outings(replace(known, forecast=None)) == outings(replace(known, alerts=None)) == {}


def test_a_warning_that_does_not_rule_it_out_is_told() -> None:
    wind = Alert("陸上強風特報", MONDAY, MONDAY + timedelta(days=1))
    later = Alert("濃霧特報", MONDAY + timedelta(days=2), MONDAY + timedelta(days=3))
    found = outings(news((), (), wind, later))
    assert found.keys() == OPEN - ROCKY and {outing.alerts for outing in found.values()} == {(wind,)}
    found = outings(news((), (), wind), OPEN - ROCKY)
    assert found.keys() == ROCKY  # none of them today or tomorrow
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


def test_a_long_closure_ends() -> None:
    hill = replace(HIKES["hushan"], closed=MONDAY.date())
    outing = draw.hike([hill], [], MONDAY, news())
    assert outing is not None and outing.skipped == (CLOSED,)
    assert draw.hike([replace(hill, closed=MONDAY.date() + timedelta(days=2))], [], MONDAY, news()) is None
