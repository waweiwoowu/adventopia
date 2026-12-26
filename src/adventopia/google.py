"""What Google Maps knows, for the half days only: when a place is open, and where to eat near it. Google gets the names
and points of the places in places.json, and nothing about who asks. What it says goes into the message and is kept
nowhere, as its terms ask."""

import asyncio
import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Any

import httpx

from adventopia.hikes import Point
from adventopia.outside import UNREADABLE
from adventopia.places import Place
from adventopia.when import TAIPEI

log = logging.getLogger(__name__)

API = "https://places.googleapis.com"
# Google bills a request by the dearest field in it. Hours are "Enterprise", free 1,000 times a month for each of the
# two searches: developers.google.com/maps/billing-and-pricing/pricing. The bot stops at that for both together.
FREE = 1000
FIELDS = ("displayName", "businessStatus", "currentOpeningHours")
MORE = ("primaryType", "primaryTypeDisplayName", "googleMapsUri")

PATIENCE = 8  # seconds, since somebody waits
AROUND = 300  # metres from our point to Google's: a street or a park is large
NEAR = 500  # metres from the last place to the meal
ALIKE = 0.6  # how much of two names must be the same, or Google found something else there

type Hours = tuple[tuple[datetime, datetime], ...]  # from when until when, in the next seven days; () if never


class Silent(Exception):
    """Google gave no answer, or not one that this can read; or the free requests are used up."""


@dataclass(frozen=True)
class Restaurant:
    name: str
    kind: str
    kind_english: str
    link: str
    hours: Hours | None  # None if Google doesn't know


class Google:
    def __init__(self, key: str, may_ask: Callable[[], bool], api: str = API) -> None:
        self._key, self._may_ask, self._api = key, may_ask, api
        self._client = httpx.AsyncClient(timeout=PATIENCE)

    async def hours(self, place: Place) -> Hours | None:
        """When it's open. None if Google doesn't know, or doesn't know the place."""
        (south, west), (north, east) = _corners(place.at, AROUND)
        low, high = {"latitude": south, "longitude": west}, {"latitude": north, "longitude": east}
        where = {"rectangle": {"low": low, "high": high}}
        question = {"textQuery": place.name, "pageSize": 5, "locationRestriction": where}
        for found in await self._ask("searchText", FIELDS, question):
            if alike(place.name, found["displayName"]["text"]):
                return read_hours(found)
        return None

    async def restaurants(self, at: Point) -> tuple[Restaurant, ...]:
        """Up to twenty near a point, those that most people go to."""
        circle = {"center": {"latitude": at[0], "longitude": at[1]}, "radius": NEAR}
        question = {"includedPrimaryTypes": ["restaurant"], "locationRestriction": {"circle": circle}}
        return tuple(
            Restaurant(
                name=found["displayName"]["text"],
                kind=found.get("primaryTypeDisplayName", {}).get("text", "餐廳"),
                kind_english=found.get("primaryType", "restaurant").replace("_", " "),
                link=found["googleMapsUri"],
                hours=read_hours(found),
            )
            for found in await self._ask("searchNearby", FIELDS + MORE, question)
        )

    async def _ask(self, search: str, fields: tuple[str, ...], question: dict[str, Any]) -> list[dict[str, Any]]:
        """The places it found. The names are always in Chinese, which is what the signs say."""
        if not self._may_ask():
            log.warning("Google isn't asked: this month's %s free requests are used up", FREE)
            raise Silent
        headers = {"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": ",".join(f"places.{field}" for field in fields)}
        body = {**question, "languageCode": "zh-TW", "regionCode": "TW"}
        try:
            async with asyncio.timeout(PATIENCE):
                answer = await self._client.post(f"{self._api}/v1/places:{search}", json=body, headers=headers)
            if answer.is_error:  # its own words say what is wrong with the key, for example
                raise ValueError(f"{answer.status_code}: {answer.text[:500]}")
            found: list[dict[str, Any]] = answer.json().get("places", [])
            for place in found:  # so that what can't be read shows here
                read_hours(place)
                assert isinstance(place["displayName"]["text"], str)
                assert "googleMapsUri" not in fields or place["googleMapsUri"].startswith("https://")
            return found
        except (*UNREADABLE, AssertionError) as error:
            log.warning("Can't read Google's %s: %r", search, error)
            raise Silent from error

    async def close(self) -> None:
        await self._client.aclose()


def read_hours(place: dict[str, Any]) -> Hours | None:
    """When a place in Google's answer is open."""
    if place.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":  # closed for now or for good, or not open yet
        return ()
    if (said := place.get("currentOpeningHours")) is None:
        return None

    def at(point: dict[str, Any]) -> datetime:
        day = point["date"]
        return datetime(
            day["year"], day["month"], day["day"], point.get("hour", 0), point.get("minute", 0), tzinfo=TAIPEI
        )

    return tuple(
        (opens := at(period["open"]), at(period["close"]) if "close" in period else opens + timedelta(days=8))
        for period in said.get("periods", [])
    )


def alike(ours: str, googles: str) -> bool:
    """Whether two names are of the same place."""
    one, other = (re.sub(r"\W", "", name.replace("台", "臺")).lower() for name in (ours, googles))
    return SequenceMatcher(None, one, other, autojunk=False).ratio() >= ALIKE


def _corners(at: Point, metres: float) -> tuple[Point, Point]:
    """The south-west and north-east ones of a square around the point."""
    up, right = metres / 110_540, metres / (111_320 * math.cos(math.radians(at[0])))
    return (at[0] - up, at[1] - right), (at[0] + up, at[1] + right)
