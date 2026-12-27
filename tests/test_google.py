import asyncio
import json
import threading
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from adventopia.google import Google, Restaurant, Silent, alike, read_hours
from adventopia.places import Place
from adventopia.when import TAIPEI

MUSEUM = Place("1", "國立臺灣博物館", "National Taiwan Museum", "museum", 3, "臺北市中正區", (25.0428, 121.515))
KEY = "a-key-for-the-tests"


def point(day: int, hour: int, minute: int = 0, **more: Any) -> dict[str, Any]:
    """In January 2027, as Google writes it."""
    return {"date": {"year": 2027, "month": 1, "day": day}, "day": 0, "hour": hour, "minute": minute, **more}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=TAIPEI)


def found(name: str, *periods: dict[str, Any], **more: Any) -> dict[str, Any]:
    hours = {"currentOpeningHours": {"openNow": True, "periods": list(periods)}} if periods else {}
    return {"displayName": {"text": name, "languageCode": "zh-TW"}, "businessStatus": "OPERATIONAL", **hours, **more}


TUESDAY = {"open": point(5, 9, 30), "close": point(5, 17)}


def test_the_hours() -> None:
    late = {"open": point(6, 17), "close": point(7, 1, 30)}  # past midnight
    assert read_hours(found("x", TUESDAY, late)) == ((at(5, 9, 30), at(5, 17)), (at(6, 17), at(7, 1, 30)))
    assert read_hours(found("x", {"open": point(5, 0)})) == ((at(5, 0), at(13, 0)),)  # always
    assert read_hours(found("x")) is None
    assert read_hours({"displayName": {}, "currentOpeningHours": {"openNow": False}}) == ()  # all week
    for closed in ("CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY", "FUTURE_OPENING"):
        assert read_hours({**found("x", TUESDAY), "businessStatus": closed}) == ()


@pytest.mark.parametrize(
    ("kind", "ours", "googles", "same"),
    [
        ("night market", "華西街觀光夜市", "臺北華西街夜市", True),
        ("night market", "湳雅觀光夜市", "板橋湳雅夜市", True),
        ("night market", "永和樂華夜市", "樂華夜市", True),
        ("temple", "艋舺龍山寺", "龍山寺", True),
        ("temple", "關渡宮", "財團法人臺北市關渡宮", True),
        ("museum", "國立臺灣博物館", "國立台灣博物館（本館）", True),
        ("sight", "台北101", "臺北 101", True),
        ("street", "華新街（緬甸街）", "緬甸街", True),
        ("street", "鶯歌老街", "鶯歌陶瓷老街", True),
        ("street", "迪化街", "迪化街十連棟", False),  # a building there
        ("street", "永康街", "好吃牛肉麵 永康街", False),
        ("park", "大安森林公園", "大安森林公園地下停車場2號出口", False),
        ("street", "剝皮寮歷史街區", "龍山寺地下街", False),
        ("water", "大稻埕碼頭貨櫃市集", "延平河濱公園", False),
    ],
)
def test_whether_google_found_the_same_place(kind: str, ours: str, googles: str, same: bool) -> None:
    assert alike(replace(MUSEUM, name=ours, kind=kind), googles) == same


class Api(HTTPServer):
    """places.googleapis.com, on this PC."""

    def __init__(self) -> None:
        self.places: list[dict[str, Any]] = []
        self.status = 200
        self.asked: list[tuple[str, str, str, dict[str, Any]]] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                question = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fields = self.headers["X-Goog-FieldMask"]
                api.asked.append((self.path, self.headers["X-Goog-Api-Key"], fields, question))
                body = json.dumps({"places": api.places} if api.places else {}).encode()
                if api.status != 200:
                    body = json.dumps({"error": {"code": api.status, "message": "Google's own words"}}).encode()
                self.send_response(api.status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None: ...

        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"


@pytest.fixture
def api() -> Iterator[Api]:
    with Api() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


def ask(api: Api, what: str, *given: Any, free: int = 10) -> Any:
    left = iter(range(free))

    async def go() -> Any:
        google = Google(KEY, lambda: next(left, None) is not None, api.url)
        try:
            return await getattr(google, what)(*given)
        finally:
            await google.close()

    return asyncio.run(go())


def test_a_places_hours_are_those_of_the_same_name_nearby(api: Api) -> None:
    api.places = [found("二二八和平公園", {"open": point(5, 0)}), found("國立台灣博物館", TUESDAY)]
    assert ask(api, "hours", MUSEUM) == ((at(5, 9, 30), at(5, 17)),)
    ((path, key, fields, question),) = api.asked
    assert (path, key) == ("/v1/places:searchText", KEY)
    assert fields == "places.displayName,places.businessStatus,places.currentOpeningHours"
    assert (question["textQuery"], question["languageCode"]) == ("國立臺灣博物館", "zh-TW")
    corners = question["locationRestriction"]["rectangle"]
    assert corners["low"]["latitude"] < 25.0428 < corners["high"]["latitude"]
    assert corners["low"]["longitude"] < 121.515 < corners["high"]["longitude"]
    api.places = [found("二二八和平公園", TUESDAY)]
    assert ask(api, "hours", MUSEUM) is None
    api.places = []
    assert ask(api, "hours", MUSEUM) is None


def test_the_restaurants_near_a_place(api: Api) -> None:
    link = "https://maps.google.com/?cid=1"
    kind = {"primaryType": "taiwanese_restaurant", "primaryTypeDisplayName": {"text": "台灣餐廳"}}
    api.places = [
        found("麵 Noodles ｜包場｜抓周", TUESDAY, googleMapsUri=link, **kind),
        found("飯", googleMapsUri=link),
    ]
    noodles, rice = ask(api, "restaurants", MUSEUM.at)
    assert noodles == Restaurant("麵 Noodles", "台灣餐廳", "taiwanese restaurant", link, ((at(5, 9, 30), at(5, 17)),))
    assert rice == Restaurant("飯", "餐廳", "restaurant", link, None)
    ((path, _, _, question),) = api.asked
    assert path == "/v1/places:searchNearby" and question["includedPrimaryTypes"] == ["restaurant"]
    assert question["locationRestriction"]["circle"]["center"] == {"latitude": 25.0428, "longitude": 121.515}


@pytest.mark.parametrize(
    ("name", "a_meal"),
    [
        ("阿琴水餃 - 眷村口味冷凍水餃專賣店", False),
        ("好食光｜冷凍調理包", False),  # it says so only after the name
        ("Ben's Frozen Dumplings", False),
        ("阿琴水餃", True),
        ("凍蒜小吃店", True),
    ],
)
def test_frozen_food_is_no_meal(api: Api, name: str, a_meal: bool) -> None:
    api.places = [found(name, TUESDAY, googleMapsUri="https://maps.google.com/?cid=1")]
    assert len(ask(api, "restaurants", MUSEUM.at)) == a_meal


@pytest.mark.parametrize(
    "places",
    [
        [{"businessStatus": "OPERATIONAL"}],
        [found("國立臺灣博物館", {"open": {"day": 1}})],
        [found("國立臺灣博物館", TUESDAY) | {"currentOpeningHours": 9}],
    ],
)
def test_what_it_cannot_read_is_no_answer(api: Api, places: list[dict[str, Any]]) -> None:
    api.places = places
    with pytest.raises(Silent):
        ask(api, "hours", MUSEUM)


@pytest.mark.parametrize("status", [403, 429, 500])  # a wrong key, over the day's limit, down
def test_an_error_is_no_answer_and_the_key_is_not_in_the_log(
    api: Api, status: int, caplog: pytest.LogCaptureFixture
) -> None:
    api.status = status
    with pytest.raises(Silent):
        ask(api, "restaurants", MUSEUM.at)
    assert f"{status}" in caplog.text and "own words" in caplog.text and KEY not in caplog.text


def test_it_asks_nothing_once_the_free_questions_are_used_up(api: Api) -> None:
    with pytest.raises(Silent):
        ask(api, "hours", MUSEUM, free=0)
    assert api.asked == []


def test_a_week_is_enough_for_a_trip_tomorrow() -> None:
    ((opens, closes),) = read_hours(found("x", {"open": point(5, 0)})) or ()
    assert closes - opens > timedelta(days=7)
