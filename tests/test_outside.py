import asyncio
import json
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from random_taiwalk import outside
from random_taiwalk.outside import News, Outside, read_forecast, read_notices, read_warnings
from random_taiwalk.when import TAIPEI, Alert, Slot

NOW = datetime.now(TAIPEI).replace(minute=0, second=0, microsecond=0)


def forecast(issued: datetime = NOW, *, chances: tuple[str, ...] = ("20", "80"), sky: str = "多雲") -> bytes:
    """As the weather office writes it: opendata.cwa.gov.tw, F-D0047-061."""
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
    places = {"LocationsName": "臺北市", "Location": [{"LocationName": "北投區", "WeatherElement": elements}]}
    data = {"DatasetInfo": {"IssueTime": issued.isoformat()}, "Locations": places}
    return json.dumps({"cwaopendata": {"Dataset": data}}).encode()


def warnings(taipei: Any) -> bytes:
    """W-C0033-001: a place has null, one hazard, or a list of them."""
    other = {"info": {"phenomena": "豪雨", "significance": "特報"}, "validTime": {"startTime": NOW.isoformat()}}
    places = [
        {"locationName": "基隆市", "hazardConditions": {"hazards": other}},
        {"locationName": "臺北市", "hazardConditions": taipei},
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


NOTICE = ("象山步道部分封閉", "<p>攝手平臺段&nbsp;&nbsp;封閉</p>", "Thu, 24 Dec 2026 10:00:00 +0800")


def test_the_forecast() -> None:
    middle = NOW + timedelta(hours=3)
    slots = (Slot(NOW, middle, 20, False), Slot(middle, middle + timedelta(hours=3), 80, False))
    assert read_forecast(forecast()) == {"北投區": slots}
    assert [slot.storm for slot in read_forecast(forecast(sky="午後短暫雷陣雨"))["北投區"]] == [True, True]
    assert [slot.start for slot in read_forecast(forecast(chances=("-", "80")))["北投區"]] == [middle]


def test_an_old_forecast_is_none() -> None:
    read_forecast(forecast(NOW - timedelta(hours=23)))
    with pytest.raises(ValueError, match="more than a day old"):
        read_forecast(forecast(NOW - timedelta(hours=25)))


def test_the_warnings_are_taipeis() -> None:
    start, end = NOW.isoformat(), (NOW + timedelta(hours=6)).isoformat()
    rain = Alert("大雨特報", NOW, NOW + timedelta(hours=6))
    assert read_warnings(warnings(None)) == ()
    assert read_warnings(warnings({"hazards": hazard("大雨", startTime=start, endTime=end)})) == (rain,)
    two = [hazard("大雨", startTime=start, endTime=end), hazard("濃霧", startTime=start)]
    assert read_warnings(warnings({"hazards": two})) == (rain, Alert("濃霧特報", NOW, NOW + timedelta(days=3)))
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


class Sites(HTTPServer):
    """The three addresses, on this PC. An empty body is an error, as from a site that is down."""

    def __init__(self) -> None:
        self.bodies = {outside.FORECAST: forecast(), outside.WARNINGS: warnings(None), "/notices": notices(NOTICE)}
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
        reader = Outside(sites.url, f"{sites.url}/notices")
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
    assert first.forecast and first.alerts == () and first.notices
    assert sorted(sites.asked) == sorted([outside.FORECAST, outside.WARNINGS, "/notices"] * 2)


def test_what_it_read_counts_for_a_while_after_a_failure(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(then, 10, {outside.FORECAST: b"", outside.WARNINGS: b"<html>", "/notices": b"{}"})
    news = read(sites, monkeypatch, 0, 10, 10.5, 39, 41)
    assert news[0] == news[1] == news[2] == news[3]
    assert news[4] == News(None, None, None)
    assert len(sites.asked) == 3 * 4  # at 0, 10, 39 and 41 minutes: after a failure it waits for one


def test_nothing_at_first_and_later_everything(sites: Sites, monkeypatch: pytest.MonkeyPatch) -> None:
    fine = dict(sites.bodies)
    sites.bodies = dict.fromkeys(fine, b"")
    monkeypatch.setitem(then, 2, fine)
    before, after = read(sites, monkeypatch, 0, 2)
    assert before == News(None, None, None)
    assert after.forecast and after.alerts == () and after.notices
