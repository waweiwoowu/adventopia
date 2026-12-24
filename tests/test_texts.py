import logging
from urllib.parse import parse_qs, urlsplit

import pytest

from random_taiwalk import texts
from random_taiwalk.__main__ import Discreet, allowed_chats
from random_taiwalk.places import Place, Station, load

MARKET = Place("1", "士林夜市", "Shilin Night Market", "night market", 3, "臺北市士林區")
CAFE = Place("2", "A&B <咖啡>", 'A&B "Café"', "house", 2, "臺北市士林區")
JIANTAN = Station("劍潭", "Jiantan", ("R15",), ((MARKET, 5), (CAFE, 15)))


def test_a_draw_in_chinese() -> None:
    lines = texts.station(JIANTAN, list(JIANTAN.walks), "zh").splitlines()
    assert lines[:3] == ["🚇 <b>劍潭</b>", "🔴 淡水信義線 R15", ""]
    assert lines[3].startswith("🌙 <a href=") and lines[3].endswith(">士林夜市</a> · 走路約 5 分鐘")
    assert lines[4].startswith("<a href=") and lines[4].endswith(">A&amp;B &lt;咖啡&gt;</a> · 走路約 15 分鐘")
    assert lines[5:] == ["", "<i>營業時間沒有查，出發前請看 Google 地圖。</i>"]


def test_a_draw_in_english_has_the_chinese_names_too() -> None:
    lines = texts.station(JIANTAN, list(JIANTAN.walks), "en").splitlines()
    assert lines[:2] == ["🚇 <b>Jiantan 劍潭</b>", "🔴 Tamsui-Xinyi Line R15"]
    assert lines[3].endswith(">Shilin Night Market 士林夜市</a> · 5 min walk")


def query(link: str) -> str:
    url = urlsplit(link)
    assert (url.netloc, url.path) == ("www.google.com", "/maps/search/")
    given = parse_qs(url.query)
    assert given["api"] == ["1"]
    return given["query"][0]


@pytest.mark.parametrize(
    ("station", "language", "words"),
    [
        ("淡水", "zh", "美食 捷運淡水站"),
        ("台北車站", "en", "restaurants 捷運台北車站"),  # also on the Airport MRT
        ("林口", "zh", "美食 機場捷運林口站"),
        ("淡水漁人碼頭", "zh", "美食 淡海輕軌淡水漁人碼頭站"),
    ],
)
def test_food_is_looked_for_around_the_station(station: str, language: str, words: str) -> None:
    found = next(one for one in load().stations.values() if one.name == station)
    assert query(texts.food(found, language)) == words


def test_a_place_is_looked_for_in_its_district() -> None:
    assert query(texts.on_the_map(MARKET)) == "士林夜市 臺北市士林區"


@pytest.mark.parametrize(
    ("code", "language"), [("zh-hant", "zh"), ("zh", "zh"), (None, "zh"), ("en", "en"), ("ja", "en")]
)
def test_the_language_is_at_first_that_of_the_persons_telegram(code: str | None, language: str) -> None:
    assert texts.language(code) == language


def test_the_list_of_chats() -> None:
    assert allowed_chats(" 1001, -1002,\n1003 ") == {1001, -1002, 1003}
    assert allowed_chats("  ") == frozenset()
    with pytest.raises(SystemExit, match="@anna is not a chat's id"):
        allowed_chats("1001 @anna")


def test_the_token_never_gets_into_the_log() -> None:
    line = logging.LogRecord("x", logging.INFO, "", 0, "POST https://api.telegram.org/bot%s/getMe", ("1:secret",), None)
    assert Discreet("1:secret").format(line).endswith("POST https://api.telegram.org/bot<token>/getMe")
