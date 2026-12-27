import asyncio
import json
import threading
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from adventopia import outside
from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY
from adventopia.outside import (
    Closure,
    News,
    Outside,
    read_closures,
    read_forecast,
    read_notices,
    read_park,
    read_scenic,
    read_warnings,
)
from adventopia.when import TAIPEI, Alert, Slot

NOW = datetime.now(TAIPEI).replace(minute=0, second=0, microsecond=0)


def forecast(
    issued: datetime = NOW,
    *,
    place: tuple[str, str] = (TAIPEI_CITY, "北投區"),
    chances: tuple[str, ...] = ("20", "80"),
    sky: str = "多雲",
) -> bytes:
    """As the weather office writes it: opendata.cwa.gov.tw, F-D0047-061 for Taipei, and F-D0047-069 for New Taipei."""
    times = [(NOW + timedelta(hours=3 * i), NOW + timedelta(hours=3 * i + 3)) for i in range(len(chances))]
    slots = [{"StartTime": start.isoformat(), "EndTime": end.isoformat()} for start, end in times]
    rain = [
        {**slot, "ElementValue": {"ProbabilityOfPrecipitation": chance}}
        for slot, chance in zip(slots, chances, strict=True)
    ]
    weather = [{**slot, "ElementValue": {"Weather": sky, "WeatherCode": "04"}} for slot in slots]
    elements = [
        {"ElementName": "溫度", "Time": [{"DataTime": NOW.isoformat(), "ElementValue": {"Temperature": "17"}}]},
        {"ElementName": "3小時降雨機率", "Time": rain},
        {"ElementName": "天氣現象", "Time": weather},
    ]
    places = {"LocationsName": place[0], "Location": [{"LocationName": place[1], "WeatherElement": elements}]}
    data = {"DatasetInfo": {"IssueTime": issued.isoformat()}, "Locations": places}
    return json.dumps({"cwaopendata": {"Dataset": data}}).encode()


def warnings(taipei: Any, new_taipei: Any = None) -> bytes:
    """W-C0033-001: a place has null, one hazard, or a list of them."""
    other = {"info": {"phenomena": "豪雨", "significance": "特報"}, "validTime": {"startTime": NOW.isoformat()}}
    places = [
        {"locationName": "基隆市", "hazardConditions": {"hazards": other}},
        {"locationName": TAIPEI_CITY, "hazardConditions": taipei},
        {"locationName": NEW_TAIPEI, "hazardConditions": new_taipei},
    ]
    return json.dumps({"cwaopendata": {"dataset": {"location": places}}}).encode()


def hazard(name: str, **times: str) -> dict[str, Any]:
    return {"info": {"language": "zh-TW", "phenomena": name, "significance": "特報"}, "validTime": times}


def notices(*items: tuple[str, str, str]) -> bytes:
    """The city's feed, which has HTML in its descriptions."""
    found = "".join(
        f"<item><title>{title}</title><link>https://www.geo.gov.taipei/x?n=1&amp;s=2</link>"
        f"<description><![CDATA[{text}]]></description><pubDate>{posted}</pubDate></item>"
        for title, text, posted in items
    )
    return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>{found}</channel></rss>'.encode()


def scenic(*items: tuple[int, str, str, str]) -> bytes:
    """The scenic area's feed: a number, a title, HTML and a day."""
    link = "http://www.northguan-nsa.gov.tw/user/Article.aspx?Lang=1&amp;SNo="
    found = "".join(
        f"<item><title>{title}</title><link>{link}{number:08}</link><description><![CDATA[{text}]]></description>"
        f"<PubDate>{day}</PubDate></item>"
        for number, title, text, day in items
    )
    return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>{found}</channel></rss>'.encode()


def park(*items: tuple[int, str, str | None, datetime, datetime | None]) -> bytes:
    """The list behind the park's page: a number, a title, HTML, and from when until when the page shows it."""

    def utc(moment: datetime | None) -> str | None:
        return f"{moment.astimezone(UTC):%Y-%m-%dT%H:%M:%S.000Z}" if moment else None

    keys = ("id", "title", "content", "publish_up", "publish_down")
    rows = [(id, title, text, utc(up), utc(down)) for id, title, text, up, down in items]
    return json.dumps([{**dict(zip(keys, row, strict=True)), "is_top": 1} for row in rows]).encode()


def closures(article: str) -> bytes:
    """New Taipei's page, with its article."""
    head = "<!DOCTYPE html><html lang=zh-Hant><meta charset=utf-8><section class=mt-4><h1>步道封閉資訊</h1></section>"
    return f"{head}<section class=manual-script-blk>{article}</section><footer>【瑞芳區】</footer></html>".encode()


CLOSURES = "<p>【新店區】<br> 1.和美山步道部分路段暫時封閉。</p>"
NOTICE = ("象山步道部分封閉", "<p>攝手平臺段&nbsp;&nbsp;封閉</p>", "Thu, 24 Dec 2026 10:00:00 +0800")
LANDSLIDE = (4009016, "觀音山牛港稜支線步道發生土石崩落", "<p>目前已先行<br>封閉該路段</p>", "2026-05-15")


def test_the_forecast() -> None:
    middle = NOW + timedelta(hours=3)
    slots = (Slot(NOW, middle, 20, False), Slot(middle, middle + timedelta(hours=3), 80, False))
    beitou = "臺北市北投區"
    assert read_forecast(forecast()) == {beitou: slots}
    assert read_forecast(forecast(place=(NEW_TAIPEI, "新店區"))) == {"新北市新店區": slots}
    assert [slot.storm for slot in read_forecast(forecast(sky="午後短暫雷陣雨"))[beitou]] == [True, True]
    assert [slot.start for slot in read_forecast(forecast(chances=("-", "80")))[beitou]] == [middle]


def test_an_old_forecast_is_none() -> None:
    read_forecast(forecast(NOW - timedelta(hours=23)))
    with pytest.raises(ValueError, match="more than a day old"):
        read_forecast(forecast(NOW - timedelta(hours=25)))


def test_the_warnings_are_those_of_the_two_cities() -> None:
    start, end = NOW.isoformat(), (NOW + timedelta(hours=6)).isoformat()
    rain = Alert("大雨特報", NOW, NOW + timedelta(hours=6), TAIPEI_CITY)
    assert read_warnings(warnings(None)) == ()
    one = {"hazards": hazard("大雨", startTime=start, endTime=end)}
    assert read_warnings(warnings(one)) == (rain,)
    assert read_warnings(warnings(None, one)) == (replace(rain, city=NEW_TAIPEI),)
    assert read_warnings(warnings(one, one)) == (rain, replace(rain, city=NEW_TAIPEI))
    two = [hazard("大雨", startTime=start, endTime=end), hazard("濃霧", startTime=start)]
    fog = Alert("濃霧特報", NOW, NOW + timedelta(days=3), TAIPEI_CITY)
    assert read_warnings(warnings({"hazards": two})) == (rain, fog)
    with pytest.raises(ValueError, match="without its zone"):
        read_warnings(warnings({"hazards": hazard("大雨", startTime="2026-12-25 11:00:00")}))


def test_the_notices() -> None:
    old = ("&lt;公告&gt;", "天母古道", "Thu, 22 Oct 2026 14:00:00 +0800")
    first, second = read_notices(notices(old, NOTICE))
    assert (first.title, first.text) == ("象山步道部分封閉", "攝手平臺段 封閉")
    assert (first.link, first.date.isoformat()) == (
        "https://www.geo.gov.taipei/x?n=1&s=2",
        "2026-12-24T10:00:00+08:00",
    )
    assert (second.title, second.text) == ("<公告>", "天母古道")
    with pytest.raises(ValueError, match="no notices"):
        read_notices(notices())


def test_the_scenic_areas_notices_are_those_that_close_something() -> None:
    """As they were in 2026, shorter."""
    office = "交通部觀光署北海岸及觀音山國家風景區管理處"
    festival = (4009126, "2026觀音觀鷹", f"{office}邀您登硬漢嶺，走進福隆山步道", "2026-09-17")
    found = read_scenic(
        scenic(
            LANDSLIDE,
            festival,
            (4009203, "野柳地質公園燭台石景觀區公告", f"{office}因風強浪大暫時封閉", "2026-11-10"),
            (4009168, "颱風公告", "<p>北海岸及觀音山多處景點</p>預警性封閉", "2026-10-22"),
            (4009263, "雙灣自行車道路面優化工程", "自115年12月7日起施工", "2026-12-04"),
        )
    )
    assert [one.title for one in found] == [
        "雙灣自行車道路面優化工程",
        "野柳地質公園燭台石景觀區公告",
        "颱風公告",
        "觀音山牛港稜支線步道發生土石崩落",
    ]
    assert found[1].text == "交通部觀光署因風強浪大暫時封閉"  # so it doesn't name the hill
    assert found[2].text == "北海岸及觀音山多處景點 預警性封閉"
    assert found[3].link == "https://www.northguan-nsa.gov.tw/user/Article.aspx?Lang=1&SNo=04009016"
    assert found[3].date == datetime(2026, 5, 15, tzinfo=TAIPEI)
    assert read_scenic(scenic(festival)) == ()
    with pytest.raises(ValueError, match="no notices"):
        read_scenic(scenic())


def test_the_closed_trails() -> None:
    """As the page had them on 2026-12-27, shorter: it mixes line breaks with lists, and numbers some of its lines."""
    found = read_closures(
        closures(
            "<p>【平溪區】<br> 1.菁桐古道通往薯榔尖之步道支線發生崩塌，現已封閉並暫停開放。<br> 2.下列道路封閉：<br> "
            "(1)觀音巖寺往觀音巖公園路段。<br><div class=thumb style=padding-top:47.37%><img alt=告示></div>"
            "(2)孝子山登山口。請由【孝子山登山口停車場】(座標25.021297，"
            "<a href=https://maps.app.goo.gl/x>https://maps.app.goo.gl/x</a>)前往。<br> <br> "
            "【坪林區】<ol><li>金瓜寮魚蕨步道因0.3K處持續有落石發生，0-0.6K暫停開放至115年12月31日。"
            "<li>中坑步道便橋已修復完成。&nbsp; &nbsp;</ol><br> "
            "【三峽區、鶯歌區】<br> &nbsp; &nbsp; 1.孫龍步道封閉中"
        )
    )
    assert [(one.district, one.text, one.until, one.over) for one in found] == [
        ("新北市平溪區", "菁桐古道通往薯榔尖之步道支線發生崩塌，現已封閉並暫停開放。", None, False),
        ("新北市平溪區", "下列道路封閉：", None, False),
        ("新北市平溪區", "觀音巖寺往觀音巖公園路段。", None, False),
        (
            "新北市平溪區",
            "孝子山登山口。請由【孝子山登山口停車場】(座標25.021297， https://maps.app.goo.gl/x )前往。",
            None,
            False,
        ),
        (
            "新北市坪林區",
            "金瓜寮魚蕨步道因0.3K處持續有落石發生，0-0.6K暫停開放至115年12月31日。",
            date(2026, 12, 31),
            False,
        ),
        ("新北市坪林區", "中坑步道便橋已修復完成。", None, True),
        ("新北市三峽區", "孫龍步道封閉中", None, False),
        ("新北市鶯歌區", "孫龍步道封閉中", None, False),
    ]
    assert [one.district for one in read_closures(closures("<p>目前沒有封閉的步道。</p>"))] == [""]
    with pytest.raises(ValueError, match="though there always are some"):
        read_closures(closures("<p> </p>"))
    with pytest.raises(ValueError, match="another form"):
        read_closures(b"<!DOCTYPE html><title>404</title>")


@pytest.mark.parametrize(
    ("text", "until"),
    [
        ("於即日起至115年12月25日(五)暫時封閉管制", date(2026, 12, 25)),
        ("封閉期間為115年8月27日至10月9日", date(2026, 10, 9)),
        ("封閉期間為115年11月20日至1月15日", date(2027, 1, 15)),
        ("原公告封閉期間為115年9月15日至10月15日，封閉期間延長至115年11月15日", date(2026, 11, 15)),
        ("暫停開放至2027年3月1日", date(2027, 3, 1)),
        ("為配合「新北市115年至116年度觀光景點及登山步道修繕工程」封閉", None),
        ("5月14日起封閉整修", None),  # no end
        ("預計115年10月1日更新完成，部分路段封閉", None),  # nobody promises it
        ("5月14日至6月30日封閉", None),  # of which year?
        ("封閉至115年2月30日", None),
    ],
)
def test_until_when_a_trail_is_closed(text: str, until: date | None) -> None:
    (one,) = read_closures(closures(text))
    assert one.until == until and not one.over
    assert one.on(date(2026, 1, 1)) and one.on(until or date.max)
    assert until is None or not one.on(until + timedelta(days=1))


@pytest.mark.parametrize(
    ("text", "over"),
    [
        ("中坑步道入口便橋已修復完成。", True),
        ("和美山步道恢復開放", True),
        ("北勢溪古道封閉中，中正橋已修復完成。", False),
        ("部分木棧道更新中，預計10月1日更新完成", False),
        ("步道入口前方約20公尺處崩塌。", False),
    ],
)
def test_a_line_that_only_says_that_something_is_repaired_closes_nothing(text: str, over: bool) -> None:
    (one,) = read_closures(closures(text))
    assert one == Closure("", text, None, over) and one.on(NOW.date()) == (not over)


DAY = timedelta(days=1)
CLOSED = (4753, "龍鳳谷親水公園\u3000暫停開放", "<p>&nbsp;施工期間<br>全面封閉</p>", NOW - DAY, NOW + 60 * DAY)


def test_the_parks_notices_are_those_that_its_page_shows() -> None:
    early = NOW.replace(hour=0) - 20 * DAY  # which is still the day before in the park's list, in UTC
    first, second = read_park(
        park(
            (4744, "擎天崗", None, early, None),
            CLOSED,
            (4700, "taken down", "", NOW - 9 * DAY, NOW - DAY),
            (4754, "not up yet", "", NOW + DAY, None),
            (676, "too old", "", NOW - 200 * DAY, None),
        )
    )
    assert (first.title, first.text) == ("龍鳳谷親水公園 暫停開放", "施工期間 全面封閉")
    assert (first.link, first.date) == ("https://www.ymsnp.gov.tw/ch/titlelist/news/4753", NOW - DAY)
    assert (second.title, second.text, second.date.date()) == ("擎天崗", "", early.date())
    with pytest.raises(ValueError, match="no notices"):
        read_park(park())


class Sites(HTTPServer):
    """The addresses, on this PC. An empty body is an error, as from a site that is down."""

    def __init__(self) -> None:
        self.bodies = {
            outside.FORECASTS[0]: forecast(),
            outside.FORECASTS[1]: forecast(place=(NEW_TAIPEI, "新店區")),
            outside.WARNINGS: warnings(None),
            "/notices": notices(NOTICE),
            "/park": park(CLOSED),
            "/scenic": scenic(LANDSLIDE),
            "/closures": closures(CLOSURES),
        }
        self.asked: list[str] = []
        sites = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                sites.asked.append(self.path)
                body = sites.bodies[self.path]
                self.send_response(200 if body else 503)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None: ...

        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"


@pytest.fixture
def sites() -> Iterator[Sites]:
    with Sites() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


def read(sites: Sites, monkeypatch: pytest.MonkeyPatch, *minutes: float) -> list[News]:
    """What it knows at each of these times. In between, `sites.bodies` may change: see `then`."""
    clock = 0.0
    monkeypatch.setattr(outside, "monotonic", lambda: clock * 60)
    found = []

    async def go() -> None:
        nonlocal clock
        reader = Outside(sites.url, *(f"{sites.url}/{page}" for page in ("notices", "park", "scenic", "closures")))
        for minute in minutes:
            clock = minute
            if minute in then:
                sites.bodies.update(then[minute])
            found.append(await reader.news())
        await reader.close()

    asyncio.run(go())
    return found


then: dict[float, dict[str, bytes]] = {}


def test_it_reads_at_most_every_ten_minutes(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second, third = read(sites, monkeypatch, 0, 9.9, 10)
    assert first == second == third
    assert first.forecast and first.forecast.keys() == {"臺北市北投區", "新北市新店區"}
    assert first.alerts == () and first.notices and first.park and first.scenic and first.closures
    assert sorted(sites.asked) == sorted([*sites.bodies] * 2)


def test_what_it_read_counts_for_a_while_after_a_failure(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = {
        outside.FORECASTS[0]: b"",
        outside.FORECASTS[1]: b"{}",
        outside.WARNINGS: b"<html>",
        "/notices": b"{}",
        "/park": b"[{}]",
        "/scenic": b"<rss/>",
        "/closures": b"\xff",
    }
    assert broken.keys() == sites.bodies.keys()
    monkeypatch.setitem(then, 10, broken)
    news = read(sites, monkeypatch, 0, 10, 10.5, 39, 41)
    assert news[0] == news[1] == news[2] == news[3]
    assert news[4] == News(None, None, None, None, None, None)
    assert len(sites.asked) == 4 * len(broken)  # at 0, 10, 39 and 41 minutes: after a failure it waits for one


def test_nothing_at_first_and_later_everything(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    fine = dict(sites.bodies)
    sites.bodies = dict.fromkeys(fine, b"")
    monkeypatch.setitem(then, 2, fine)
    before, after = read(sites, monkeypatch, 0, 2)
    assert before == News(None, None, None, None, None, None)
    assert after.forecast and after.alerts == () and after.notices and after.park and after.closures


@pytest.mark.parametrize("city", [0, 1])
def test_without_the_forecast_for_one_city_the_other_still_has_its_own(
    sites: Sites, monkeypatch: pytest.MonkeyPatch, city: int
) -> None:
    (whole,) = read(sites, monkeypatch, 0)
    sites.bodies[outside.FORECASTS[city]] = b""
    (news,) = read(sites, monkeypatch, 0)
    assert whole.forecast and news.forecast
    assert whole.forecast.keys() - news.forecast.keys() == {("臺北市北投區", "新北市新店區")[city]}
    assert replace(news, forecast=whole.forecast) == whole


@pytest.mark.parametrize("failing", ["/notices", "/park", "/closures"])
@pytest.mark.parametrize("answer", [b"", "<!DOCTYPE html><title>系統維護中</title>".encode()])  # the park's, with 200
def test_one_that_fails_does_not_break_the_others(
    sites: Sites, monkeypatch: pytest.MonkeyPatch, failing: str, answer: bytes
) -> None:
    (whole,) = read(sites, monkeypatch, 0)
    sites.bodies[failing] = answer
    (news,) = read(sites, monkeypatch, 0)
    assert news == replace(whole, **{failing.removeprefix("/"): None})
