"""Proves that the bot does what docs/brief.md asks: 1,000 stations, 750 hikes with their maps in all weathers, 500 half
days, some with a hike, what isn't for a chat, strangers, restarts, and no data sources.

    uv run --no-sync python scripts/prove.py

It builds the image and starts it as staging does, on a Docker network with no way out. A stand-in for Telegram, the
weather office, the city's and the national park's notices, and Google (this same file, in a second container) writes
and taps as people would, and checks every answer against places.json and hikes.json. It needs Docker, no token or key,
and under a minute once the image's base is there. It exits with 1 if anything is wrong."""

import contextlib
import html
import json
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
from collections import Counter, deque
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from email import message_from_bytes
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "123456:proof-of-the-first-piece"
DRAWS, REMEMBERED = 1000, 20
HIKES, HIKES_REMEMBERED = 750, 10
TRIPS, SILENT_TRIPS, FREE = 500, 10, 1000  # half days, those while Google is down, and the questions it may get
KEY = "a-key-for-the-proof"

ANNA, BEN, CARO = 1001, 1002, 1003  # on the list, each in a private chat with the bot
GROUP, OTHER_GROUP = -1001234567890, -2002  # and two groups, everyone in them
ALLOWED = (ANNA, BEN, CARO, GROUP, OTHER_GROUP)
NO_PICTURES = OTHER_GROUP  # it forbids them
SLOW = 6  # seconds until the answer to the first picture: the bot's library waits 5 for any other
STRANGER, STRANGE_GROUP = 6666, -7777
TELEGRAMS = {ANNA: "zh-hant", BEN: "en", CARO: None, STRANGER: "zh-hant"}  # the language of each one's Telegram


# ---- Outside: the image, the network and the two containers ----


def docker(*arguments: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *arguments], capture_output=True, text=True, encoding="utf-8")
    if check and done.returncode:
        raise SystemExit(f"docker {arguments[0]} failed:\n{(done.stderr or done.stdout)[-3000:]}")
    return done.stdout + done.stderr


def outside() -> int:
    name = f"adventopia-proof-{uuid.uuid4().hex[:8]}"
    image, bot, telegram = "adventopia:proof", f"{name}-bot", f"{name}-telegram"
    started = time.monotonic()
    docker("build", "--tag", image, str(ROOT))
    report("The image", f"built in {time.monotonic() - started:.0f} s")
    try:
        docker("network", "create", "--internal", "--subnet", "10.89.69.0/24", name)
        script = f"{Path(__file__).resolve()}:/proof/scripts/prove.py:ro"
        as_telegram = ["--name", telegram, "--network", name, "--network-alias", "telegram", "-v", script]
        inside = subprocess.Popen(
            ["docker", "run", *as_telegram, "--entrypoint", "python", image, "-u", "/proof/scripts/prove.py", "inside"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        settings = {
            "TELEGRAM_BOT_TOKEN": TOKEN,
            "TELEGRAM_ALLOWED_CHAT_IDS": ", ".join(map(str, ALLOWED)),
            "TELEGRAM_API_URL": "http://telegram:8081",
            "WEATHER_URL": "http://telegram:8081",
            "NOTICES_URL": "http://telegram:8081/notices",
            "PARK_URL": "http://telegram:8081/park",
            "GOOGLE_MAPS_API_KEY": KEY,
            "GOOGLE_URL": "http://telegram:8081",
        }
        as_staging = ["--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "-v", f"{name}:/data", "--network", name]
        environment = [part for key, value in settings.items() for part in ("-e", f"{key}={value}")]
        docker("run", "-d", "--name", bot, *as_staging, *environment, image)
        assert inside.stdout is not None
        for line in inside.stdout:
            if line.startswith("RESTART"):
                docker("restart", bot)
            elif line.startswith("DONE"):  # before the stand-in goes, which the bot would log as an error
                return look_at_the_log(docker("logs", bot), health(bot))
            else:
                print(line, end="", flush=True)
        print(f"\nThe bot's log:\n{docker('logs', '--tail', '40', bot, check=False)}")
        return 1
    finally:
        docker("rm", "-f", "-v", bot, telegram, check=False)
        docker("network", "rm", name, check=False)
        docker("volume", "rm", name, check=False)
        docker("image", "rm", image, check=False)
        print(f"\n{time.monotonic() - started:.0f} s in all")


def health(container: str) -> str:
    """What its health check says, once it says something: after a restart that takes a second or two."""
    for _ in range(40):
        status = docker("inspect", "-f", "{{.State.Health.Status}}", container).strip()
        if status != "starting":
            break
        time.sleep(0.5)
    return status


def look_at_the_log(log: str, health: str) -> int:
    named = [int(chat) for chat in re.findall(r"No answer to chat (-?\d+)", log)]
    runs = log.count("Application started")
    fine = {
        "it's healthy": health == "healthy",
        "no token or key in it": TOKEN not in log and KEY not in log,
        "each stranger named once a run": Counter(named) == {STRANGER: 1, STRANGE_GROUP: 1},
        "no errors": "ERROR" not in log and "Traceback" not in log,
        "three restarts": runs == 4,
    }
    wrong = [what for what, true in fine.items() if not true]
    if wrong:
        print(f"WRONG, the bot's log: not {', not '.join(wrong)}\n{log[-3000:]}")
        return 1
    report("The bot's log", ", ".join(fine))
    return 0


def report(what: str, result: str) -> None:
    print(f"{what:<17} {result}", flush=True)


# ---- Inside: the stand-in for Telegram ----


class Telegram:
    """api.telegram.org, as far as the bot uses it: `sent` has the messages as they are now, by number. Of those up to
    `old` it gives only the number and the chat when someone taps them, as the real one does after a while."""

    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.updates: deque[dict[str, Any]] = deque()
        self.number = 0
        self.sent: dict[int, dict[str, Any]] = {}
        self.old = 0
        self.calls: Counter[str] = Counter()
        self.pictures: dict[int, bytes] = {}  # those without a text, by chat, until the text comes in the next message
        self.files: dict[str, bytes] = {}  # the pictures it got, by the name that it gave each
        self.uploads: Counter[bytes] = Counter()  # how often it got each
        self.lost = 0  # the chat of the one that never got through
        self.answered: dict[str, str] = {}  # taps, and what the bot said to each
        self.commands: dict[str, list[str]] = {}

    def answer(self, method: str, given: dict[str, str], picture: bytes) -> Any:
        with self.changed:
            self.calls[method] += 1
            self.changed.notify_all()
            if method == "getMe":
                return {"id": 1, "is_bot": True, "first_name": "Proof", "username": "proof_bot"}
            if method == "getUpdates":
                while self.updates and self.updates[0]["update_id"] < int(given.get("offset", 0)):
                    self.updates.popleft()
                self.changed.wait_for(lambda: bool(self.updates), float(given.get("timeout", 0)))
                return list(self.updates)[:100]
            if method == "deleteWebhook":
                if given.get("drop_pending_updates") == "true":
                    self.updates.clear()
                return True
            if method == "setMyCommands":
                names = [command["command"] for command in json.loads(given["commands"])]
                self.commands[given.get("language_code", "")] = names
                return True
            if method == "answerCallbackQuery":
                assert len(given.get("text", "")) <= 200
                self.answered[given["callback_query_id"]] = given.get("text", "")
                return True
            if method == "sendPhoto":
                chat = int(given["chat_id"])
                if chat == NO_PICTURES:
                    raise Refused("not enough rights to send photos to the chat")
                if not picture:
                    if given["photo"] not in self.files:
                        raise Refused("wrong file identifier/HTTP URL specified")
                    picture, file = self.files[given["photo"]], given["photo"]
                else:
                    assert picture.startswith(b"\xff\xd8") and len(picture) < 10 * 2**20, "not a JPEG for Telegram"
                    if self.uploads.total() == 1 and not self.lost:
                        self.lost = chat
                        raise Lost
                    self.uploads[picture] += 1
                    file = f"file-{self.uploads.total()}"
                    self.files[file] = picture
                size = {"file_id": file, "file_unique_id": file, "width": 1024, "height": 1280}
                if "caption" not in given:
                    assert "reply_markup" not in given and chat not in self.pictures
                    self.pictures[chat] = picture
                    return {"message_id": 10**7, "date": 1_798_000_000, "chat": chat_of(chat), "photo": [size]}
            if method in ("sendMessage", "sendPhoto", "editMessageText", "editMessageReplyMarkup"):
                number = len(self.sent) + 1 if method.startswith("send") else int(given["message_id"])
                if method == "editMessageReplyMarkup":
                    message = {**self.sent[number], "buttons": buttons_of(given)}
                elif method == "sendPhoto":
                    message = {**as_telegram_takes_it(given, "caption", 1024), "picture": picture, "apart": False}
                else:
                    message = as_telegram_takes_it(given, "text", 4096)
                    if method == "sendMessage" and (before := self.pictures.pop(message["chat"], None)):
                        message |= {"picture": before, "apart": True}
                    elif method == "sendMessage" and message["chat"] == self.lost:
                        message["lost"], self.lost = True, -1
                if message == self.sent.get(number):
                    raise Refused(
                        "message is not modified: specified new message content and reply markup are exactly the same"
                    )
                self.sent[number] = message
                self.changed.notify_all()
                chat = int(given["chat_id"])
                shown = {"photo": [size]} if method == "sendPhoto" else {"text": "x"}
                return {"message_id": number, "date": 1_798_000_000, "chat": chat_of(chat), **shown}
        raise AssertionError(f"the bot called {method}, which this stand-in doesn't know")

    def write(self, chat: int, person: int, text: str) -> None:
        entity = {"type": "bot_command", "offset": 0, "length": len(text.split()[0])}
        said = {"message_id": 10**6, "date": 1_798_000_000, "text": text, "entities": [entity]}
        self._happens({"message": {**said, "chat": chat_of(chat), "from": who(person)}})

    def tap(self, chat: int, person: int, message: int, data: str) -> str:
        tap = uuid.uuid4().hex
        given = {"date": 0} if message <= self.old else {"date": 1_798_000_000, "text": "x"}
        on = {"message_id": message, "chat": chat_of(chat), **given}
        tapped = {"id": tap, "from": who(person), "chat_instance": "1", "data": data, "message": on}
        self._happens({"callback_query": tapped})
        return tap

    def _happens(self, update: dict[str, Any]) -> None:
        with self.changed:
            self.number += 1
            self.updates.append({"update_id": self.number, **update})
            self.changed.notify_all()

    def wait(self, what: str, until: Callable[[], bool], seconds: float = 20) -> None:
        with self.changed:
            if not self.changed.wait_for(until, seconds):
                raise AssertionError(f"waited {seconds:.0f} s for {what}")


class Lost(Exception):
    """The connection breaks, and no answer comes."""


class Refused(Exception):
    """What Telegram also says when nothing is wrong: to an edit that changes nothing, a picture in a group that
    forbids them, or one that it no longer has."""


def as_telegram_takes_it(given: dict[str, str], where: str, most: int) -> dict[str, Any]:
    """A message as people see it, if Telegram would accept it."""
    text = given[where]
    bare = re.sub(r'</?(?:b|i|a)(?: href="[^"]*")?>', "", text)
    assert given["parse_mode"] == "HTML" and "<" not in bare and ">" not in bare, f"not Telegram's HTML: {text}"
    assert 0 < len(html.unescape(bare)) <= most, f"{len(html.unescape(bare))} characters: {text}"
    return {
        "chat": int(given["chat_id"]),
        "html": text,
        "text": html.unescape(bare),
        "buttons": buttons_of(given),
    }


def buttons_of(given: dict[str, str]) -> dict[str, dict[str, str]]:
    """By what they say."""
    rows = json.loads(given["reply_markup"])["inline_keyboard"] if "reply_markup" in given else []
    buttons = {button["text"]: button for row in rows for button in row}
    for button in buttons.values():
        assert ("url" in button) != ("callback_data" in button), button
        assert len(button.get("callback_data", "").encode()) <= 64, button
    assert len(buttons) == sum(map(len, rows)), f"two buttons say the same: {rows}"
    return buttons


def chat_of(chat: int) -> dict[str, Any]:
    return {"id": chat, "type": "private" if chat > 0 else "supergroup" if chat < -(10**12) else "group", "title": "x"}


def who(person: int) -> dict[str, Any]:
    language = {"language_code": TELEGRAMS[person]} if TELEGRAMS[person] else {}
    return {"id": person, "is_bot": False, "first_name": "Someone", **language}


# ---- Inside: the stand-in for the weather office, and the city's and the park's notices ----

TAIPEI = timezone(timedelta(hours=8))
FINE, STORM, TYPHOON, DOWN = "fine", "storm", "typhoon", "down"
NEW_NOTICE = "天母古道與貴子坑封閉"  # from two days ago: these hikes must not come up
OLD_NOTICE = "虎山步道 <施工>"  # from three weeks ago: the hike comes up, with the notice
PARKS_NEW_NOTICE = "中正山步道封閉"  # the same in the national park, whose words for a hike are others
PARKS_OLD_NOTICE = "坪頂古圳步道 <修繕>" + "，部分路段請改道" * 20  # too long to go under a picture in English
PARKS_OTHERS = "竹子湖的故事館閉館"  # a museum: the hike of that name comes up, without the notice
PARK_PAGE = "https://www.ymsnp.gov.tw/ch/titlelist/news"


class Outdoors:
    """opendata.cwa.gov.tw's files, the feed of www.geo.gov.taipei and the list of www.ymsnp.gov.tw, in the weather that
    `sky` says. In a STORM it thunders all of today, and tomorrow from noon on, and the park doesn't answer. In a
    TYPHOON there's a warning until the fourth day."""

    def __init__(self) -> None:
        self.sky = FINE

    def answer(self, path: str) -> bytes:
        if self.sky == DOWN:
            return b""
        now = datetime.now(TAIPEI)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if path == "/Forecast/F-D0047-061.json":
            return json.dumps(self._forecast(now, midnight)).encode()
        if path == "/Warning/W-C0033-001.json":
            until = {"startTime": midnight.isoformat(), "endTime": (midnight + timedelta(days=4)).isoformat()}
            typhoon = {"info": {"phenomena": "陸上颱風", "significance": "警報"}, "validTime": until}
            here = {"hazards": typhoon} if self.sky == TYPHOON else None
            return json.dumps(
                {"cwaopendata": {"dataset": {"location": [{"locationName": "臺北市", "hazardConditions": here}]}}}
            ).encode()
        if path == "/park":
            return b"" if self.sky == STORM else json.dumps(self._park(now)).encode()
        assert path == "/notices", path
        items = "".join(
            f"<item><title>{html.escape(title)}</title><link>https://www.geo.gov.taipei/News_Content.aspx</link>"
            f"<description>{html.escape(title)}</description>"
            f"<pubDate>{format_datetime(now - timedelta(days=days))}</pubDate></item>"
            for title, days in ((NEW_NOTICE, 2), (OLD_NOTICE, 21))
        )
        return f'<?xml version="1.0" encoding="utf-8"?><rss><channel>{items}</channel></rss>'.encode()

    def _park(self, now: datetime) -> list[dict[str, Any]]:
        """Its notices, and how many days ago each went up, and came down. The page shows only the first three."""
        rows = [(PARKS_NEW_NOTICE, 2, None), (PARKS_OLD_NOTICE, 21, -30), (PARKS_OTHERS, 1, None)]
        rows += [("頂湖海芋步道封閉", 3, 1), ("橫嶺古道封閉", -1, None)]

        def at(days: int | None) -> str | None:
            return None if days is None else f"{now.astimezone(UTC) - timedelta(days=days):%Y-%m-%dT%H:%M:%S.000Z}"

        return [
            {"id": id, "title": html.escape(title), "content": None, "publish_up": at(up), "publish_down": at(down)}
            for id, (title, up, down) in enumerate(rows, 1)
        ]

    def _forecast(self, now: datetime, midnight: datetime) -> dict[str, Any]:
        rain, weather = [], []
        for hour in range(0, 96, 3):
            start = midnight + timedelta(hours=hour)
            slot = {"StartTime": start.isoformat(), "EndTime": (start + timedelta(hours=3)).isoformat()}
            storm = self.sky == STORM and (hour < 24 or 36 <= hour < 48)
            rain.append({**slot, "ElementValue": {"ProbabilityOfPrecipitation": "60" if storm else "10"}})
            weather.append({**slot, "ElementValue": {"Weather": "短暫陣雨或雷雨" if storm else "多雲"}})
        elements = [{"ElementName": "3小時降雨機率", "Time": rain}, {"ElementName": "天氣現象", "Time": weather}]
        hikes = json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))["hikes"]
        districts = {district for hike in hikes for district in hike["districts"]}
        places = [{"LocationName": district, "WeatherElement": elements} for district in districts]
        dataset = {"DatasetInfo": {"IssueTime": now.isoformat()}, "Locations": {"Location": places}}
        return {"cwaopendata": {"Dataset": dataset}}


# ---- Inside: the stand-in for Google ----

DAY, LONG, ALWAYS, UNKNOWN, SHUT, ANOTHER = "9-17", "10-22", "always", "unknown", "shut", "another"
RESTAURANT = {DAY: "早午餐", LONG: "好吃麵店", UNKNOWN: "神秘小館", SHUT: "歇業食堂"}
FROZEN = "阿琴水餃 - 眷村口味冷凍水餃專賣店"  # nothing to eat there, though Google calls it a restaurant


class Maps:
    """places.googleapis.com. It gives each place hours by its number in places.json."""

    def __init__(self) -> None:
        places = json.loads(files("adventopia").joinpath("places.json").read_text(encoding="utf-8"))["places"]
        kinds = (DAY, LONG, ALWAYS, UNKNOWN, LONG, SHUT, DAY, ALWAYS, ANOTHER, LONG)
        self.hours = {place["name"]: kinds[number % len(kinds)] for number, place in enumerate(places)}
        self.at = {place["name"]: place["at"] for place in places}
        self.asked = 0
        self.down = False

    def answer(self, search: str, key: str, fields: str, question: dict[str, Any]) -> bytes:
        self.asked += 1
        assert key == KEY and question["languageCode"] == "zh-TW" and "currentOpeningHours" in fields
        if self.down:
            return b""
        where = question["locationRestriction"]
        if search == "searchText":
            name = question["textQuery"]
            low, high = where["rectangle"]["low"], where["rectangle"]["high"]
            for corner, at in zip(("latitude", "longitude"), self.at[name], strict=True):
                assert low[corner] < at < high[corner], (name, where)
            hours = self.hours[name]
            found = [self._place("某某停車場" if hours == ANOTHER else name.replace("臺", "台"), hours)]
        else:
            assert search == "searchNearby" and 0 < where["circle"]["radius"] <= 1000, (search, where)
            found = [self._place(FROZEN, LONG), *(self._place(name, hours) for hours, name in RESTAURANT.items())]
        return json.dumps({"places": found}).encode()

    def _place(self, name: str, hours: str) -> dict[str, Any]:
        place = {
            "displayName": {"text": name, "languageCode": "zh-TW"},
            "businessStatus": "CLOSED_PERMANENTLY" if hours == SHUT else "OPERATIONAL",
            "primaryType": "noodle_shop",
            "primaryTypeDisplayName": {"text": "麵店", "languageCode": "zh-TW"},
            "googleMapsUri": "https://maps.google.com/?cid=7",
        }
        if hours == UNKNOWN:
            return place
        periods = []
        for ahead in range(7):
            day = datetime.now(TAIPEI).date() + timedelta(days=ahead)
            clocks = {LONG: (10, 22), ALWAYS: (0, 0)}.get(hours, (9, 17))
            if hours == ALWAYS and ahead:
                break
            ends = [{"date": {"year": day.year, "month": day.month, "day": day.day}, "hour": clock} for clock in clocks]
            periods.append({"open": ends[0]} if hours == ALWAYS else dict(zip(("open", "close"), ends, strict=True)))
        return {**place, "currentOpeningHours": {"openNow": True, "periods": periods}}


def form(kind: str, body: bytes) -> tuple[dict[str, str], bytes]:
    """What the bot sends: the fields, and the picture if there is one."""
    if not kind.startswith("multipart/"):
        return dict(parse_qsl(body.decode())), b""
    fields: dict[str, str] = {}
    picture = b""
    for part in message_from_bytes(f"Content-Type: {kind}\r\n\r\n".encode() + body).walk():
        content = part.get_payload(decode=True)
        if isinstance(content, bytes):  # not the whole, which has only parts
            if part.get_filename():
                picture = content
            else:
                fields[str(part.get_param("name", header="content-disposition"))] = content.decode()
    return fields, picture


def serve(telegram: Telegram, outdoors: Outdoors, maps: Maps) -> None:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def do_GET(self) -> None:
            self.gives(outdoors.answer(self.path))

        def gives(self, body: bytes) -> None:
            self.send_response(200 if body else 503)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path.startswith("/v1/places:"):
                search, key = self.path.removeprefix("/v1/places:"), self.headers["X-Goog-Api-Key"]
                try:
                    self.gives(maps.answer(search, key, self.headers["X-Goog-FieldMask"], json.loads(body)))
                except (AssertionError, KeyError) as wrong:
                    print(f"WRONG, {search}: {wrong!r}", flush=True)
                    self.gives(b"")
                return
            _, bot, method = self.path.split("/")
            assert bot == f"bot{TOKEN}"
            try:
                given, picture = form(self.headers.get("Content-Type", ""), body)
                status, answer = 200, {"ok": True, "result": telegram.answer(method, given, picture)}
                if picture and telegram.uploads.total() == 1:
                    time.sleep(SLOW)
            except Lost:
                self.close_connection = True
                return
            except Exception as wrong:
                status, answer = 400, {"ok": False, "error_code": 400, "description": f"Bad Request: {wrong}"}
                if not isinstance(wrong, Refused):
                    print(f"WRONG, {method}: {wrong}", flush=True)
            found = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(found)))
            self.end_headers()
            with contextlib.suppress(ConnectionError):  # the bot left while it waited: the restart
                self.wfile.write(found)

        def log_message(self, format: str, *args: Any) -> None: ...

    server = ThreadingHTTPServer(("0.0.0.0", 8081), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()


# ---- Inside: what people do, and what must be true ----

SAYS = {  # in Chinese, and in English
    "zh": ("🎲 再抽一站", "🔄 換別的景點", "🍜 附近吃什麼", "營業時間沒有查，出發前請看 Google 地圖。"),
    "en": ("🎲 Another station", "🔄 Other places", "🍜 Food nearby", "Opening hours aren't checked"),
}
SAYS_OF_HIKES = {
    "zh": (["🎲 再抽一座山", "🗺 看路線", "🚇 怎麼去"], "步道是否開放沒有查", ("今天 ", "明天 ")),
    "en": (["🎲 Another hike", "🗺 The route", "🚇 Getting there"], "Nobody checked whether", ("Today, ", "tomorrow, ")),
}
SAYS_OF_THE_PARK = {
    "zh": ("有一段在陽明山國家公園，也請看園方的公告", "（我現在讀不到）。", "（近半年的沒提到這些步道）。"),
    "en": (
        "Part of it is in Yangmingshan National Park: look at the park's notices too",
        " (I can't read them right now).",
        " (those of the last six months don't mention these trails).",
    ),
}
SAYS_OF_TRIPS: dict[str, dict[str, Any]] = {
    "zh": {
        "again": "🎲 再抽半日遊",
        "title": "🧭 半日遊：",
        "days": ("今天 ", "明天 "),
        "closes": " 關門",
        "sunset": "日落 ",
        "unknown": "查不到營業時間",
        "eat": "🍜 附近吃點東西",
        "none": "抽了幾站",
        "googled": "營業時間與餐廳來自 Google Maps",
        "with a hike": "⛰️ 半日遊：",
        "after": "🍜 下山後：",
        "eat at": "{}站附近吃點東西",
        "last": "末班車 {} 從起點站發車",
    },
    "en": {
        "again": "🎲 Another half day",
        "title": "🧭 Half a day at ",
        "days": ("Today, ", "tomorrow, "),
        "closes": "closes at ",
        "sunset": "sunset ",
        "unknown": "hours unknown",
        "eat": "🍜 Something to eat nearby",
        "none": "I drew a few stations",
        "googled": "Hours and restaurants are from Google Maps",
        "with a hike": "⛰️ Half a day at ",
        "after": "🍜 After the hike: ",
        "eat at": "something to eat near {}",
        "last": "the last one leaves its terminal at {}",
    },
}
NOT_US = {"zh": "🚫 不適合我們", "en": "🚫 Not for us"}
UNDO = {"zh": "↩️ 已排除，復原", "en": "↩️ Excluded: undo"}
WHOLE = {"zh": "🚫 整站：", "en": "🚫 The station: "}
GET_BACK = {"zh": "↩️ 復原：", "en": "↩️ Undo: "}
RETURN = {"zh": "⬅️ 返回", "en": "⬅️ Back"}
EXCLUDED = {"zh": "好，這個聊天室不會再抽到「{}」。", "en": "OK, this chat won't get {} again."}
EXCLUDED_TOO = {
    "zh": "這站也不會了：剩下的景點不值得專程跑一趟。",
    "en": " Nor this station: what's left there isn't worth a trip.",
}
INCLUDED = {"zh": "好，「{}」會再出現。", "en": "OK, {} can come up again."}


class Proof:
    def __init__(self, telegram: Telegram, outdoors: Outdoors, google: Maps) -> None:
        self.telegram, self.outdoors, self.google = telegram, outdoors, google
        data = json.loads(files("adventopia").joinpath("places.json").read_text(encoding="utf-8"))
        self.stations: dict[str, Any] = {station["name"]: station for station in data["stations"]}
        self.places = {place["id"]: place for place in data["places"]}
        self.closed, self.of = {name for _, name in data["closed"]}, data["of"]
        hikes = json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))["hikes"]
        self.hikes = {hike["name"]: hike for hike in hikes}
        self.shut = {hike["name"] for hike in hikes if hike["closed"] > f"{self.today()}"}  # tomorrow too
        self.named = {hike["name"] for hike in hikes if any(word in NEW_NOTICE for word in hike["notices"])}
        self.named_by_the_park = {
            hike["name"] for hike in hikes if any(word in PARKS_NEW_NOTICE for word in hike["park"])
        }
        assert (len(self.named), len(self.named_by_the_park)) == (2, 1), (self.named, self.named_by_the_park)

        self.recent = {
            "/draw": {chat: deque[str](maxlen=REMEMBERED) for chat in ALLOWED},
            "/hike": {chat: deque[str](maxlen=HIKES_REMEMBERED) for chat in ALLOWED},
        }
        self.recent["/trip"] = self.recent["/draw"]  # a half day counts as a draw of its station
        self.never = {kind: {chat: set[str]() for chat in ALLOWED} for kind in ("station", "place", "hike")}  # by name
        self.last: dict[tuple[str, int], int] = {}  # each chat's last station and last hike
        self.language = {ANNA: "zh", BEN: "en", CARO: "zh"}
        self.seen_stations: Counter[str] = Counter()
        self.seen_places: Counter[str] = Counter()
        self.seen_hikes: Counter[str] = Counter()
        self.seen_trips: Counter[str] = Counter()  # their stations
        self.climbs: Counter[str] = Counter()  # and the hikes of the others
        self.climbed: dict[int, int] = {}  # by number, those half days' chats
        self.trips: Counter[str] = Counter()  # what there was in them
        self.days: Counter[int] = Counter()  # how far ahead the hikes were
        self.maps: Counter[str] = Counter()  # where the hikes' pictures were

    @staticmethod
    def today() -> date:
        return datetime.now(TAIPEI).date()

    def draws(self, times: int, command: str = "/draw") -> None:
        """In every chat by turns: tapped on the chat's last one, or typed. In a group, by one after the other."""
        checks: dict[str, tuple[Callable[[int, str], str], Counter[str]]] = {
            "/draw": (self.check, self.seen_stations),
            "/hike": (self.check_hike, self.seen_hikes),
            "/trip": (self.check_trip, self.seen_trips),
        }
        check, seen = checks[command]
        for i in range(times // len(ALLOWED)):
            before, asked = len(self.telegram.sent), {}
            for chat in ALLOWED:
                asked[chat] = person = chat if chat > 0 else (ANNA, BEN, CARO)[i % 3]
                if i % 2 == 0 and (command, chat) in self.last:
                    self.telegram.tap(chat, person, self.last[command, chat], command[1])
                else:
                    self.telegram.write(chat, person, f"{command}@proof_bot" if chat < 0 else command)
            self.telegram.wait("the draws", lambda n=before: len(self.telegram.sent) >= n + len(ALLOWED))  # type: ignore[misc]
            for number in range(before + 1, before + len(ALLOWED) + 1):
                chat = self.telegram.sent[number]["chat"]
                self.last[command, chat] = number
                drawn = check(number, self.language[asked[chat]])
                if not drawn:
                    continue  # no half day: all was closed
                hike = command == "/hike" or number in self.climbed
                recent = self.recent["/hike" if hike else command][chat]
                assert drawn not in recent, f"{drawn} again, within {recent.maxlen} draws, in {chat}"
                assert hike or self.worth_a_trip(drawn, chat), f"{drawn} has too little left for {chat}"
                recent.append(drawn)
                (self.climbs if number in self.climbed else seen)[drawn] += 1

    def check(self, number: int, language: str, more: Sequence[str] = ()) -> str:
        """That a draw says what it should, with `more` buttons than usual. Gives the station."""
        message = self.telegram.sent[number]
        lines = message["text"].splitlines()
        again, others, food, unchecked = SAYS[language]
        name: str = lines[0].removeprefix("🚇 ").rsplit(" ", 1)[-1]  # the Chinese name comes last, or alone
        station = self.stations[name]
        assert lines[0] == f"🚇 {name}" if language == "zh" else lines[0] == f"🚇 {station['english']} {name}", lines[0]
        assert all(any(line.endswith(f" {code}") for line in lines[1:4]) for code in station["codes"]), lines
        assert lines[-1].startswith(unchecked), f"it doesn't say that the hours aren't checked: {lines[-1]}"

        gone = self.never["place"][message["chat"]]
        assert name not in self.never["station"][message["chat"]], f"{name} isn't for {message['chat']}"
        walks = {self.places[id]["name"]: (self.places[id], minutes) for id, minutes in station["walks"]}
        walks = {place: walk for place, walk in walks.items() if place not in gone}
        shown = re.findall(r'^(🌙 )?<a href="([^"]+)">([^<]+)</a> · \D*(\d+)\D*$', message["html"], re.MULTILINE)
        assert 1 <= len(shown) <= 3 and message["html"].count("<a ") == len(shown), message["html"]
        for moon, link, text, minutes in shown:
            place, walk = next(found for found in walks.values() if html.unescape(text).endswith(found[0]["name"]))
            title = place["name"] if language == "zh" else f"{place['english']} {place['name']}"
            assert html.unescape(text) == title and int(minutes) == walk <= 15, (text, minutes, walk)
            assert place["name"] not in self.closed, f"{title} is marked as closed"
            assert bool(moon) == (place["kind"] == "night market"), title
            url = urlsplit(html.unescape(link))
            assert (url.scheme, url.netloc, url.path) == ("https", "www.google.com", "/maps/search/"), link
            assert parse_qs(url.query) == {"api": ["1"], "query": [f"{place['name']} {place['town']}"]}, link
            self.seen_places[place["id"]] += 1

        buttons = message["buttons"]
        expected = [again, *([others] if len(walks) > 3 else []), food, NOT_US[language], *more]
        assert list(buttons) == expected, list(buttons)
        assert buttons[food]["url"].startswith("https://www.google.com/maps/search/?api=1&query="), buttons[food]
        return name

    def check_hike(self, number: int, language: str, half_day: bool = False) -> str:
        """That a hike's message is true to hikes.json, the weather and the clock, in a half day too. Gives its name."""
        message = self.telegram.sent[number]
        lines: list[str] = message["text"].splitlines()
        buttons, unchecked, days = SAYS_OF_HIKES[language]
        title = SAYS_OF_TRIPS[language]["with a hike"] if half_day else "⛰️ "
        titles = {title + (n if language == "zh" else f"{hike['english']} {n}"): n for n, hike in self.hikes.items()}
        name: str = titles[lines[0]]
        hike = self.hikes[name]
        assert name not in self.named, f"{name} is in a new notice"
        assert name not in self.never["hike"][message["chat"]], f"{name} isn't for {message['chat']}"
        trail = next(line for line in lines if line.startswith("📋"))
        assert unchecked in trail and (OLD_NOTICE in trail) == (name == "虎山"), trail
        if hike["park"]:
            park = next(line for line in lines if line.startswith(SAYS_OF_THE_PARK[language][0]))
            self.check_the_park(name, park, message["html"], language)
        else:
            assert "ymsnp.gov.tw" not in message["html"], message["html"]

        when = next(line for line in lines if line.startswith("📅"))
        dates = [self.today() + timedelta(days=ahead) for ahead in range(2)]
        dates_said = [f"{d.month}/{d.day}（" if language == "zh" else f"{d:%A} {d.day} {d:%B}" for d in dates]
        ahead = [f"{word}{said}" in when for word, said in zip(days, dates_said, strict=True)].index(True)
        assert hike["closed"] < f"{dates[ahead]}", f"{name} is closed until {hike['closed']}"
        clocks = next(line for line in lines if line.startswith("🕘"))
        *_, start, limit = (int(h) * 60 + int(m) for h, m in re.findall(r"(\d\d):(\d\d)", clocks))
        done = start + hike["minutes"]
        if self.outdoors.sky == STORM:
            assert (ahead, limit) == (1, 12 * 60) and done <= limit, (when, clocks)
        else:
            now = datetime.now(TAIPEI)
            assert ("日落" in clocks or "sunset" in clocks) and done <= limit - 30, clocks
            assert ahead == 1 or start >= now.hour * 60 + now.minute + 58, (clocks, now)  # an hour, when it was drawn
        self.days[ahead] += not half_day
        home, last = lines[lines.index("", lines.index(when)) + 3], hike["end"]["last"]
        assert (
            bool(last) == bool(hike["end"]["lines"]) == home.endswith(SAYS_OF_TRIPS[language]["last"].format(last))
        ), home

        if message["chat"] == NO_PICTURES:
            assert "picture" not in message, f"a picture in {NO_PICTURES}"
            self.maps["none"] += 1
        elif message.get("lost"):
            self.maps["lost"] += 1
        else:
            drawn = files("adventopia").joinpath("maps", f"{hike['id']}.jpg").read_bytes()
            assert message["picture"] == drawn, f"not the map of {name}"
            self.maps["before the text" if message["apart"] else "with the text"] += 1

        pins = [f"query={latitude}%2C{longitude}" for stop, _, latitude, longitude in hike["via"] if stop]
        assert all(pin in message["html"] for pin in pins), message["html"]
        if half_day:
            buttons = [SAYS_OF_TRIPS[language]["again"], *buttons[1:]]
        assert list(message["buttons"]) == [*buttons, NOT_US[language]], list(message["buttons"])
        route, there = (message["buttons"][button]["url"] for button in buttons[1:])
        points = [hike["start"]["at"], *(stop[2:] for stop in hike["via"]), hike["end"]["at"]]
        assert route.startswith("https://brouter.de/brouter-web/#map="), route
        assert f"&lonlats={';'.join(f'{lon},{lat}' for lat, lon in points)}&" in route, route
        assert there.startswith("https://www.google.com/maps/dir/?api=1&destination="), there
        return name

    def check_trip(self, number: int, language: str) -> str:
        """That a half day is true to places.json, to what Google said, and to the clock. Gives its station, or its
        hike, or nothing if it says that all was closed."""
        message, says = self.telegram.sent[number], SAYS_OF_TRIPS[language]
        lines: list[str] = message["text"].splitlines()
        if lines[0].startswith(says["none"]):
            assert [button["callback_data"] for button in message["buttons"].values()] == ["t", "h"]
            self.trips["none"] += 1
            return ""

        now = datetime.now(TAIPEI)
        starts = []  # the bot looked at its clock up to a few seconds ago
        for asked in (now, now - timedelta(seconds=30)):
            nine, start = asked.replace(hour=9, minute=0, second=0, microsecond=0), asked + timedelta(hours=1)
            late = start > nine.replace(hour=18)
            starts.append((late, nine + timedelta(days=1) if late else max(nine, start)))
        when = next(line for line in lines if line.startswith("📅"))
        start = next(start for late, start in starts if says["days"][late] in when)
        assert (f"{start.month}/{start.day}（" if language == "zh" else f" {start.day} {start:%B}") in when, when
        if lines[0].startswith(says["with a hike"]):
            return self.check_climb(number, language, start)

        name = lines[0].removeprefix(says["title"]).rsplit(" ", 1)[-1]
        station, chat = self.stations[name], message["chat"]
        assert lines[0] == says["title"] + (name if language == "zh" else f"{station['english']} {name}"), lines[0]
        assert name not in self.never["station"][chat], f"{name} isn't for {chat}"
        assert all(any(line.endswith(f" {code}") for line in lines[1:4]) for code in station["codes"]), lines

        def hours(clocks: tuple[int, int]) -> float:
            """How many of the half day it's open."""
            opens, closes = (start.replace(hour=0, minute=0) + timedelta(hours=clock) for clock in clocks)
            return (min(closes, start + timedelta(hours=5)) - max(opens, start)) / timedelta(hours=1)

        googled = says["googled"] in lines[-1]
        assert googled or SAYS[language][3] in lines[-1], lines[-1]
        at_first = next(i for i, line in enumerate(lines) if line.startswith("📅")) + 2
        ideas = lines[at_first : lines.index("", at_first)]
        meals = [line for line in ideas if line.startswith("🍜")]
        sights, kinds = [line for line in ideas if line not in meals], []
        walks = {self.places[id]["name"]: (self.places[id], minutes) for id, minutes in station["walks"]}
        for line in sights:
            title, walk, *more = line.removeprefix("🌙 ").split(" · ")
            place, minutes = next(found for found in walks.values() if title.endswith(found[0]["name"]))
            assert title == place["name"] if language == "zh" else title == f"{place['english']} {place['name']}", line
            assert re.findall(r"\d+", walk) == [f"{minutes}"], line
            assert place["name"] not in self.never["place"][chat], f"{title} isn't for {chat}"
            market, known = place["kind"] == "night market", self.google.hours[place["name"]]
            assert line.startswith("🌙") == market, line
            assert not market or hours((17, 24)) > 0.99, (line, start)
            assert (says["sunset"] in line) <= (place["kind"] in ("park", "campus", "water")), line
            if not googled:
                assert says["closes"] not in line and says["unknown"] not in line, line
            elif says["unknown"] in more:
                assert known in (UNKNOWN, ANOTHER) or self.used_up(), (line, known)
            else:
                clocks = {DAY: (17 if market else 9, 17), LONG: (10, 22), ALWAYS: (0, 24)}[known]  # none that is SHUT
                assert hours(clocks) > 0.99, (line, known, start)
                shown = known == DAY or (known == LONG and start.hour >= 17)
                assert any(says["closes"].strip() in part for part in more) == shown, (line, known, start)
            kinds.append(place["kind"])
        assert len(sights) in (1, 2) and len(meals) == ("night market" not in kinds), ideas
        assert len(ideas) >= 2, ideas
        until = [  # when each closes, or the sun sets
            min(
                re.findall(
                    r"\d\d:\d\d",
                    " ".join(p for p in line.split(" · ") if says["closes"].strip() in p or says["sunset"] in p),
                ),
                default="no hurry",
            )
            for line in ideas
        ]
        assert until == sorted(until), ideas
        if googled and meals and meals[0] != says["eat"]:
            assert RESTAURANT[LONG] in meals[0] or (RESTAURANT[DAY] in meals[0] and hours((9, 17)) > 0.99), meals
            assert 'href="https://maps.google.com/?cid=7"' in message["html"], message["html"]
            self.trips["with a restaurant"] += 1
        elif meals:
            assert meals == [says["eat"]] and (self.google.down or self.used_up()), meals
        if not googled and not (self.google.down or self.used_up()):  # Google was asked, and knew nothing
            names = [line.removeprefix("🌙 ").split(" · ")[0].rsplit(" ", 1)[-1] for line in sights]
            assert not meals and all(self.google.hours[name] in (UNKNOWN, ANOTHER) for name in names), ideas
        self.trips["by Google" if googled else "unchecked"] += 1
        self.trips["with a night market"] += "night market" in kinds
        assert list(message["buttons"]) == [says["again"], SAYS[language][2], NOT_US[language]], message["buttons"]
        self.last["a station's half day", chat] = number
        return name

    def check_climb(self, number: int, language: str, start: datetime) -> str:
        """The same for a half day with a hike, from `start` on. Gives its name."""
        message, says = self.telegram.sent[number], SAYS_OF_TRIPS[language]
        name, lines = self.check_hike(number, language, half_day=True), message["text"].splitlines()
        hike, clocks = self.hikes[name], next(line for line in lines if line.startswith("🕘"))
        latest = re.findall(r"(\d\d):(\d\d)", clocks)[0]
        assert start - timedelta(minutes=1) <= start.replace(hour=int(latest[0]), minute=int(latest[1])), (
            clocks,
            start,
        )
        assert hike["minutes"] <= 180, f"{name} is no half day"
        self.climbed[number] = message["chat"]

        down, end = start + timedelta(minutes=hike["minutes"]), start + timedelta(hours=5)
        if hike["end"]["last"]:
            hour, minute = map(int, hike["end"]["last"].split(":"))
            end = min(end, start.replace(hour=hour, minute=minute))
        meal = next(line for line in lines if line.startswith("🍜")).removeprefix(says["after"])
        station = (
            hike["end"]["station"] if language == "zh" else f"{hike['end']['station_english']} {hike['end']['station']}"
        )
        if googled := meal != says["eat at"].format(station):
            clock = next(
                clocks for hours, clocks in ((LONG, (10, 22)), (DAY, (9, 17))) if meal.startswith(RESTAURANT[hours])
            )
            opens, closes = (start.replace(hour=hour, minute=0) for hour in clock)
            assert min(closes, end) - max(opens, down) >= timedelta(minutes=59), (meal, down, end)
        else:
            assert self.google.down or self.used_up() or end - down < timedelta(minutes=61), (meal, down, end)
        assert lines[-1].startswith(says["googled"]) == googled, lines[-1]
        self.trips["with a hike and a restaurant"] += googled
        return name

    def used_up(self) -> bool:
        return self.google.asked >= FREE

    def exclude_in_a_trip(self, person: int) -> None:
        """A place of someone's last half day isn't for them. Only the buttons change."""
        number, language = self.last["a station's half day", person], self.language[person]
        gone = self.never["place"][person]
        before = self.telegram.sent[number]
        assert self.press(person, person, number, NOT_US) == ""
        whole, first, *_, back = list(self.telegram.sent[number]["buttons"])
        assert whole.startswith(WHOLE[language]) and first.startswith("🚫 ") and back == RETURN[language], (
            whole,
            first,
        )
        title = first.removeprefix("🚫 ")
        for undo in (True, False):
            assert self.press(person, person, number, first) == EXCLUDED[language].format(title)
            assert GET_BACK[language] + title in self.telegram.sent[number]["buttons"]
            if undo:
                assert self.press(person, person, number, GET_BACK[language] + title) == INCLUDED[language].format(
                    title
                )
        gone.add(next(p["name"] for p in self.places.values() if title in (p["name"], p["english"])))
        station = whole.removeprefix(WHOLE[language])
        assert self.press(person, person, number, whole) == EXCLUDED[language].format(station)
        assert self.press(person, person, number, GET_BACK[language] + station) == INCLUDED[language].format(station)
        assert self.press(person, person, number, back) == "" and self.telegram.sent[number] == before

    def exclude_in_a_climb(self) -> int:
        """The hike of a half day isn't for them, and then is again. Only that button changes, and it stays the
        message of a half day. Gives how many it tried: none if it was too late in the day for a hike."""
        tried = [(number, chat) for number, chat in self.climbed.items() if chat != GROUP][:1]  # it has excluded some
        for number, chat in tried:
            person = chat if chat > 0 else ANNA
            language, before = self.language[person], self.telegram.sent[number]
            hike = next(hike for name, hike in self.hikes.items() if before["text"].splitlines()[0].endswith(name))
            title = hike["name" if language == "zh" else "english"]
            assert self.press(chat, person, number, NOT_US) == EXCLUDED[language].format(title)
            again, *_, undo = list(self.telegram.sent[number]["buttons"])
            assert (again, undo) == (SAYS_OF_TRIPS[language]["again"], UNDO[language]), (again, undo)
            assert self.press(chat, person, number, UNDO) == INCLUDED[language].format(title)
            assert self.telegram.sent[number]["text"] == before["text"]
        return len(tried)

    def check_the_park(self, name: str, line: str, html: str, language: str) -> None:
        """What the message says about the park's notices, which the bot can't read in a STORM."""
        nobody, unread, unnamed = SAYS_OF_THE_PARK[language]
        assert line.startswith(nobody) and f'<a href="{PARK_PAGE}">' in html, line
        if self.outdoors.sky == STORM:
            assert line.endswith(unread), line
        else:
            assert name not in self.named_by_the_park, f"{name} is in a new notice of the park's"
            old = name.startswith("坪頂古圳")
            assert (PARKS_OLD_NOTICE in line, f'<a href="{PARK_PAGE}/2">' in html) == (old, old), line
            assert old or line.endswith(unnamed), line

    def no_hike(self, chinese: str, english: str) -> None:
        """What the bot says when it draws none. The answer has a button to try again, and one for a station."""
        for person, words in ((ANNA, chinese), (BEN, english)):
            answer = self.ask(person, person, "/hike")
            assert answer["text"].startswith(words), answer["text"]
            assert [button["callback_data"] for button in answer["buttons"].values()] == ["h", "d"], answer["buttons"]

    def names(self, number: int) -> list[str]:
        return re.findall(r'<a href="[^"]+">([^<]+)</a>', self.telegram.sent[number]["html"])

    def turn(self, chat: int, number: int) -> None:
        """Taps "other places" until the first come back: each place of the station comes once, in the same message."""
        person, station = (chat, self.check(number, self.language[chat]))
        first, seen, count = self.names(number), Counter(self.names(number)), len(self.telegram.sent)
        while True:
            before, onward = self.names(number), SAYS[self.language[person]][1]
            self.telegram.tap(chat, person, number, self.telegram.sent[number]["buttons"][onward]["callback_data"])
            self.telegram.wait("other places", lambda b=before: self.names(number) != b)  # type: ignore[misc]
            assert self.check(number, self.language[person]) == station and len(self.telegram.sent) == count
            if self.names(number) == first:
                break
            seen.update(self.names(number))
        assert set(seen.values()) == {1} and len(seen) == len(self.stations[station]["walks"]), (station, seen)

    def name_of(self, number: int) -> str:
        """The Chinese name in the message's title: it comes last, or alone."""
        name: str = self.telegram.sent[number]["text"].splitlines()[0].rsplit(" ", 1)[-1]
        return name

    def left(self, station: str, chat: int) -> list[dict[str, Any]]:
        """The station's places that the chat didn't exclude."""
        places = [self.places[id] for id, _ in self.stations[station]["walks"]]
        return [place for place in places if place["name"] not in self.never["place"][chat]]

    def worth_a_trip(self, station: str, chat: int) -> bool:
        """Whether what the chat didn't exclude there is one great place, or two good ones."""
        stars = [place["stars"] for place in self.left(station, chat)]
        return 3 in stars or stars.count(2) >= 2

    def press(self, chat: int, person: int, number: int, button: str | dict[str, str]) -> str:
        """Taps a button, in the language of whoever tapped before, and waits until the message is another. Gives what
        the bot said to whoever tapped."""
        before = self.telegram.sent[number]
        if isinstance(button, dict):
            button = next(said for said in button.values() if said in before["buttons"])
        tap = self.telegram.tap(chat, person, number, before["buttons"][button]["callback_data"])
        self.telegram.wait(f"the tap on {button}", lambda: self.telegram.sent[number] is not before)
        return self.telegram.answered[tap]

    def exclude(self) -> dict[str, int]:
        """In the group, Anna and Ben say what isn't for them: eight stations, ten places and five hikes. From here on,
        check and check_hike see to it that none comes to the group again. Gives the stations' messages."""
        mine = [(n, message) for n, message in self.telegram.sent.items() if message["chat"] == GROUP]
        drawn = {self.name_of(n): n for n, m in mine if m["text"].startswith("🚇")}
        hiked = {name: n for n, m in mine for name in self.hikes if m["text"].splitlines()[0].endswith(f"⛰️ {name}")}
        names = iter(drawn)
        for i in range(10):  # where a place is left after it, though some are near two of these stations
            name = next(name for name in names if len(self.left(name, GROUP)) > 1)
            self.exclude_a_place(GROUP, (ANNA, BEN)[i % 2], drawn[name])
        eight = [name for name, _ in zip(names, range(8), strict=False)]
        for i, name in enumerate(eight):
            person = (ANNA, BEN)[i % 2]
            language, number = self.language[person], drawn[name]
            title = name if language == "zh" else self.stations[name]["english"]
            assert self.press(GROUP, person, number, NOT_US) == ""
            assert self.press(GROUP, person, number, WHOLE[language] + title) == EXCLUDED[language].format(title)
            assert list(self.telegram.sent[number]["buttons"])[-1] == UNDO[language]
            self.never["station"][GROUP].add(name)
        for i, name in enumerate(list(hiked)[:5]):
            person = (ANNA, BEN)[i % 2]
            language, number = self.language[person], hiked[name]
            title, text = name if language == "zh" else self.hikes[name]["english"], self.telegram.sent[number]["text"]
            assert self.press(GROUP, person, number, NOT_US) == EXCLUDED[language].format(title)
            assert self.press(GROUP, person, number, UNDO) == INCLUDED[language].format(title)
            assert self.press(GROUP, person, number, NOT_US) == EXCLUDED[language].format(title)
            assert list(self.telegram.sent[number]["buttons"])[-1] == UNDO[language]
            assert self.telegram.sent[number]["text"] == text
            self.never["hike"][GROUP].add(name)

        # A station with one place, in whichever chat drew it: without the place, nothing is left. Not in Ben's, whose
        # last half day may be there, and exclude_in_a_trip needs the place.
        chat, number = next(
            (m["chat"], n)
            for n, m in self.telegram.sent.items()
            if m["text"].startswith("🚇") and m["chat"] not in (GROUP, BEN)
            if len(self.stations[self.name_of(n)]["walks"]) == 1
        )
        self.exclude_a_place(chat, ANNA if chat < 0 else chat, number)
        assert (len(eight), len(self.never["place"][GROUP]), len(self.never["hike"][GROUP])) == (8, 10, 5)
        return {name: drawn[name] for name in eight}

    def exclude_a_place(self, chat: int, person: int, number: int) -> None:
        """The first one in the message. It's gone at once, comes back with the undo, and goes again."""
        language, gone = self.language[person], self.never["place"][chat]
        assert self.press(chat, person, number, NOT_US) == ""
        whole, first, *others, back = list(self.telegram.sent[number]["buttons"])
        assert whole.startswith(WHOLE[language]) and back == RETURN[language], (whole, back)
        shown = [button for button in [first, *others] if button.startswith("🚫 ")]
        gone_here = {button.removeprefix(GET_BACK[language]) for button in others if button not in shown}
        assert first in shown and 1 <= len(shown) <= 3, others
        near = [self.places[id] for id, _ in self.stations[self.name_of(number)]["walks"]]
        assert gone_here == {p["name" if language == "zh" else "english"] for p in near if p["name"] in gone}, gone_here
        assert self.press(chat, person, number, back) == ""
        station, text = self.check(number, language), self.telegram.sent[number]["text"]
        left = self.left(station, chat)
        title = first.removeprefix("🚫 ")
        name = next(place["name"] for place in left if title in (place["name"], place["english"]))
        undo, worth = GET_BACK[language] + title, self.worth_a_trip(station, chat)

        for again in (True, False):
            self.press(chat, person, number, NOT_US)
            data = self.telegram.sent[number]["buttons"][first]["callback_data"]
            said = self.press(chat, person, number, first)
            gone.add(name)
            too = EXCLUDED_TOO[language] if worth and not self.worth_a_trip(station, chat) else ""
            assert said == EXCLUDED[language].format(title) + too, said
            if len(left) > 1:
                assert self.check(number, language, [undo]) == station
            else:
                assert "<a " not in self.telegram.sent[number]["html"] and undo in self.telegram.sent[number]["buttons"]
            if again:
                assert self.press(chat, person, number, undo) == INCLUDED[language].format(title)
                gone.remove(name)
                assert self.check(number, language) == station and self.telegram.sent[number]["text"] == text
        after = self.telegram.sent[number]
        self.taps(chat, person, number, [data])  # somebody else tapped it too: nothing more happens
        assert self.telegram.sent[number] is after
        self.press(chat, person, number, NOT_US)  # it can still be undone later on
        assert undo in self.telegram.sent[number]["buttons"]
        self.press(chat, person, number, RETURN[language])

    def taps(self, chat: int, person: int, number: int, all_data: list[str]) -> None:
        """One after the other, whether or not the message has such a button. Then a last one, so that it's done."""
        taps = [self.telegram.tap(chat, person, number, data) for data in all_data]
        self.telegram.wait("the answers", lambda: all(tap in self.telegram.answered for tap in taps))
        self.ask(chat, person, "/start")

    def exclude_everything(self, person: int) -> None:
        """Someone wants nothing at all. The bot says why it draws nothing, and takes it all back."""
        old = next(n for n, message in self.telegram.sent.items() if message["chat"] == person)
        ideas = [f"s:{station['codes'][0]}:0:0" for station in self.stations.values()]
        ideas += [f"h:{hike['id']}" for hike in self.hikes.values()]
        self.taps(person, person, old, [f"x:{idea}" for idea in ideas])
        for command in ("/draw", "/hike"):
            assert self.ask(person, person, command)["text"].startswith("現在能抽的，都是你們說不適合的")
        self.taps(person, person, old, [f"u:{idea}" for idea in ideas])

    def a_long_one(self, chat: int) -> int:
        """The chat's newest draw that has more places than fit in one message."""
        numbers = [n for n, message in self.telegram.sent.items() if message["chat"] == chat]
        others = SAYS[self.language[chat]][1]
        return next(n for n in reversed(numbers) if others in self.telegram.sent[n]["buttons"])

    def ask(self, chat: int, person: int, text: str) -> dict[str, Any]:
        before = len(self.telegram.sent)
        self.telegram.write(chat, person, text)
        self.telegram.wait(f"an answer to {text}", lambda: len(self.telegram.sent) > before)
        return self.telegram.sent[before + 1]

    def strangers(self) -> int:
        """Everything a stranger can do, then a draw in each chat on the list: the bot takes one thing after the other,
        so once the draws are there, it has seen the rest."""
        sent = len(self.telegram.sent)
        writes = [(STRANGER, STRANGER, text) for text in ("/start", "/draw", "/hike", "/trip", "/lang", "hello")]
        writes.append((STRANGE_GROUP, ANNA, "/draw"))  # not even a friend, in a group that isn't on the list
        for write in writes:
            self.telegram.write(*write)
        old = self.a_long_one(ANNA)
        buttons = [b["callback_data"] for b in self.telegram.sent[old]["buttons"].values() if "url" not in b]
        buttons += ["h", "x:h:hushan", "u:h:hushan", "x:s:R28:0:0", "t", "tx:R28:379000000A_000002:R28"]
        taps = {self.telegram.tap(chat, STRANGER, old, data) for chat in (STRANGER, STRANGE_GROUP) for data in buttons}
        self.draws(len(ALLOWED))
        assert len(self.telegram.sent) == sent + len(ALLOWED), "a stranger got a message"
        assert all(message["chat"] in ALLOWED for message in self.telegram.sent.values())
        assert not taps & self.telegram.answered.keys(), "a stranger's tap was answered"
        return len(writes) + len(taps)

    def restart(self, sky: str) -> None:
        """The bot starts again, in other weather."""
        self.outdoors.sky = sky
        runs = self.telegram.calls["getMe"]
        print("RESTART", flush=True)
        self.telegram.wait("the restart", lambda: self.telegram.calls["getMe"] > runs, 60)
        polls = self.telegram.calls["getUpdates"]
        self.telegram.wait("the bot, after its restart", lambda: self.telegram.calls["getUpdates"] > polls, 60)
        self.telegram.old = len(self.telegram.sent)

    def run(self) -> None:
        telegram = self.telegram
        telegram.wait("the bot", lambda: telegram.calls["getUpdates"] > 0, 60)
        assert not telegram.sent, "it wrote first"
        commands = ["draw", "hike", "trip", "lang", "start"]
        assert telegram.commands == {"": commands, "zh": commands}, telegram.commands

        started = time.monotonic()
        self.draws(DRAWS // 2)
        half = time.monotonic() - started
        self.draws(HIKES // 3, "/hike")
        fine, park = dict(self.days), {name for name, hike in self.hikes.items() if hike["park"]} - self.shut
        assert park & self.seen_hikes.keys() == park - self.named_by_the_park, "not each open one in the park came up"
        self.turn(ANNA, self.a_long_one(ANNA))
        self.turn(BEN, self.a_long_one(BEN))
        self.draws(TRIPS // 2 - SILENT_TRIPS, "/trip")
        asked_before, self.google.down = self.google.asked, True
        self.draws(SILENT_TRIPS, "/trip")
        assert self.google.asked - asked_before <= 2 * SILENT_TRIPS, "it asked a silent Google again"
        self.google.down = False
        by_google, googles_share = dict(self.trips), self.google.asked
        assert googles_share < FREE, googles_share
        sent = len(telegram.sent)
        excluded = self.exclude()
        self.exclude_everything(CARO)
        self.exclude_in_a_trip(BEN)
        climbs_excluded = self.exclude_in_a_climb()
        asked = len(telegram.sent) - sent
        for person, words in ((ANNA, f"🎲 大台北 {self.of} 個"), (BEN, f"🎲 Greater Taipei has {self.of}")):
            help = self.ask(person, person, "/start")
            assert help["text"].startswith(words), help["text"]
            assert [button["callback_data"] for button in help["buttons"].values()] == ["d", "h", "t"], help["buttons"]
            assert "data.gov.tw/dataset/7777" in help["html"] and "openstreetmap.org/copyright" in help["html"]
            assert "data.gov.tw/dataset/145689" in help["html"] and "opendata.cwa.gov.tw" in help["html"]
            assert "www.ymsnp.gov.tw" in help["html"], help["html"]
        assert self.ask(BEN, BEN, "/lang")["text"].startswith("好")
        self.language[BEN] = "zh"

        self.restart(STORM)
        forgotten = telegram.files.pop(next(iter(telegram.files)))
        started = time.monotonic()
        self.turn(ANNA, self.a_long_one(ANNA))  # its buttons are from before the restart, and so are the next five
        self.draws(DRAWS // 2 - 2 * len(ALLOWED))  # which also checks that Ben's Chinese and the last ones are kept
        half += time.monotonic() - started
        back = next(iter(excluded))
        said = self.press(GROUP, ANNA, excluded[back], UNDO)
        assert said == INCLUDED["zh"].format(back), said
        self.never["station"][GROUP].remove(back)
        assert self.check(excluded[back], "zh") == back
        others = self.strangers()  # with five more draws
        self.draws(TRIPS // 2, "/trip")
        assert self.google.asked == FREE, self.google.asked
        assert self.ask(BEN, BEN, "/lang")["text"].startswith("OK")
        self.language[BEN] = "en"
        self.seen_hikes.clear()
        self.draws(HIKES * 2 // 3, "/hike")

        self.restart(TYPHOON)
        self.no_hike("到後天都沒有合適的山", "No hike will do")
        self.restart(DOWN)
        self.no_hike("現在讀不到氣象署的預報", "I can't read the weather office's forecast")
        self.draws(len(ALLOWED))

        draws, places = sum(self.seen_stations.values()), len(self.seen_places)
        assert draws == DRAWS and sum(self.days.values()) == HIKES, (draws, self.days)
        assert len(telegram.sent) == DRAWS + HIKES + TRIPS + asked + 8, telegram.calls
        assert self.trips["none"] <= TRIPS // 20, self.trips
        assert not telegram.pictures, "a picture whose text never came"
        climbs = len(self.climbed)
        assert sum(self.maps.values()) == HIKES + climbs and telegram.calls["sendPhoto"] == HIKES + climbs + 1, (
            telegram.calls,
            self.maps,
        )
        without = HIKES // len(ALLOWED) + list(self.climbed.values()).count(NO_PICTURES)
        assert (self.maps["none"], self.maps["lost"]) == (without, 1), self.maps
        assert sum(self.climbs.values()) == climbs and climbs_excluded == bool(climbs), (self.climbs, climbs_excluded)
        hour = datetime.now(
            TAIPEI
        ).hour  # from two until five it's too late for a hike today, and too soon for tomorrow's
        assert climbs > TRIPS // 20 or 13 <= hour < 18, climbs
        assert telegram.uploads.pop(forgotten) == 2 and set(telegram.uploads.values()) == {1}, telegram.uploads.values()
        open_ = self.hikes.keys() - self.shut - self.named
        assert self.seen_hikes.keys() == open_, f"never drawn: {open_ - self.seen_hikes.keys()}"
        report("1,000 stations", f"in {len(ALLOWED)} chats: none repeated one of its chat's last {REMEMBERED}")
        report("Which", f"{len(self.seen_stations)} of the {len(self.stations)} came up")
        report("Places", f"{places} of the {len(self.places)} came up, all within 15 minutes on foot")
        report(
            "Closed",
            f"none of the {len(self.closed)} that the sources mark as closed: {'、'.join(sorted(self.closed))}",
        )
        report("Other places", "each place of a station comes once, in the same message")
        report(
            f"{HIKES} hikes",
            f"none repeated one of its chat's last {HIKES_REMEMBERED}; all {len(open_)} open ones came up",
        )
        report(
            "Maps",
            f"{self.maps['with the text']} hikes with their own in the message, {self.maps['before the text']} with it "
            f"just before a long text, and {self.maps['none']} without, in the group that forbids pictures",
        )
        report(
            "Sent once",
            f"{len(telegram.uploads)} maps went to Telegram once, also over the restarts, and the one it forgot twice; "
            f"the bot waited {SLOW} s for the answer to the first, and where one got lost, the text came alone",
        )
        report("In fine weather", f"{fine.get(0, 0)} for today and {fine.get(1, 0)} for tomorrow, all down before dark")
        report("In storms", "thunder today and tomorrow noon: each hike is for tomorrow, and down by noon")
        report("In a typhoon", "no hike, and none while the forecast can't be read; stations still come up")
        report(
            "Closed trails", f"never {'、'.join(sorted(self.shut | self.named))}; each message says that nobody checked"
        )
        report(
            "The park",
            f"never {'、'.join(self.named_by_the_park)}, which its notice names; when it didn't answer, its "
            f"{len(park)} open hikes came up, and each message said so",
        )
        report(
            "Not for us",
            "8 stations, 12 places and 5 hikes: gone from that chat only, also after the restarts, until the undo",
        )
        report(
            f"{TRIPS} half days",
            f"at {len(self.seen_trips)} stations, {self.trips['with a restaurant']} with a restaurant and "
            f"{self.trips['with a night market']} with a night market; none had a place that Google calls closed, and "
            f"{self.trips['none']} times all was closed",
        )
        report(
            "With a hike",
            f"{climbs} of them, on {len(self.climbs)} hikes; {self.trips['with a hike and a restaurant']} "
            "have a restaurant that is open between the hike and the last bus home",
        )
        report(
            "Google",
            f"{by_google['by Google']} half days took {googles_share} questions; at {FREE} it got no more, also after "
            f"the restart; then, and while it was down, {self.trips['unchecked']} said that nobody checked the hours",
        )
        report("Languages", "Chinese or English as each person's Telegram, or as they chose; the Chinese name always")
        report("Strangers", f"{others} messages and taps from two chats that aren't on the list: no answer to any")
        report("Three restarts", "it kept the last stations, hikes and languages; buttons on old messages still work")
        report("No way out", "the bot's network reached only the stand-ins")
        report("Speed", f"{half / (DRAWS - 2 * len(ALLOWED)) * 1000:.0f} ms a station")


def no_way_out() -> bool:
    for host in ("data.gov.tw", "1.1.1.1"):
        try:
            socket.create_connection((host, 443), 2).close()
            return False
        except OSError:
            pass
    return True


def inside() -> int:
    telegram, outdoors, maps = Telegram(), Outdoors(), Maps()
    serve(telegram, outdoors, maps)
    try:
        assert no_way_out(), "the bot's network reaches the internet"
        Proof(telegram, outdoors, maps).run()
    except AssertionError, KeyError, StopIteration:
        print("WRONG\n" + traceback.format_exc(), flush=True)
        return 1
    print("DONE", flush=True)
    time.sleep(60)  # the script outside looks at the bot's log, and then removes both
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(inside() if sys.argv[1:] == ["inside"] else outside())
