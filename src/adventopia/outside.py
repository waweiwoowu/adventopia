"""What the bot reads elsewhere, for its hikes only: the weather office's forecast and warnings, and the notices of the
city and of Yangmingshan National Park about their trails. All four are public, and cost nothing."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from re import sub
from time import monotonic
from typing import Any
from xml.etree import ElementTree

import httpx

from adventopia.when import TAIPEI, Alert, Forecast, Slot

log = logging.getLogger(__name__)

WEATHER = "https://cwaopendata.s3.ap-northeast-1.amazonaws.com"
FORECAST = "/Forecast/F-D0047-061.json"  # Taipei's districts: four days, in slots of three hours, new every six hours
WARNINGS = "/Warning/W-C0033-001.json"  # those in force, by city and county
NOTICES = "https://www.geo.gov.taipei/OpenData.aspx?SN=00B152082FDB7BBE"  # the city's five newest
PARK_NOTICES = "https://www.ymsnp.gov.tw/ch/titlelist/news"  # the park's page for people, with one below it for each
PARK = "https://www.ymsnp.gov.tw/sites/www.ymsnp.gov.tw/ch/main/news/list.json"  # what that page reads: all since 2020

FRESH, RETRY, KEPT = 10 * 60, 60, 40 * 60  # seconds until it reads again, after a failure, and that an answer counts
PATIENCE = 15  # seconds, since somebody waits
OLD = timedelta(hours=24)  # a forecast that nobody has renewed since
TYPHOON = timedelta(days=3)  # a warning without an end
RECENT = timedelta(days=183)  # the park's notices from before then say nothing about today


@dataclass(frozen=True)
class Notice:
    title: str
    text: str
    link: str
    date: datetime


@dataclass(frozen=True)
class News:
    """What is known now. None for what can't be read."""

    forecast: Forecast | None
    alerts: tuple[Alert, ...] | None
    notices: tuple[Notice, ...] | None  # the city's
    park: tuple[Notice, ...] | None  # the national park's


def read_forecast(body: bytes) -> Forecast:
    data = json.loads(body)["cwaopendata"]["Dataset"]
    if datetime.now(TAIPEI) - _time(data["DatasetInfo"]["IssueTime"]) > OLD:
        raise ValueError("the forecast is more than a day old")
    districts = {}
    for district in data["Locations"]["Location"]:
        said = {element["ElementName"]: element["Time"] for element in district["WeatherElement"]}
        weather = {part["StartTime"]: part["ElementValue"]["Weather"] for part in said["天氣現象"]}
        slots = []
        for part in said["3小時降雨機率"]:
            chance = part["ElementValue"]["ProbabilityOfPrecipitation"]
            if chance.isdigit():  # a slot without one is left out, and so unknown
                storm = "雷" in weather[part["StartTime"]]
                slots.append(Slot(_time(part["StartTime"]), _time(part["EndTime"]), int(chance), storm))
        districts[district["LocationName"]] = tuple(slots)
    return districts


def read_warnings(body: bytes) -> tuple[Alert, ...]:
    """Taipei's."""
    places = json.loads(body)["cwaopendata"]["dataset"]["location"]
    city = {place["locationName"]: place["hazardConditions"] for place in places}["臺北市"]
    hazards = city["hazards"] if city else []
    alerts = []
    for hazard in hazards if isinstance(hazards, list) else [hazards]:
        start, end = _time(hazard["validTime"]["startTime"]), hazard["validTime"].get("endTime")
        name = hazard["info"]["phenomena"] + hazard["info"]["significance"]
        alerts.append(Alert(name, start, _time(end) if end else start + TYPHOON))
    return tuple(alerts)


def read_notices(body: bytes) -> tuple[Notice, ...]:
    """The city's, the newest first."""

    def text(item: Any, tag: str) -> str:
        return _plain(unescape(item.findtext(tag)))

    notices = [
        Notice(text(item, "title"), text(item, "description"), text(item, "link"), _posted(item.findtext("pubDate")))
        for item in ElementTree.fromstring(body).iter("item")
    ]
    if not notices:
        raise ValueError("no notices, though there always are some")
    return _newest_first(notices)


def read_park(body: bytes) -> tuple[Notice, ...]:
    """The national park's of the last half year, the newest first. The list still has those that the park took down,
    and it may have some that aren't up yet. The park's page hides both by their dates, and so does this."""
    if not (rows := json.loads(body)):
        raise ValueError("no notices, though there always are some")
    now, notices = datetime.now(TAIPEI), []
    for row in rows:
        up, down = _time(row["publish_up"]), row["publish_down"]
        if now - RECENT < up <= now and (down is None or now <= _time(down)):
            title, text, link = _plain(row["title"]), _plain(row["content"] or ""), f"{PARK_NOTICES}/{int(row['id'])}"
            notices.append(Notice(title, text, link, up.astimezone(TAIPEI)))
    return _newest_first(notices)


def _plain(html: str) -> str:
    return " ".join(unescape(sub(r"<[/!a-zA-Z][^>]*>", " ", html)).split())


def _newest_first(notices: list[Notice]) -> tuple[Notice, ...]:
    return tuple(sorted(notices, key=lambda notice: notice.date, reverse=True))


def _time(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError(f"a time without its zone: {text}")
    return moment


def _posted(text: str | None) -> datetime:
    return parsedate_to_datetime(text or "")


# No answer, an error, or not what these four have always said.
UNREADABLE = (httpx.HTTPError, TimeoutError, ElementTree.ParseError, ValueError, LookupError, TypeError, AttributeError)


class _Source[T]:
    """One address. It's read when somebody asks, and at most every ten minutes. If that fails, what it said before
    still counts for half an hour."""

    def __init__(self, url: str, read: Callable[[bytes], T]) -> None:
        self._url, self._read = url, read
        self._said: T | None = None
        self._until = self._next = -float("inf")

    async def now(self, client: httpx.AsyncClient) -> T | None:
        if monotonic() >= self._next:
            try:
                async with asyncio.timeout(PATIENCE):
                    answer = await client.get(self._url)
                self._said = self._read(answer.raise_for_status().content)
                self._until, self._next = monotonic() + KEPT, monotonic() + FRESH
            except UNREADABLE as error:
                log.warning("Can't read %s: %r", self._url, error)
                self._next = monotonic() + RETRY
        return self._said if monotonic() < self._until else None


class Outside:
    def __init__(self, weather: str = WEATHER, notices: str = NOTICES, park: str = PARK) -> None:
        self._client = httpx.AsyncClient(timeout=10, follow_redirects=True)
        self._forecast = _Source(weather + FORECAST, read_forecast)
        self._warnings = _Source(weather + WARNINGS, read_warnings)
        self._notices = _Source(notices, read_notices)
        self._park = _Source(park, read_park)

    async def news(self) -> News:
        client = self._client
        return News(
            *await asyncio.gather(
                self._forecast.now(client),
                self._warnings.now(client),
                self._notices.now(client),
                self._park.now(client),
            )
        )

    async def close(self) -> None:
        await self._client.aclose()
