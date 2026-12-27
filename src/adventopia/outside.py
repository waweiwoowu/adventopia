"""What the bot reads elsewhere, for its hikes only: the weather office's forecasts and warnings, the notices of Taipei,
of Yangmingshan National Park and of the scenic area around 觀音山, and New Taipei's list of closed trails. All of it is
public, and costs nothing."""

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from time import monotonic
from typing import Any
from xml.etree import ElementTree

import httpx

from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY
from adventopia.when import TAIPEI, Alert, Forecast, Slot

log = logging.getLogger(__name__)

WEATHER = "https://cwaopendata.s3.ap-northeast-1.amazonaws.com"
# The districts of Taipei, and of New Taipei: four days, in slots of three hours, new every six hours.
FORECASTS = ("/Forecast/F-D0047-061.json", "/Forecast/F-D0047-069.json")
WARNINGS = "/Warning/W-C0033-001.json"  # those in force, by city and county
NOTICES = "https://www.geo.gov.taipei/OpenData.aspx?SN=00B152082FDB7BBE"  # Taipei's five newest
PARK_NOTICES = "https://www.ymsnp.gov.tw/ch/titlelist/news"  # the park's page for people, with one below it for each
PARK = "https://www.ymsnp.gov.tw/sites/www.ymsnp.gov.tw/ch/main/news/list.json"  # what that page reads: all since 2020
# The page for people of the scenic area around 觀音山, and its feed, which has the twenty newest.
SCENIC_NOTICES = "https://www.northguan-nsa.gov.tw/user/article.aspx?Lang=1&SNo=03000118"
SCENIC = "https://www.northguan-nsa.gov.tw/user/xmlRss.aspx?Lang=1&SNo=03000118"
CLOSURES = "https://newtaipei.travel/zh-tw/news/detail/1480"  # New Taipei's list, a page for people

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
class Closure:
    """A line of New Taipei's list of closed trails. Some stay on it long after the trail is open again."""

    district: str  # with its city; empty if it doesn't say
    text: str
    until: date | None  # the last day; None if it doesn't say one
    over: bool = False  # it only says that something is repaired

    def on(self, day: date) -> bool:
        return not self.over and (self.until is None or day <= self.until)


@dataclass(frozen=True)
class News:
    """What is known now. None for what can't be read, and no districts of a city whose forecast can't be."""

    forecast: Forecast | None
    alerts: tuple[Alert, ...] | None
    notices: tuple[Notice, ...] | None  # Taipei's
    park: tuple[Notice, ...] | None  # the national park's
    scenic: tuple[Notice, ...] | None  # the scenic area's that say that something is closed
    closures: tuple[Closure, ...] | None  # New Taipei's


def read_forecast(body: bytes) -> Forecast:
    data = json.loads(body)["cwaopendata"]["Dataset"]
    if datetime.now(TAIPEI) - _time(data["DatasetInfo"]["IssueTime"]) > OLD:
        raise ValueError("the forecast is more than a day old")
    city, districts = data["Locations"]["LocationsName"], {}
    for district in data["Locations"]["Location"]:
        said = {element["ElementName"]: element["Time"] for element in district["WeatherElement"]}
        weather = {part["StartTime"]: part["ElementValue"]["Weather"] for part in said["天氣現象"]}
        slots = []
        for part in said["3小時降雨機率"]:
            chance = part["ElementValue"]["ProbabilityOfPrecipitation"]
            if chance.isdigit():  # a slot without one is left out, and so unknown
                storm = "雷" in weather[part["StartTime"]]
                slots.append(Slot(_time(part["StartTime"]), _time(part["EndTime"]), int(chance), storm))
        districts[city + district["LocationName"]] = tuple(slots)
    return districts


def read_warnings(body: bytes) -> tuple[Alert, ...]:
    """Both cities'."""
    places = json.loads(body)["cwaopendata"]["dataset"]["location"]
    said = {place["locationName"]: place["hazardConditions"] for place in places}
    alerts = []
    for city in (TAIPEI_CITY, NEW_TAIPEI):
        hazards = said[city]["hazards"] if said[city] else []
        for hazard in hazards if isinstance(hazards, list) else [hazards]:
            start, end = _time(hazard["validTime"]["startTime"]), hazard["validTime"].get("endTime")
            name = hazard["info"]["phenomena"] + hazard["info"]["significance"]
            alerts.append(Alert(name, start, _time(end) if end else start + TYPHOON, city))
    return tuple(alerts)


def read_notices(body: bytes) -> tuple[Notice, ...]:
    """Taipei's, the newest first."""
    return _feed(body, "pubDate", parsedate_to_datetime)


def read_scenic(body: bytes) -> tuple[Notice, ...]:
    """The scenic area's that say that something is closed, the newest first. Most of the others are about festivals and
    prizes, and those name its trails as well. The office's own name is left out, since the hill is in it."""

    def posted(day: str) -> datetime:
        return datetime.fromisoformat(day).replace(tzinfo=TAIPEI)

    notices = _feed(body.replace("北海岸及觀音山國家風景區管理處".encode(), b""), "PubDate", posted)
    return tuple(notice for notice in notices if TROUBLE.search(notice.title + notice.text))


def _feed(body: bytes, tag: str, read: Callable[[str], datetime]) -> tuple[Notice, ...]:
    """The notices in an RSS feed, the newest first. Their dates are in `tag`."""

    def text(item: Any, tag: str) -> str:
        return _plain(unescape(item.findtext(tag)))

    notices = [
        Notice(
            text(item, "title"),
            text(item, "description"),
            text(item, "link").replace("http://", "https://"),
            read(text(item, tag)),
        )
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


ARTICLE = re.compile(r"<section[^>]*manual-script-blk[^>]*>(.*?)</section>", re.DOTALL)
LINE_ENDS = re.compile(r"<(?:br|/?(?:p|div|li|ol|ul))\b[^>]*>")
DISTRICTS = re.compile(r"【([^】]*區)】")  # above the lines of a district, or of a few
NUMBER = re.compile(r"^\s*(?:\d+\.(?!\d)|[(（]\d+[)）])")  # a line's own, but not the 0.3 of a kilometre
DAY = re.compile(r"(至?)\s*(?:(\d{3,4})年)?(\d{1,2})月(\d{1,2})日")
REPAIRED = re.compile("已[^，。]*(?:完成|完工|恢復|開放)|恢復開放|重新開放")
SHUT = re.compile("封閉|關閉|暫停|暫不|停止|禁止")
TROUBLE = re.compile(f"{SHUT.pattern}|不開放|無法通行|施工|崩|坍|落石")  # what may close a trail, in a notice


def read_closures(body: bytes) -> tuple[Closure, ...]:
    """New Taipei's, in the order of the page: the districts, each with its trails below it."""
    if (article := ARTICLE.search(body.decode())) is None:
        raise ValueError("the page has another form")
    districts, closures = [""], []
    for line in map(_plain, LINE_ENDS.split(article[1])):
        if (above := DISTRICTS.match(line)) is not None:
            districts, line = [NEW_TAIPEI + name for name in re.findall(r"\w+區", above[1])], line[above.end() :]
        if text := NUMBER.sub("", line).strip():
            over = REPAIRED.search(text) is not None and SHUT.search(text) is None
            closures += [Closure(district, text, _last_day(text), over) for district in districts]
    if not closures:
        raise ValueError("no closed trails, though there always are some")
    return tuple(closures)


def _last_day(text: str) -> date | None:
    """The last one that comes after 至. One without a year is in that of the day before it in the text, or in the next:
    「115年8月27日至10月9日」."""
    days: list[date] = []
    year, before = 0, (0, 0)
    for to, said, month, day in DAY.findall(text):
        this = int(month), int(day)
        if said:
            year = int(said) + (1911 if len(said) == 3 else 0)  # of the Republic, or as the world counts
        elif year and this < before:
            year += 1
        before = this
        if to and year:
            try:
                days.append(date(year, *this))
            except ValueError:  # there is no such day
                return None
    return max(days, default=None)


def _plain(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[/!a-zA-Z][^>]*>", " ", html)).split())


def _newest_first(notices: list[Notice]) -> tuple[Notice, ...]:
    return tuple(sorted(notices, key=lambda notice: notice.date, reverse=True))


def _time(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError(f"a time without its zone: {text}")
    return moment


# No answer, an error, or not what they have always said.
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
    def __init__(
        self,
        weather: str = WEATHER,
        notices: str = NOTICES,
        park: str = PARK,
        scenic: str = SCENIC,
        closures: str = CLOSURES,
    ) -> None:
        self._client = httpx.AsyncClient(timeout=10, follow_redirects=True)
        self._forecasts = [_Source(weather + forecast, read_forecast) for forecast in FORECASTS]
        self._warnings = _Source(weather + WARNINGS, read_warnings)
        self._notices = _Source(notices, read_notices)
        self._park = _Source(park, read_park)
        self._scenic = _Source(scenic, read_scenic)
        self._closures = _Source(closures, read_closures)

    async def news(self) -> News:
        client = self._client
        forecasts, alerts, notices, park, scenic, closures = await asyncio.gather(
            asyncio.gather(*(forecast.now(client) for forecast in self._forecasts)),
            self._warnings.now(client),
            self._notices.now(client),
            self._park.now(client),
            self._scenic.now(client),
            self._closures.now(client),
        )
        districts = {district: slots for forecast in forecasts if forecast for district, slots in forecast.items()}
        return News(districts or None, alerts, notices, park, scenic, closures)

    async def close(self) -> None:
        await self._client.aclose()
