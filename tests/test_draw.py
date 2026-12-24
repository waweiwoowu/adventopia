from collections import Counter

from random_taiwalk import draw
from random_taiwalk.places import Place, load

STATIONS = load().stations


def test_a_draw_is_never_one_of_the_recent_stations() -> None:
    recent = list(STATIONS)[: draw.REMEMBERED]
    drawn = {draw.station(STATIONS.values(), recent).key for _ in range(2000)}
    assert drawn == STATIONS.keys() - set(recent)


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
