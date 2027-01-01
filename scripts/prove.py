"""Proves that the bot does what docs/features/ says: 1,000 stations, 750 hikes with their maps in all weathers, 500
half days, some with a hike, each of the 155 stations by choice and by name, with the nearest hike and half day, buttons
that are gone, the whitelist, strangers, restarts, and no data sources.

    uv run --no-sync python scripts/prove.py

It builds the image and starts it as staging does, on a Docker network with no way out. A stand-in for Telegram, the
weather office, the notices of Taipei, the national park and the scenic area, New Taipei's list of closed trails, and
Google (this same file, in a second container) writes and taps as people would, and checks every answer against
places.json and hikes.json. It needs Docker, no token or key, and about a minute once the image's base is there. It
exits with 1 if anything is wrong."""

import contextlib
import html
import json
import random
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
from collections import Counter, deque
from collections.abc import Callable, Collection
from datetime import UTC, date, datetime, timedelta, timezone
from email import message_from_bytes
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "123456:proof-of-the-first-piece"
DRAWS, REMEMBERED = 1000, 20
HIKES, HIKES_REMEMBERED = 750, 10
BLIND = 50  # of the hikes, those while the bot can't read New Taipei's forecast
TRIPS, SILENT_TRIPS, FREE = 500, 10, 1000  # half days, those while Google is down, and the questions it may get
KEY = "a-key-for-the-proof"

ANNA, BEN, CARO = 1001, 1002, 1003  # the owner and two friends, each in a private chat with the bot
GROUP, OTHER_GROUP = -1001234567890, -2002  # and two groups, everyone in them
ALLOWED = (ANNA, BEN, CARO, GROUP, OTHER_GROUP)  # once Anna has let them in
DORA = 1004  # is in the first group, and not on the whitelist
NO_PICTURES = OTHER_GROUP  # it forbids them
SLOW = 6  # seconds until the answer to the first picture: the bot's library waits 5 for any other
STRANGER, STRANGE_GROUP = 6666, -7777
TELEGRAMS = {ANNA: "zh-hant", BEN: "en", CARO: None, DORA: None, STRANGER: "zh-hant"}  # each one's language there
NAMES = {ANNA: "Anna", BEN: "Ben & <Co>", CARO: "小卡", DORA: "Dora", STRANGER: "Someone"}
NAMES |= {GROUP: "爬山團", OTHER_GROUP: "吃飯團", STRANGE_GROUP: "Others"}
THE_BOT = {"id": 1, "is_bot": True, "first_name": "Proof", "username": "proof_bot"}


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
            "OWNER_TELEGRAM_ID": f"{ANNA}",
            "TELEGRAM_API_URL": "http://telegram:8081",
            "WEATHER_URL": "http://telegram:8081",
            "NOTICES_URL": "http://telegram:8081/notices",
            "PARK_URL": "http://telegram:8081/park",
            "SCENIC_URL": "http://telegram:8081/scenic",
            "CLOSURES_URL": "http://telegram:8081/closures",
            "GOOGLE_MAPS_API_KEY": KEY,
            "GOOGLE_URL": "http://telegram:8081",
        }
        as_staging = ["--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "-v", f"{name}:/data", "--network", name]
        environment = [part for key, value in settings.items() for part in ("-e", f"{key}={value}")]
        docker("run", "-d", "--name", bot, *as_staging, *environment, image)
        assert inside.stdout is not None
        for line in inside.stdout:
            if line.startswith("RESTART"):
                docker("exec", bot, "sh", "-c", "rm /data/backups/*.db")  # as if it was another day's
                docker("restart", bot)
            elif line.startswith("DONE"):  # before the stand-in goes, which the bot would log as an error
                return look_at_the_log(docker("logs", bot), health(bot), docker("exec", bot, "python", "-c", COPY))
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


COPY = """  # what the day's copy of the database has, by table
import pathlib, sqlite3
[copy] = pathlib.Path("/data/backups").iterdir()
db = sqlite3.connect(copy)
whole = db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
rows = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("drawn", "plans", "done", "whitelist")]
print("whole" if whole and all(rows) else f"not whole: {rows}")"""


def look_at_the_log(log: str, health: str, copy: str) -> int:
    named = [int(chat) for chat in re.findall(r"Chat (-?\d+) \(\w+\) isn't on the whitelist", log)]
    runs = log.count("Application started")
    fine = {
        "it's healthy": health == "healthy",
        "no token or key in it": TOKEN not in log and KEY not in log,
        "whoever isn't on the whitelist named once a run": sorted(named)
        == sorted((BEN, CARO, GROUP, OTHER_GROUP, STRANGER, STRANGE_GROUP)),
        "no errors": "ERROR" not in log and "Traceback" not in log,
        "four restarts": runs == 5,
        "a copy of the database at each start, the last one whole": log.count("The day's copy") == 5
        and copy.strip() == "whole",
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
        self.commands: dict[tuple[int, str], list[str]] = {}  # by the chat they are for, or 0 for all, and the language
        self.known: set[int] = set()  # the chats where somebody has written or tapped: a bot can't find any other

    def answer(self, method: str, given: dict[str, str], picture: bytes) -> Any:
        with self.changed:
            self.calls[method] += 1
            self.changed.notify_all()
            if method == "getMe":
                return THE_BOT
            if method == "getUpdates":
                while self.updates and self.updates[0]["update_id"] < int(given.get("offset", 0)):
                    self.updates.popleft()
                self.changed.wait_for(lambda: bool(self.updates), float(given.get("timeout", 0)))
                return list(self.updates)[:100]
            if method == "deleteWebhook":
                if given.get("drop_pending_updates") == "true":
                    self.updates.clear()
                return True
            scope = json.loads(given.get("scope", "{}"))
            chat = int(given.get("chat_id", scope.get("chat_id", 0)))
            if chat and chat not in self.known:
                raise Refused("chat not found")
            if method == "setMyCommands":
                names = [command["command"] for command in json.loads(given["commands"])]
                self.commands[chat, given.get("language_code", "")] = names
                return True
            if method == "getChat":
                gifts = (
                    "unlimited_gifts",
                    "limited_gifts",
                    "unique_gifts",
                    "premium_subscription",
                    "gifts_from_channels",
                )
                more = {
                    "accent_color_id": 0,
                    "max_reaction_count": 11,
                    "accepted_gift_types": dict.fromkeys(gifts, True),
                }
                return {**chat_of(chat), **more}
            if method == "answerCallbackQuery":
                assert len(given.get("text", "")) <= 200
                self.answered[given["callback_query_id"]] = given.get("text", "")
                return True
            if method == "sendPhoto":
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
            if method == "deleteMessage":
                number = int(given["message_id"])
                if self.sent[number].get("gone"):
                    raise Refused("message to delete not found")
                self.sent[number] = {"chat": chat, "text": "", "html": "", "buttons": {}, "rows": []}
                self.sent[number]["gone"] = True
                self.changed.notify_all()
                return True
            if method in ("sendMessage", "sendPhoto", "editMessageText", "editMessageReplyMarkup"):
                number = len(self.sent) + 1 if method.startswith("send") else int(given["message_id"])
                if method == "editMessageReplyMarkup":
                    message = {**self.sent[number], "buttons": buttons_of(given), "rows": rows_of(given)}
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
                shown = {"photo": [size]} if method == "sendPhoto" else {"text": "x"}
                return {"message_id": number, "date": 1_798_000_000, "chat": chat_of(chat), **shown}
        raise AssertionError(f"the bot called {method}, which this stand-in doesn't know")

    def write(self, chat: int, person: int, text: str, to: int | None = None) -> None:
        """Somebody writes a message, perhaps as a reply: `to` one of the bot's by its number, or with 0 to another
        person's."""
        said: dict[str, Any] = {"message_id": 10**6, "date": 1_798_000_000, "text": text}
        if text.startswith("/"):
            said["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        if to is not None:
            before = self.sent[to] if to else {"text": "x"}
            says = {"caption" if "picture" in before and not before["apart"] else "text": before["text"]}
            by = {"message_id": to or 10**5, "date": 1_798_000_000, "from": THE_BOT if to else who(BEN)}
            said["reply_to_message"] = {**by, **says, "chat": chat_of(chat)}
        self._happens(chat, {"message": {**said, "chat": chat_of(chat), "from": who(person)}})

    def tap(self, chat: int, person: int, message: int, data: str) -> str:
        tap = uuid.uuid4().hex
        given: dict[str, Any] = {"date": 0} if message <= self.old else {"date": 1_798_000_000, "text": "x"}
        if message > self.old and (rows := self.sent[message]["rows"]):
            given["reply_markup"] = {"inline_keyboard": rows}
        on = {"message_id": message, "chat": chat_of(chat), **given}
        tapped = {"id": tap, "from": who(person), "chat_instance": "1", "data": data, "message": on}
        self._happens(chat, {"callback_query": tapped})
        return tap

    def _happens(self, chat: int, update: dict[str, Any]) -> None:
        with self.changed:
            self.known.add(chat)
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
    forbids them, or one that it no longer has, and to anything about somebody who has never pressed START."""


def as_telegram_takes_it(given: dict[str, str], where: str, most: int) -> dict[str, Any]:
    """A message as people see it, if Telegram would accept it."""
    text = given[where]
    bare = re.sub(r'</?(?:b|i|a|code)(?: href="[^"]*")?>', "", text)
    assert given["parse_mode"] == "HTML" and "<" not in bare and ">" not in bare, f"not Telegram's HTML: {text}"
    assert 0 < len(html.unescape(bare)) <= most, f"{len(html.unescape(bare))} characters: {text}"
    return {
        "chat": int(given["chat_id"]),
        "html": text,
        "text": html.unescape(bare),
        "buttons": buttons_of(given),
        "rows": rows_of(given),
    }


def rows_of(given: dict[str, str]) -> list[list[dict[str, Any]]]:
    return json.loads(given["reply_markup"])["inline_keyboard"] if "reply_markup" in given else []


def buttons_of(given: dict[str, str]) -> dict[str, dict[str, Any]]:
    """By what they say, but for those that only fill the calendar."""
    rows = rows_of(given)
    assert all(button["text"].strip() for row in rows for button in row), rows
    assert all(len(row) <= 8 for row in rows) and sum(map(len, rows)) <= 100, f"too many buttons for Telegram: {rows}"
    rows = [[button for button in row if button.get("callback_data") != "x"] for row in rows]
    buttons = {button["text"]: button for row in rows for button in row}
    for button in buttons.values():
        assert sum(does in button for does in ("url", "callback_data", "copy_text")) == 1, button
        assert len(button.get("callback_data", "").encode()) <= 64, button
    assert len(buttons) == sum(map(len, rows)), f"two buttons say the same: {rows}"
    return buttons


def chat_of(chat: int) -> dict[str, Any]:
    if chat > 0:
        return {"id": chat, "type": "private", "first_name": NAMES[chat]}
    return {"id": chat, "type": "supergroup" if chat < -(10**12) else "group", "title": NAMES[chat]}


def who(person: int) -> dict[str, Any]:
    language = {"language_code": TELEGRAMS[person]} if TELEGRAMS[person] else {}
    return {"id": person, "is_bot": False, "first_name": NAMES[person], **language}


# ---- Inside: the stand-in for the weather office, the notices and the list of closed trails ----

TAIPEI = timezone(timedelta(hours=8))
TAIPEI_CITY, NEW_TAIPEI = "臺北市", "新北市"
FINE, STORM, HALF, TYPHOON, DOWN = "fine", "storm", "half", "typhoon", "down"
WORST = "臺北市中山區"  # where a storm stays all the days: the hikes there must not come up
# For New Taipei only, and not in a STORM. Its hikes say so, but one with ropes must not come up. Taipei's still do.
WIND = "陸上強風特報"
NEW_NOTICE = "天母古道與貴子坑封閉"  # from two days ago: these hikes must not come up
OLD_NOTICE = "虎山步道 <施工>"  # from three weeks ago: the hike comes up, with the notice
PARKS_NEW_NOTICE = "中正山步道封閉"  # the same in the national park, whose words for a hike are others
PARKS_OLD_NOTICE = "坪頂古圳步道 <修繕>" + "，部分路段請改道" * 20  # too long to go under a picture in English
PARKS_OTHERS = "竹子湖的故事館閉館"  # a museum: the hike of that name comes up, without the notice
PARK_PAGE = "https://www.ymsnp.gov.tw/ch/titlelist/news"
# The scenic area's. Its own name has the hill in it.
FESTIVAL = ("觀音觀鷹", "北海岸及觀音山國家風景區管理處邀您登硬漢嶺")  # new, but nothing is closed: the hike comes up
BEACH = ("沙灘封閉", "北海岸及觀音山國家風景區管理處因風浪大關閉沙灘")  # new and closed, but elsewhere: the same
ROCKS = ("楓櫃斗湖步道 <落石>", "")  # from three weeks ago: the hike comes up, with the notice
SLIDE = ("硬漢嶺步道崩塌", "")  # from two days ago, but only in a STORM: then the hike must not come up
SCENIC_PAGE = "https://www.northguan-nsa.gov.tw/user"
# New Taipei's list, a line for each of five districts.
SHUT_THERE = "鳶山步道崩塌，暫停開放"  # without an end: the hike must not come up
ENDING = "大同山步道封閉至"  # today: the hike comes up only for tomorrow
ENDED = "孫龍步道暫時封閉至"  # yesterday: the hike comes up, with these words
BESIDE = "和美山步道部分路段封閉（藍線，綠線不受影響）"  # the hike takes the green line: it comes up, with these words
ELSEWHERE = "獅頭山公園的步道封閉"  # not where the hikes are that go over 獅頭山: they come up, without these words
LIST = {"三峽區": SHUT_THERE, "樹林區": ENDING, "鶯歌區": ENDED, "新店區": BESIDE, "金山區": ELSEWHERE}
LIST_PAGE = "https://newtaipei.travel/zh-tw/news/detail/1480"


class Outdoors:
    """opendata.cwa.gov.tw's files, the feeds of www.geo.gov.taipei and www.northguan-nsa.gov.tw, the list of
    www.ymsnp.gov.tw and the page of newtaipei.travel, in the weather that `sky` says. In a STORM it thunders all of
    today, and tomorrow from noon on, but in one district on all the days, and the park and New Taipei's page don't
    answer. It's as when it's FINE in the HALF, but New Taipei's forecast doesn't answer. In a TYPHOON there's a warning
    until the fourth day."""

    def __init__(self) -> None:
        self.sky = FINE

    def answer(self, path: str) -> bytes:
        if self.sky == DOWN:
            return b""
        now = datetime.now(TAIPEI)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if path == "/Forecast/F-D0047-061.json":
            return json.dumps(self._forecast(TAIPEI_CITY, now, midnight)).encode()
        if path == "/Forecast/F-D0047-069.json":
            return b"" if self.sky == HALF else json.dumps(self._forecast(NEW_TAIPEI, now, midnight)).encode()
        if path == "/Warning/W-C0033-001.json":
            until = {"startTime": midnight.isoformat(), "endTime": (midnight + timedelta(days=4)).isoformat()}
            typhoon = {"info": {"phenomena": "陸上颱風", "significance": "警報"}, "validTime": until}
            wind = {"info": {"phenomena": WIND[:-2], "significance": WIND[-2:]}, "validTime": until}
            here = {TAIPEI_CITY: None, NEW_TAIPEI: None if self.sky == STORM else {"hazards": wind}}
            if self.sky == TYPHOON:
                here = {city: {"hazards": typhoon} for city in here}
            places = [{"locationName": city, "hazardConditions": hazards} for city, hazards in here.items()]
            return json.dumps({"cwaopendata": {"dataset": {"location": places}}}).encode()
        if path == "/closures":
            return b"" if self.sky == STORM else self._list(now.date()).encode()
        if path == "/park":
            return b"" if self.sky == STORM else json.dumps(self._park(now)).encode()
        if path == "/scenic":
            return self._scenic(now.date()).encode()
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

    def _scenic(self, today: date) -> str:
        """The scenic area's feed: days without an hour, HTML in the text, and addresses that are still http."""
        rows = [(FESTIVAL, 1), (BEACH, 1), (ROCKS, 21), *([(SLIDE, 2)] if self.sky == STORM else [])]
        page = html.escape(f"{SCENIC_PAGE}/Article.aspx?Lang=1&SNo=".replace("https", "http"))
        items = "".join(
            f"<item><title>{html.escape(title)}</title><link>{page}{number}</link>"
            f"<description><![CDATA[<p>{text}</p>]]></description>"
            f"<PubDate>{today - timedelta(days=days)}</PubDate></item>"
            for number, ((title, text), days) in enumerate(rows, 1)
        )
        return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>{items}</channel></rss>'

    def _list(self, today: date) -> str:
        """New Taipei's page, which mixes line breaks with lists."""

        def day(before: int) -> str:
            then = today - timedelta(days=before)
            return f"{then.year - 1911}年{then.month}月{then.day}日"

        lines = {**LIST, "樹林區": ENDING + day(0), "鶯歌區": ENDED + day(1)}
        (first, line), *more = lines.items()
        others = "".join(f"<br> 【{district}】<ol><li>{line}</ol>" for district, line in more)
        page = f"<section class=manual-script-blk><p>【{first}】<br> 1.{line}<br> {others}</p></section>"
        return f"<!DOCTYPE html><html><meta charset=utf-8><section><h1>步道封閉</h1></section>{page}</html>"

    def _forecast(self, city: str, now: datetime, midnight: datetime) -> dict[str, Any]:
        hikes = json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))["hikes"]
        districts = {district for hike in hikes for district in hike["districts"] if district.startswith(city)}
        places = [
            {"LocationName": one.removeprefix(city), "WeatherElement": self._district(one, midnight)}
            for one in districts
        ]
        locations = {"LocationsName": city, "Location": places}
        dataset = {"DatasetInfo": {"IssueTime": now.isoformat()}, "Locations": locations}
        return {"cwaopendata": {"Dataset": dataset}}

    def _district(self, name: str, midnight: datetime) -> list[dict[str, Any]]:
        rain, weather = [], []
        for hour in range(0, 96, 3):
            start = midnight + timedelta(hours=hour)
            slot = {"StartTime": start.isoformat(), "EndTime": (start + timedelta(hours=3)).isoformat()}
            storm = self.sky == STORM and (hour < 24 or 36 <= hour < 48 or name == WORST)
            rain.append({**slot, "ElementValue": {"ProbabilityOfPrecipitation": "60" if storm else "10"}})
            weather.append({**slot, "ElementValue": {"Weather": "短暫陣雨或雷雨" if storm else "多雲"}})
        return [{"ElementName": "3小時降雨機率", "Time": rain}, {"ElementName": "天氣現象", "Time": weather}]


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
    "en": (
        ["🎲 Another hike", "🗺 The route", "🚇 Getting there"],
        "Nobody checked if",
        ("Today, ", "tomorrow, "),
    ),
}
SAYS_OF_A_DAY = {
    "zh": {
        "plan": "📅 排日期",
        "which": "哪一天去？",
        "not then": "不適合",
        "far": "我沒有預報",
        "none": "沒有合適的山",
    },
    "en": {
        "plan": "📅 Plan a day",
        "which": "hich day?",
        "not then": " won't do for ",
        "far": "too far ahead for my forecast",
    },
}
SHOWN, WAITS = 30, 30  # plans in the list, and the days that one stays after its own
SAYS_OF_PLANS = {
    "zh": {
        "keep": "📌 加入計畫",
        "kept": "📌 加入計畫了",
        "move": "📅 換日期",
        "change": "✏️ 改計畫",
        "how": "再按 ✅，計畫才會改",
        "instead": "✅ {}改成這個",
        "places": "✅ 改去這些景點",
        "changed": "✅ 改好了。",
        "leave it": "↩️ 不改了",
        "since": "這個計畫已經改過、取消，或記成去過了",
        "cancel": "❌ 取消計畫",
        "cancelled": "❌ 取消了。",
        "undo": "↩️ 已取消 · 復原",
        "see": "📌 看所有計畫",
        "line": "💬 傳到 LINE",
        "title": "📌 計畫",
        "none": "📌 還沒有計畫。在任何點子下面按「排日期」選一天，就會記在這裡。",
        "more": "……還有 {} 個，日子更晚。",
        "hint": "點一個計畫，看最新的預報、改計畫、取消，或記下去過了。",
        "gone": "❔ 資料裡已經沒有的點子",
        "over": "那天已經過了。",
        "went": "🏁 去過了",
        "not": "❌ 沒去",
        "later": "📅 改天再去",
        "ask": "去了嗎？",
        "noted": "🏁 記下來了。",
        "undo it": "↩️ 去過了 · 復原",
        "been": "🏁 去過了，上次是 {}",
        "badges": "🏅 看成就",
        "new": "🏅 新徽章：",
    },
    "en": {
        "keep": "📌 Add to plans",
        "kept": "📌 Added",
        "move": "📅 Change the day",
        "change": "✏️ Change the plan",
        "how": "The plan changes once you tap ✅",
        "instead": "✅ This instead of {}",
        "places": "✅ These places instead",
        "changed": "✅ Changed.",
        "leave it": "↩️ Keep it as it is",
        "since": "This plan has been changed, cancelled or done since",
        "cancel": "❌ Cancel the plan",
        "cancelled": "❌ Cancelled.",
        "undo": "↩️ Cancelled · undo",
        "see": "📌 See all plans",
        "line": "💬 Send on LINE",
        "title": "📌 Plans",
        "none": "📌 No plans yet. Tap “Plan a day” under any idea and choose one, and it's kept here.",
        "more": "… and {} more, for later days.",
        "hint": "Tap a plan for the newest forecast, to change or cancel it, or to say that you went.",
        "gone": "❔ An idea that is no longer in my data",
        "over": "That day is over.",
        "went": "🏁 Been there",
        "not": "❌ Didn't go",
        "later": "📅 Go another day",
        "ask": "Did you go?",
        "noted": "🏁 Noted.",
        "undo it": "↩️ Been there · undo",
        "been": "🏁 You've been here, last on {}",
        "badges": "🏅 See your badges",
        "new": "🏅 New: ",
    },
}
SAYS_OF_THE_PARK = {
    "zh": ("有一段在陽明山國家公園，也請看園方的公告", "（我現在讀不到）。", "（近半年的沒提到這些步道）。"),
    "en": (
        "Part of it is in Yangmingshan National Park: look at the park's notices too",
        " (I can't read them right now).",
        " (none of the last six months mentions it).",
    ),
}
SAYS_OF_THE_HILL = {
    "zh": ("這裡是國家風景區，也請看管理處的公告。", " 有一則提到這裡："),
    "en": ("It's in a national scenic area: look at its notices too. ", " mentions it: "),
}
SAYS_OF_THE_LIST = {
    "zh": (
        "新北市的步道封閉資訊",
        "有一段在新北市，也請看",
        "（我現在讀不到）。",
        "（上面沒有這裡）。",
        "封閉的路段不在這條路上",
    ),
    "en": (
        "New Taipei's list of closed trails",
        "Part of it is in New Taipei: look at ",
        " (I can't read it right now).",
        " (this one isn't on it).",
        "The closed part isn't on this hike.",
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
        "none": "看了幾站",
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
        "none": "I looked at a few stations",
        "googled": "Hours and restaurants are from Google Maps",
        "with a hike": "⛰️ Half a day at ",
        "after": "🍜 After the hike: ",
        "eat at": "something to eat near {}",
        "last": "the last leaves its terminal at {}",
    },
}
SAYS_OF_A_CHOICE: dict[str, dict[str, Any]] = {  # of half days (t) and hikes (h)
    "zh": {
        "choose": "🚇 選一站",
        "lines": "🚇 選一條線，或回覆站名，例如 頂溪：",
        "which": "🚇 是哪一站？",
        "similar": "🚇 沒有這一站。你是說：",
        "none": "🚇 沒有這一站。可以打站名或編號",
        "stations": "選一站。",
        "back": "⬅️ 其他路線",
        "own": {"t": "🧭 半日遊", "h": "⛰️ 爬山"},
        "nearest": {"t": "🧭 最近的半日遊", "h": "⛰️ 最近的山"},
        "further": {"t": "🧭 再遠一點", "h": "⛰️ 再遠一點"},
        "nothing": "走路 15 分鐘內沒有特別推薦的景點。",
        "from": "🚇 從{}：",
        "go": "去：",
        "ride": r"(\d+) 站(?:，轉乘 (\d+) 次)?",
        "instead": r"本來是(.+)，但(.+)。",
        "closed": "步道還沒開放",
        "noticed": "步道剛有公告",
        "unread": "我現在讀不到那裡的天氣預報",
        "weather": "這三天天氣都不合適",
        "not then": "這段時間沒有適合的景點",
    },
    "en": {
        "choose": "🚇 Choose a station",
        "lines": "🚇 Choose a line, or reply with a station's name, such as Dingxi:",
        "which": "🚇 Which station?",
        "similar": "🚇 There's no such station. Did you mean:",
        "none": "🚇 There's no such station. Send its name",
        "stations": "Choose a station.",
        "back": "⬅️ Other lines",
        "own": {"t": "🧭 Half a day here", "h": "⛰️ Hike here"},
        "nearest": {"t": "🧭 Nearest half day", "h": "⛰️ Nearest hike"},
        "further": {"t": "🧭 A bit farther", "h": "⛰️ A bit farther"},
        "nothing": "There's no place that I'd recommend within 15 minutes on foot.",
        "from": "🚇 From {}: ",
        "go": "Go: ",
        "ride": r"(\d+) stops?(?:, (\d+) changes?)?",
        "instead": r"It would have been (.+), but (.+)\.",
        "closed": "the trail is still closed",
        "noticed": "its trail has a new notice",
        "unread": "I can't read the forecast there right now",
        "weather": "the weather won't do on any of these three days",
        "not then": "nothing there suits that time",
    },
}
CODE = "https://github.com/waweiwoowu/adventopia"
SAYS_OF_THE_WHITELIST = {
    "zh": {
        "id": "你的 Telegram ID 是 {}。",
        "copy": "📋 複製我的 ID",
        "welcome": "✅ 開通了，可以用了！\n\n🎲 大台北",
        "nobody": "除了你，還沒有別人能用。",
        "in": "✅ {} 可以用了，我也告訴對方了。",
        "unseen": "✅ {} 在白名單上了，但我還不能傳訊息給對方。請對方打開 t.me/proof_bot 按 START。",
        "already": "{} 本來就能用。",
        "off": "❌ {} 不在白名單上了。",
        "not on it": "{} 不在白名單上。",
        "no id": "這不是 Telegram ID。",
        "google": "下面打 ✅ 的人，能用你的 Google 金鑰查營業時間。點名字就能開關。",
    },
    "en": {"id": "Your Telegram id is {}.", "copy": "📋 Copy my id", "welcome": "✅ You're in!\n\n🎲 Greater Taipei"},
}
# What only old messages still have: 🚫 不適合我們, and the buttons that came after it.
COUNTS = {
    "zh": {
        "⛰️": "{of} 座山爬過 {so_far} 座",
        "🧗": "一共爬升 {so_far} 公尺",
        "🚇": "{of} 站去過 {so_far} 站",
        "🗺": "{of} 條線去過 {so_far} 條",
    },
    "en": {
        "⛰️": "{so_far} of {of} hikes",
        "🧗": "{so_far} m up in all",
        "🚇": "{so_far} of {of} stations",
        "🗺": "{so_far} of {of} lines",
    },
}
BADGES = {  # how many it takes of each, and what it's called
    "⛰️": {1: ("第一座山", "First hike")} | {n: (f"{n} 座山", f"{n} hikes") for n in (5, 10, 20, 30)},
    "🧗": {
        508: ("台北 101 的高度", "As high as Taipei 101"),
        1120: ("七星山的高度", "As high as Mt. Qixing"),
        3952: ("玉山的高度", "As high as Yushan"),
        8849: ("聖母峰的高度", "As high as Mount Everest"),
    },
    "🚇": {1: ("第一站", "First station")} | {n: (f"{n} 站", f"{n} stations") for n in (5, 10, 25, 50, 100)},
    "🗺": {n: (f"{n} 條線", f"{n} lines") for n in (5, 10)},
}
OLD_BUTTONS = ["n:R28:7:0", "x:s:R28:7:0", "u:s:R28:7:0", "x:p:R28:7:0:379000000A_000002", "x:h:hushan", "u:h:hushan:t"]
OLD_BUTTONS += [f"t{sign}:R28:379000000A_000002+Q1" for sign in "nb"] + ["tx:R28:379000000A_000002:R28", "tu:R28:Q1:Q1"]
NO_LONGER = {"zh": "「不適合我們」已經拿掉了", "en": "“Not for us” is gone"}


def in_words(day: date, language: str, soon: bool = True) -> str:
    """As the bot must say it, unless `soon` is off with a word such as tomorrow."""
    ahead = (day - datetime.now(TAIPEI).date()).days if soon else 99
    if language == "zh":
        near = {-1: "昨天 ", 0: "今天 ", 1: "明天 ", 2: "後天 "}.get(ahead, "")
        return f"{near}{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"
    return {-1: "Yesterday, ", 0: "Today, ", 1: "Tomorrow, "}.get(ahead, "") + f"{day:%A} {day.day} {day:%B}"


def along(one: list[str], other: list[str]) -> int | None:
    """The stops between two stations on the same line, by their numbers. None if they aren't on the same, or if it's a
    branch, whose numbers are its own."""

    def numbers(codes: list[str]) -> dict[str, int]:
        plain = [re.fullmatch(r"(?!O5\d|V2\d)([A-Z]+)(\d+)", code) for code in codes]  # and so not R22A
        return {code[1]: int(code[2]) for code in plain if code is not None}

    ours, theirs = numbers(one), numbers(other)
    return min((abs(ours[line] - theirs[line]) for line in ours.keys() & theirs.keys()), default=None)


class Proof:
    def __init__(self, telegram: Telegram, outdoors: Outdoors, google: Maps) -> None:
        self.telegram, self.outdoors, self.google = telegram, outdoors, google
        data = json.loads(files("adventopia").joinpath("places.json").read_text(encoding="utf-8"))
        self.stations: dict[str, Any] = {station["name"]: station for station in data["stations"]}
        self.places = {place["id"]: place for place in data["places"]}
        self.closed = {name for _, name in data["closed"]}
        walks = {name: [self.places[id] for id, _ in station["walks"]] for name, station in self.stations.items()}
        self.worth = {name for name, near in walks.items() if sum(place["stars"] - 1 for place in near) >= 2}
        self.half_days = {  # one place makes one with a meal, but a night market is the meal
            name for name in self.worth if len(walks[name]) > 1 or walks[name][0]["kind"] != "night market"
        }
        hikes = json.loads(files("adventopia").joinpath("hikes.json").read_text(encoding="utf-8"))["hikes"]
        self.hikes = {hike["name"]: hike for hike in hikes}
        self.shut = {hike["name"] for hike in hikes if hike["closed"] > f"{self.today()}"}  # tomorrow too
        self.named = {hike["name"] for hike in hikes if any(word in NEW_NOTICE for word in hike["notices"])}
        self.named_by_the_park = {
            hike["name"] for hike in hikes if any(word in PARKS_NEW_NOTICE for word in hike["park"])
        }
        assert (len(self.named), len(self.named_by_the_park)) == (2, 1), (self.named, self.named_by_the_park)
        self.on_the_hill = {hike["name"] for hike in hikes if hike["scenic"]}
        assert self.on_the_hill == {"觀音山硬漢嶺"}, self.on_the_hill
        self.over_there = {hike["name"] for hike in hikes if any(NEW_TAIPEI in one for one in hike["districts"])}
        self.listed = {  # by name, the line of New Taipei's list
            hike["name"]: line
            for hike in hikes
            for district, line in LIST.items()
            if NEW_TAIPEI + district in hike["districts"] and any(word in line for word in hike["closures"])
        }
        assert sorted(self.listed.values()) == sorted([SHUT_THERE, ENDING, ENDED, BESIDE]), self.listed
        self.shut_there = {name for name, line in self.listed.items() if line == SHUT_THERE}
        self.flooded = {hike["name"] for hike in hikes if WORST in hike["districts"]}
        self.roped = {hike["name"] for hike in hikes if hike["note"]} & self.over_there
        self.own = {  # by station, the hikes that begin or end there
            name: {hike["name"] for hike in hikes if station["codes"] in (hike["start"]["codes"], hike["end"]["codes"])}
            for name, station in self.stations.items()
        }

        self.recent = {
            "/draw": {chat: deque[str](maxlen=REMEMBERED) for chat in ALLOWED},
            "/hike": {chat: deque[str](maxlen=HIKES_REMEMBERED) for chat in ALLOWED},
        }
        self.recent["/trip"] = self.recent["/draw"]  # a half day counts as a draw of its station
        self.last: dict[tuple[str, int], int] = {}  # each chat's last station and last hike
        self.language = {ANNA: "zh", BEN: "en", CARO: "zh", DORA: "zh", STRANGER: "zh"}
        self.whitelist: dict[int, bool] = {}  # whom Anna let in, in that order, and whether they may ask Google
        self.unasked = False  # while a half day is for somebody who may not
        self.seen_stations: Counter[str] = Counter()
        self.seen_places: Counter[str] = Counter()
        self.seen_hikes: Counter[str] = Counter()
        self.seen_trips: Counter[str] = Counter()  # their stations
        self.climbs: Counter[str] = Counter()  # and the hikes of the others
        self.climbed: dict[int, int] = {}  # by number, those half days' chats
        self.trips: Counter[str] = Counter()  # what there was in them
        self.days: Counter[int] = Counter()  # how far ahead the hikes were
        self.seen_on_the_list: Counter[str] = Counter()  # the hikes that came with a line of New Taipei's list
        self.maps: Counter[str] = Counter()  # where the hikes' pictures were
        self.others = 0  # messages that nobody drew
        self.cards: dict[str, int] = {}  # by number, the message of each station that somebody chose
        self.chosen: dict[str, Counter[int]] = {"t": Counter(), "h": Counter()}  # what came near those, by chat
        self.passed: Counter[str] = Counter()  # why a nearer one didn't come
        self.planned: dict[str, Counter[int]] = {what: Counter() for what in "dht"}  # for a day, by chat
        # What each chat has planned, by the number that the bot gave it: the idea as a button carries it, and its day.
        self.agreed: dict[int, dict[int, tuple[str, date]]] = {chat: {} for chat in ALLOWED}
        self.numbers: set[int] = set()  # all of them, also of what is cancelled
        self.changing: int | None = None  # the plan that somebody is changing: the buttons must carry it on
        self.lists: dict[int, tuple[int, str]] = {}  # the last message with each chat's plans, and its language
        self.done: Counter[str] = Counter()  # what was done with the plans
        self.went: dict[int, dict[int, tuple[str, date]]] = {chat: {} for chat in ALLOWED}  # the plans that came true
        self.no_forecast_yet = 0  # the hikes among those for which there was none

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
                recent.append(drawn)
                (self.climbs if number in self.climbed else seen)[drawn] += 1

    def check(self, number: int, language: str, day: date | None = None) -> str:
        """That a station's message says what it should, whether chance or somebody chose it, and for which day. Gives
        the station."""
        message = self.telegram.sent[number]
        lines = message["text"].splitlines()
        again, others, food, unchecked = SAYS[language]
        name: str = lines[0].removeprefix("🚇 ").rsplit(" ", 1)[-1]  # the Chinese name comes last, or alone
        station = self.stations[name]
        assert lines[0] == f"🚇 {name}" if language == "zh" else lines[0] == f"🚇 {station['english']} {name}", lines[0]
        assert all(any(line.endswith(f" {code}") for line in lines[1:5]) for code in station["codes"]), lines
        self.check_been(number, language, self.key(name))
        assert [line for line in lines if line.startswith("📅")] == ([f"📅 {in_words(day, language)}"] if day else [])
        walks = {self.places[id]["name"]: (self.places[id], minutes) for id, minutes in station["walks"]}
        shown = re.findall(r'^(🌙 )?<a href="([^"]+)">([^<]+)</a> · \D*(\d+)\D*$', message["html"], re.MULTILINE)
        assert bool(walks) <= len(shown) <= 3 and message["html"].count("<a ") == len(shown), message["html"]
        says = SAYS_OF_A_CHOICE[language]
        assert lines[-1].startswith(unchecked) if walks else lines[-1] == says["nothing"], lines[-1]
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
        plan = [
            says["own" if name in self.half_days else "nearest"]["t"],
            says["own" if self.own[name] else "nearest"]["h"],
        ]
        expected = [*plan, *([others] if len(walks) > 3 else []), food, again, says["choose"]]
        assert list(buttons) == self.expected(number, language, day, expected, [food]), list(buttons)
        self.check_the_day(number, day)
        assert buttons[food]["url"].startswith("https://www.google.com/maps/search/?api=1&query="), buttons[food]
        return name

    def check_been(self, number: int, language: str, thing: str) -> None:
        """That it says when its chat was at that hike or station, below the title, and only if it was."""
        message = self.telegram.sent[number]
        days = [day for idea, day in self.went[message["chat"]].values() if idea.split(":")[1] == thing]
        expected = []
        if days:
            day = max(days)
            when = f"{day.year}/{day.month}/{day.day}" if language == "zh" else f"{day.day} {day:%B} {day.year}"
            expected = [(1, SAYS_OF_PLANS[language]["been"].format(when))]
        lines = enumerate(message["text"].splitlines())
        assert [(n, line) for n, line in lines if line.startswith("🏁")] == expected, (expected, message["text"])
        self.done["told of having been there"] += bool(days)

    def has_done(self, chat: int) -> dict[str, int]:
        """How much of each kind that has badges, from what came true in the chat."""
        went = [idea.split(":")[:2] for idea, _ in self.went[chat].values()]
        hikes = {hike["id"]: hike for hike in self.hikes.values()}
        walked = [thing for kind, thing in went if kind in "ij"]
        visited = {thing for kind, thing in went if kind in "os"}
        codes = [code for one in self.stations.values() if one["codes"][0] in visited for code in one["codes"]]
        return {
            "⛰️": len({*walked}),
            "🧗": sum(round(hikes[id]["up"], -1) for id in walked),
            "🚇": len(visited),
            "🗺": len({re.sub(r"\d.*", "", code) for code in codes}),
        }

    def badges_of(self, chat: int, language: str) -> dict[str, list[str]]:
        """Those that the chat has by now."""
        so_far = self.has_done(chat)
        return {
            sign: [names[language == "en"] for level, names in levels.items() if level <= so_far[sign]]
            for sign, levels in BADGES.items()
        }

    def asks_for_the_badges(self, chat: int, person: int, below: int | None = None) -> None:
        """By the command, or by the button of a message where somebody said that they went."""
        if below is None:
            self.ask(chat, person, "/badges@proof_bot" if chat < 0 else "/badges")
        else:
            self.brings(below, person, "f")
        message, language = self.telegram.sent[len(self.telegram.sent)], self.language[person]
        badges, so_far = self.badges_of(chat, language), self.has_done(chat)
        title, *parts, how = message["text"].split("\n\n")
        assert title == ("🏅 成就" if language == "zh" else "🏅 Badges") and "🏁" in how, message["text"]
        assert len(parts) == len(BADGES), message["text"]
        of = {"⛰️": len(self.hikes), "🚇": len(self.stations), "🗺": 10}
        went = Counter(idea.split(":")[1] for idea, _ in self.went[chat].values() if idea[0] in "ij")
        km = f"{sum(hike['metres'] * went[hike['id']] for hike in self.hikes.values()) / 1000:,.1f}"
        far = (f"，走了 {km} 公里" if language == "zh" else f", {km} km on foot") if went else ""
        for part, (sign, levels) in zip(parts, BADGES.items(), strict=True):
            count, *lines = part.split("\n")
            said = COUNTS[language][sign].format(of=of.get(sign), so_far=f"{so_far[sign]:,}")
            assert count == f"{sign} {said}{far if sign == '⛰️' else ''}", (count, said, far)
            assert lines[:1] == [f"🏅 {' · '.join(badges[sign])}"] or not badges[sign], (part, badges[sign])
            ahead = [(level, names[language == "en"]) for level, names in levels.items() if level > so_far[sign]]
            assert len(lines) == bool(badges[sign]) + bool(ahead), part
            if ahead:
                level, name = ahead[0]
                assert name in lines[-1] and (level == 1 or f"{level - so_far[sign]:,}" in lines[-1]), (part, level)
        carried = [button["callback_data"] for row in message["rows"] for button in row]
        assert carried == ["d", "h", "t", "q"], carried
        self.done["asked for the badges"] += 1

    def earn_badges(self) -> None:
        """Two chats go to many places, one after the other, until each has badges of every kind. Whoever undoes one
        that brought a badge gives it back, and gets it again."""
        today = self.today()
        for chat, person in ((BEN, BEN), (GROUP, ANNA)):
            given_back = 0
            there = {idea.split(":")[1] for idea, _ in [*self.went[chat].values(), *self.agreed[chat].values()]}
            hikes = [f"i:{hike['id']}" for hike in self.hikes.values() if hike["id"] not in there]
            ends = [min(names) for names in self.by_line().values()]  # a station on each line, so that all ten count
            keys = [key for key in dict.fromkeys(ends) if key not in there]
            chosen = random.sample(hikes, 9)
            again = f"j{chosen[0][1:]}"  # as half a day: the climb counts once more, but not the hike
            for idea in [*chosen, again, *(f"o:{key}:7:0" for key in keys)]:
                number, its = self.was_planned(chat, person, idea, today)
                before = self.badges_of(chat, "zh")
                self.goes(number, person)
                if self.badges_of(chat, "zh") != before and given_back < 4:
                    self.undoes(number, person, (*self.went[chat].pop(its), its))
                    assert self.badges_of(chat, "zh") == before
                    self.asks_for_the_badges(chat, person)
                    self.goes(number, person)
                    given_back += 1
                    self.done["given back"] += 1
            self.asks_for_the_badges(chat, person, below=number)
            assert all(self.badges_of(chat, "zh").values()), self.has_done(chat)

    def by_line(self) -> dict[str, set[str]]:
        """The keys of each line's stations."""
        lines: dict[str, set[str]] = {}
        for station in self.stations.values():
            for code in station["codes"]:
                lines.setdefault(re.sub(r"\d.*", "", code), set()).add(station["codes"][0])
        return lines

    def then(self, day: date | None = None) -> str:
        """What the buttons carry for the day, and for the plan that somebody is changing."""
        return (f"@{day:%Y%m%d}" if day else "") + (f"~{self.changing}" if self.changing else "")

    def check_the_day(self, number: int, day: date | None) -> None:
        """That each button that brings another idea does so for the same day, and for the plan that somebody is
        changing. Below a plan there is none: one can only change or cancel it, or see them all."""
        message = self.telegram.sent[number]
        carried = [button["callback_data"] for button in message["buttons"].values() if "url" not in button]
        idea = self.idea(number)
        assert (self.found(idea) or [""])[0] == self.about(number), (idea, message["text"])
        if day is not None and self.changing is None and (its := self.planned_as(message["chat"], idea, day)):
            planned, _ = self.agreed[message["chat"]][its]
            does = [f"{does}:{planned}@{day:%Y%m%d}~{its}" for does in ("gez" if day == self.today() else "ez")]
            assert carried == [*does, "q"], (carried, planned, its)
            self.check_the_line(message, planned, day)
            return
        [asks] = [data for data in carried if data.startswith("p:")]
        assert asks.endswith(self.then()) and "@" not in asks, asks
        assert all(
            data.endswith(self.then(day)) and data.count("@") == bool(day) for data in carried if data != asks
        ), (
            carried,
            self.then(day),
        )
        assert self.changing or not any("~" in data for data in carried), carried
        plans = [data for data in carried if data[:2] in ("k:", "b:", "e:", "z:")]
        old = self.agreed[message["chat"]].get(self.changing or 0)
        expected = [f"k:{idea}{self.then(day)}"] if day and old != (idea, day) else []
        assert plans == expected + ([f"b:{old[0]}{self.then(day)}"] if old and self.is_it(idea, day, old) else []), (
            plans
        )

    def check_the_line(self, message: dict[str, Any], idea: str, day: date) -> None:
        """That the button for LINE has the plan as it is, in the words of whoever reads the message, and in a link that
        LINE takes. Its date must be as true tomorrow, and nothing from Google or a forecast is in it."""
        [(language, link)] = [
            (language, message["buttons"][says["line"]]["url"])
            for language, says in SAYS_OF_PLANS.items()
            if says["line"] in message["buttons"]
        ]
        before, _, text = link.partition("?text=")
        assert before == "https://line.me/R/share" and "+" not in text and len(link) < 2048, link
        title, when, *lines = unquote(text).splitlines()
        assert (title, when) == (self.called(idea, language), f"📅 {in_words(day, language, soon=False)}"), (
            title,
            when,
        )
        assert not re.search(r"\d%(?!2C)|[今明後]天 |oday,|omorrow,|關門|closes|maps\.google", unquote(text)), text
        kind, key, *rest = idea.split(":")
        if kind in "ij":
            hike = next(hike for hike in self.hikes.values() if hike["id"] == key)
            at = "%2C".join(map(str, hike["start"]["at"]))
            assert f"destination={at}&" in lines[-1] and any(hike["start"]["station"] in line for line in lines), lines
        else:
            station = next(station for station in self.stations.values() if station["codes"][0] == key)
            near = {self.places[id]["name"] for id, _ in station["walks"]}
            told = {name for line in lines if " · " in line for name in near if line.split(" · ")[0].endswith(name)}
            if kind == "s":
                assert told >= {self.places[id]["name"] for id in rest[0].split("+")}, (idea, lines)
            assert bool(told) == bool(near), (idea, lines)
        self.done["ready for LINE"] += 1

    def expected(self, number: int, language: str, day: date | None, all_: list[str], links: list[str]) -> list[str]:
        """What the buttons must say, where `all_` are those of an idea that nobody has planned, and `links` those of
        them that open a page elsewhere."""
        chat, idea, says = self.telegram.sent[number]["chat"], self.idea(number), SAYS_OF_PLANS[language]
        if day is None:
            return [*all_, SAYS_OF_A_DAY[language]["plan"]]
        if self.changing is None:
            if self.planned_as(chat, idea, day):
                went = [says["went"]] if day == self.today() else []
                return [*links, *went, says["change"], says["cancel"], says["line"], says["see"]]
            return [*all_, says["keep"], says["move"]]
        old = self.agreed[chat][self.changing]
        name = (self.found(old[0]) or ("", ""))[language == "en"]
        if self.is_it(idea, day, old):
            return [*all_, *([says["places"]] if old[0] != idea else []), says["move"], says["leave it"]]
        return [*all_, says["instead"].format(name), says["move"]]

    def idea(self, number: int) -> str:
        """What a message is about, as its plan must carry it: the hike itself, not its place among the nearest."""
        carried = [b.get("callback_data", "") for row in self.telegram.sent[number]["rows"] for b in row]
        [asks] = [data[2:] for data in carried if data[:2] in ("p:", "e:")]
        kind, *rest = re.sub("[@~].*", "", asks).split(":")
        if kind == "h":
            return f"i:{self.hikes[self.about(number)]['id']}"
        return f"s:{self.key(self.about(number))}:{rest[2]}" if kind == "t" else ":".join([kind, *rest])

    def about(self, number: int) -> str:
        """The Chinese name of the station or the hike in a message."""
        first: str = self.telegram.sent[number]["text"].splitlines()[0]
        return first.removeprefix("🚇 ").rsplit(" ", 1)[-1] if first.startswith("🚇") else self.title(number)

    def is_it(self, idea: str, day: date | None, plan: tuple[str, date]) -> bool:
        """Whether the plan is this idea on that day, whichever of a station's places a message shows."""
        same = idea == plan[0] or (idea[0] == plan[0][0] == "o" and idea.split(":")[1] == plan[0].split(":")[1])
        return same and day == plan[1]

    def planned_as(self, chat: int, idea: str, day: date) -> int | None:
        return next((number for number, plan in self.agreed[chat].items() if self.is_it(idea, day, plan)), None)

    def agree(self, number: int, idea: str, day: date) -> None:
        """What the bot must now have among the chat's plans, once a message is about one: a new plan, or the one that
        somebody was changing. On one day, a hike or a station has only one."""
        chat = self.telegram.sent[number]["chat"]
        [its] = {int(n) for n in re.findall(r"~(\d+)", json.dumps(self.telegram.sent[number]["rows"]))}
        plans, changing, self.changing = self.agreed[chat], self.changing, None
        there = {n for n, (one, on) in plans.items() if on == day and one.split(":")[1] == idea.split(":")[1]}
        assert its in (there or {changing or its}), (its, there, changing)
        assert there or changing or its not in self.numbers, f"{its} was another plan's number"
        self.done["changed" if changing else "planned"] += 1
        if changing:
            del plans[changing]
        plans[its] = (idea, day)
        self.numbers.add(its)
        self.check_the_last_list(chat)

    def check_hike(
        self, number: int, language: str, half_day: bool = False, chosen: str = "", day: date | None = None
    ) -> str:
        """That a hike's message is true to hikes.json, the weather and the clock, in a half day too, or near a station
        or on a day that somebody chose. Gives its name."""
        message = self.telegram.sent[number]
        lines: list[str] = message["text"].splitlines()
        buttons, unchecked, days = SAYS_OF_HIKES[language]
        title = SAYS_OF_TRIPS[language]["with a hike"] if half_day else "⛰️ "
        titles = {title + (n if language == "zh" else f"{hike['english']} {n}"): n for n, hike in self.hikes.items()}
        name: str = titles[lines[0]]
        hike = self.hikes[name]
        self.check_been(number, language, hike["id"])
        blind = self.outdoors.sky == DOWN  # then nobody can read any notice either
        assert name not in self.named or blind, f"{name} is in a new notice"
        far = day is not None and day > self.today() + timedelta(days=3)  # there the forecast and all warnings end
        assert self.outdoors.sky != STORM or name not in self.flooded or far, f"{name} is in a storm on all the days"
        assert self.outdoors.sky != HALF or name not in self.over_there, f"nobody knows the weather of {name}"
        assert far or self.outdoors.sky not in (TYPHOON, DOWN), f"{name} in a typhoon, or without a forecast"
        windy = set() if far or self.outdoors.sky in (STORM, DOWN) else self.over_there
        assert (WIND in message["text"]) == (name in windy), message["text"]
        assert name not in windy & self.roped, f"{name} has ropes, and there is a warning"
        trail = next(line for line in lines if line.startswith("📋"))
        assert unchecked in trail and (OLD_NOTICE in trail) == (name == "虎山" and not blind), trail
        if hike["park"]:
            park = next(line for line in lines if line.startswith(SAYS_OF_THE_PARK[language][0]))
            self.check_the_park(name, park, message["html"], language)
        else:
            assert "ymsnp.gov.tw" not in message["html"], message["html"]
        if name in self.on_the_hill:
            self.check_the_hill(name, lines[-1], message["html"], language)
        else:
            assert "northguan-nsa.gov.tw" not in message["html"], message["html"]

        when = next(line for line in lines if line.startswith("📅"))
        dates = [self.today() + timedelta(days=ahead) for ahead in range(2)]
        dates_said = [f"{d.month}/{d.day}（" if language == "zh" else f"{d:%A} {d.day} {d:%B}" for d in dates]
        if day is None:
            ahead = [f"{word}{said}" in when for word, said in zip(days, dates_said, strict=True)].index(True)
        else:
            ahead = (day - self.today()).days
            assert when == f"📅 {in_words(day, language)}", (when, day)
        assert (SAYS_OF_A_DAY[language]["far"] in message["text"]) == far == ("%" not in message["text"]), message[
            "text"
        ]
        self.no_forecast_yet += far
        assert hike["closed"] < f"{self.today() + timedelta(days=ahead)}", f"{name} is closed until {hike['closed']}"
        self.check_the_list(name, lines, message["html"], language, ahead)
        clocks = next(line for line in lines if line.startswith("🕘"))
        *_, start, limit = (int(h) * 60 + int(m) for h, m in re.findall(r"(\d\d):(\d\d)", clocks))
        done = start + hike["minutes"]
        if self.outdoors.sky == STORM and ahead < 2:
            assert (ahead, limit) == (1, 12 * 60) and done <= limit, (when, clocks)
        else:
            now = datetime.now(TAIPEI)
            assert ("日落" in clocks or "sunset" in clocks) and done <= limit - 30, clocks
            assert ahead or start >= now.hour * 60 + now.minute + 58, (clocks, now)  # an hour, when it was drawn
        self.days[ahead] += not (half_day or chosen or day)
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
        elif chosen:
            buttons = [SAYS_OF_A_CHOICE[language]["further"]["h"], *buttons[1:]]
        assert list(message["buttons"]) == self.expected(number, language, day, buttons, buttons[1:]), message[
            "buttons"
        ]
        self.check_the_day(number, day)
        route, there = (message["buttons"][button]["url"] for button in buttons[1:3])
        points = [hike["start"]["at"], *(stop[2:] for stop in hike["via"]), hike["end"]["at"]]
        assert route.startswith("https://brouter.de/brouter-web/#map="), route
        assert f"&lonlats={';'.join(f'{lon},{lat}' for lat, lon in points)}&" in route, route
        assert there.startswith("https://www.google.com/maps/dir/?api=1&destination="), there
        return name

    def check_trip(self, number: int, language: str, chosen: str = "", day: date | None = None) -> str:
        """That a half day is true to places.json, to what Google said, and to the clock, also near a station or on a
        day that somebody chose. Gives its station, or its hike, or nothing if it says that all was closed."""
        message, says = self.telegram.sent[number], SAYS_OF_TRIPS[language]
        lines: list[str] = message["text"].splitlines()
        if lines[0].startswith(says["none"]):
            retry, other, plan = (button["callback_data"] for button in message["buttons"].values())
            then, changing = self.then(day), self.then()
            assert re.fullmatch((rf"t:{self.key(chosen)}:\d+" if chosen else "t") + then, retry), retry
            assert (other, plan) == (f"h{then}", f"p:{retry.removesuffix(then)}{changing}"), (other, plan)
            self.trips["none"] += 1
            return ""

        now = datetime.now(TAIPEI)
        starts = []  # the bot looked at its clock up to a few seconds ago
        for asked in (now, now - timedelta(seconds=30)):
            nine, start = asked.replace(hour=9, minute=0, second=0, microsecond=0), asked + timedelta(hours=1)
            late = start > nine.replace(hour=18)
            starts.append((late, nine + timedelta(days=1) if late else max(nine, start)))
        when = next(line for line in lines if line.startswith("📅"))
        climbs = lines[0].startswith(says["with a hike"])
        if day is not None:
            assert when == f"📅 {in_words(day, language)}", (when, day)
            later = datetime(day.year, day.month, day.day, 9 if climbs else 13, tzinfo=TAIPEI)
            starts = [(False, later)] * 2 if day > self.today() else starts
        silent = self.google.down or self.unasked or self.used_up()
        silent = silent or (day is not None and day > self.today() + timedelta(days=6))
        start = next(start for late, start in starts if day is not None or says["days"][late] in when)
        assert (f"{start.month}/{start.day}（" if language == "zh" else f" {start.day} {start:%B}") in when, when
        if climbs and not chosen:
            return self.check_climb(number, language, start, silent, day)

        name = lines[0].removeprefix(says["title"]).rsplit(" ", 1)[-1]
        station = self.stations[name]
        assert lines[0] == says["title"] + (name if language == "zh" else f"{station['english']} {name}"), lines[0]
        assert all(any(line.endswith(f" {code}") for line in lines[1:5]) for code in station["codes"]), lines
        self.check_been(number, language, self.key(name))

        def hours(clocks: tuple[int, int]) -> float:
            """How many of the half day it's open."""
            opens, closes = (start.replace(hour=0, minute=0) + timedelta(hours=clock) for clock in clocks)
            return (min(closes, start + timedelta(hours=5)) - max(opens, start)) / timedelta(hours=1)

        googled = says["googled"] in lines[-1]
        assert googled or SAYS[language][3] in lines[-1], lines[-1]
        assert not (googled and self.unasked), "who may not ask Google was told what it says"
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
            assert meals == [says["eat"]] and silent, meals
        if not googled and not silent:  # Google was asked, and knew nothing
            names = [line.removeprefix("🌙 ").split(" · ")[0].rsplit(" ", 1)[-1] for line in sights]
            assert not meals and all(self.google.hours[name] in (UNKNOWN, ANOTHER) for name in names), ideas
        self.trips["by Google" if googled else "unchecked"] += 1
        self.trips["with a night market"] += "night market" in kinds
        again = SAYS_OF_A_CHOICE[language]["further"]["t"] if chosen else says["again"]
        food = SAYS[language][2]
        assert list(message["buttons"]) == self.expected(number, language, day, [again, food], [food]), message[
            "buttons"
        ]
        self.check_the_day(number, day)
        return name

    def check_climb(self, number: int, language: str, start: datetime, silent: bool, day: date | None) -> str:
        """The same for a half day with a hike, from `start` on. Gives its name."""
        message, says = self.telegram.sent[number], SAYS_OF_TRIPS[language]
        name, lines = self.check_hike(number, language, half_day=True, day=day), message["text"].splitlines()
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
            assert silent or end - down < timedelta(minutes=61), (meal, down, end)
        assert lines[-1].startswith(says["googled"]) == googled, lines[-1]
        self.trips["with a hike and a restaurant"] += googled
        return name

    def used_up(self) -> bool:
        return self.google.asked >= FREE

    def check_the_park(self, name: str, line: str, html: str, language: str) -> None:
        """What the message says about the park's notices, which the bot can't read in a STORM."""
        nobody, unread, unnamed = SAYS_OF_THE_PARK[language]
        assert line.startswith(nobody) and f'<a href="{PARK_PAGE}">' in html, line
        if self.outdoors.sky in (STORM, DOWN):
            assert line.endswith(unread), line
        else:
            assert name not in self.named_by_the_park, f"{name} is in a new notice of the park's"
            old = name.startswith("坪頂古圳")
            assert (PARKS_OLD_NOTICE in line, f'<a href="{PARK_PAGE}/2">' in html) == (old, old), line
            assert old or line.endswith(unnamed), line

    def check_the_hill(self, name: str, line: str, html: str, language: str) -> None:
        """What the message says about the scenic area's notices: the old one, and nothing of the others."""
        assert self.outdoors.sky != STORM, f"{name} is in a new notice of the scenic area's"
        nobody, mentions = SAYS_OF_THE_HILL[language]
        if self.outdoors.sky == DOWN:
            assert SAYS_OF_THE_PARK[language][1] in line, line
            return
        assert line.startswith(nobody) and line.endswith(mentions + ROCKS[0]), line
        assert f'<a href="{SCENIC_PAGE}/article.aspx?Lang=1&amp;SNo=03000118">' in html, html
        assert f'<a href="{SCENIC_PAGE}/Article.aspx?Lang=1&amp;SNo=3">' in html, html

    def check_the_list(self, name: str, lines: list[str], html: str, language: str, ahead: int) -> None:
        """What the message says about New Taipei's list, which the bot can't read in a STORM."""
        called, partly, unread, unlisted, beside = SAYS_OF_THE_LIST[language]
        if name not in self.over_there:
            assert "newtaipei.travel" not in html, html
            return
        line = next(line for line in lines if called in line)
        cities = {district[:3] for district in self.hikes[name]["districts"]}
        assert line.startswith(partly if TAIPEI_CITY in cities else "📋") and f'<a href="{LIST_PAGE}">' in html, line
        assert ("geo.gov.taipei" in html) == (TAIPEI_CITY in cities), html
        if self.outdoors.sky in (STORM, DOWN):
            assert line.endswith(unread), line
            return
        words = self.listed.get(name)
        assert name not in self.shut_there, f"{name} is on New Taipei's list"
        assert words != ENDING or ahead, f"{name} is closed until today"
        assert (words in line if words else line.endswith(unlisted)) and (beside in line) == (words == BESIDE), line
        if words:
            self.seen_on_the_list[name] += 1

    def choose(self) -> int:
        """In every chat by turns, somebody opens each station of each line, from the lines that /mrt gives, or the
        button on the chat's last station. All but the lines is in the same message. Gives how many buttons there were
        for stations."""
        lines: dict[str, list[tuple[int, str, str]]] = {}
        for name, station in self.stations.items():
            for code in station["codes"]:
                lines.setdefault(re.sub(r"\d.*", "", code), []).append((int(re.sub(r"\D", "", code)), code, name))
        last: dict[int, int] = {}
        stops = [(line, code, name) for line, on_it in lines.items() for _, code, name in sorted(on_it)]
        for i, (line, code, name) in enumerate(stops):
            chat = ALLOWED[i % len(ALLOWED)]
            person = self.somebody(chat, i)
            language = self.language[person]
            if chat in last:
                number = self.brings(last[chat], person, "m")
            else:
                self.ask(chat, person, "/mrt@proof_bot" if chat < 0 else "/mrt")
                number = len(self.telegram.sent)
            sign = self.check_lines(number, language, lines.keys())[line]
            self.turns_into(number, person, f"l:{line}")
            self.check_stations(number, language, sign, [name for _, _, name in sorted(lines[line])])
            if line != stops[i - 1][0]:  # back once a line
                self.turns_into(number, person, "l")
                self.check_lines(number, language, lines.keys())
                self.turns_into(number, person, f"l:{line}")
            self.turns_into(number, person, rf"o:{self.key(name)}:\d+:0")
            assert self.check(number, language) == name, self.telegram.sent[number]["text"]
            assert f"{sign} {code}" in self.telegram.sent[number]["text"].splitlines(), (sign, code)
            last[chat] = self.cards[name] = number
        return len(stops)

    def type(self) -> int:
        """In every chat by turns, somebody types each station's names and numbers: by themselves in a private chat, as
        a reply to the bot in a group, or after /mrt in either. Gives how many times."""
        said = []
        for name, station in self.stations.items():
            said.append((name, random.choice((name, f"捷運{name}站", name.replace("台", "臺")))))
            said.append((name, random.choice((station["english"], f"{station['english'].lower()} station"))))
            said += [(name, code) for code in station["codes"]]
        for i, (name, text) in enumerate(random.sample(said, len(said))):
            chat = ALLOWED[i % len(ALLOWED)]
            person = self.somebody(chat, i)
            if i // len(ALLOWED) % 2:
                self.ask(chat, person, f"/mrt{'@proof_bot' if chat < 0 else ''} {text}")
            else:
                self.ask(chat, person, text, self.newest(chat) if chat < 0 else None)
            assert self.check(len(self.telegram.sent), self.language[person]) == name, text
        return len(said)

    def type_what_is_unclear(self) -> None:
        """Then the bot asks, or says how to write it. But it doesn't break into a group's talk."""
        for person in (ANNA, BEN):
            language = self.language[person]
            says = SAYS_OF_A_CHOICE[language]
            for text, answer, names in (
                ("國小", "which", ["中山國小", "三重國小", "新和國小"]),
                ("木柵動物園", "which", ["木柵", "動物園"]),
                ("Dinxi", "similar", ["頂溪"]),
                ("謝謝", "none", []),
            ):
                given = self.ask(person, person, text)
                assert given["text"].startswith(says[answer]), (text, given["text"])
                *stations, last = given["buttons"].values()
                assert last == {"text": says["choose"], "callback_data": "m"}, last
                called = [name if language == "zh" else self.stations[name]["english"] for name in names]
                shown = [button["text"].removeprefix("⛰️ ") for button in stations]
                assert shown[: len(names)] == called and (answer == "similar" or len(shown) == len(names)), shown
                if names:
                    number = len(self.telegram.sent)
                    self.turns_into(number, person, rf"o:{self.key(names[0])}:\d+:0")
                    assert self.check(number, language) == names[0]

        newest, count = self.newest(GROUP), len(self.telegram.sent)
        for text, to in (("頂溪", None), ("頂溪", 0), ("頂溪好玩嗎？", newest), ("謝謝", newest)):
            self.telegram.write(GROUP, ANNA, text, to)
        assert self.ask(ANNA, ANNA, "/start")["chat"] == ANNA and len(self.telegram.sent) == count + 1, "it broke in"
        self.ask(GROUP, ANNA, "/mrt@proof_bot")
        slip = self.ask(GROUP, ANNA, "丁溪", len(self.telegram.sent))  # to its question for a name
        assert slip["text"] == SAYS_OF_A_CHOICE["zh"]["similar"] and "頂溪" in slip["buttons"], slip

    def newest(self, chat: int) -> int:
        """The number of the bot's last message there."""
        return max(number for number, message in self.telegram.sent.items() if message["chat"] == chat)

    def check_lines(self, number: int, language: str, lines: Collection[str]) -> dict[str, str]:
        """That the message shows all the lines. Gives what each is called."""
        message = self.telegram.sent[number]
        assert message["text"] == SAYS_OF_A_CHOICE[language]["lines"], message["text"]
        called = {button["callback_data"].removeprefix("l:"): text for text, button in message["buttons"].items()}
        assert called.keys() == set(lines), called
        return called

    def check_stations(self, number: int, language: str, sign: str, names: list[str]) -> None:
        """That it shows all of a line's, in their order, and which have a hike."""
        message, says = self.telegram.sent[number], SAYS_OF_A_CHOICE[language]
        assert message["text"].startswith(f"{sign}\n{says['stations']}"), message["text"]
        called = [name if language == "zh" else self.stations[name]["english"] for name in names]
        expected = [f"⛰️ {one}" if self.own[name] else one for one, name in zip(called, names, strict=True)]
        assert list(message["buttons"]) == [*expected, says["back"]], list(message["buttons"])

    def nearest(self, what: str) -> None:
        """Taps 🧭 (t) or ⛰️ (h) on each station that somebody chose."""
        for i, (chosen, card) in enumerate(random.sample(list(self.cards.items()), len(self.cards))):
            self.near(what, card, self.somebody(self.telegram.sent[card]["chat"], i), chosen)

    def onward(self, what: str, chosen: str) -> int:
        """Taps 再遠一點 until the first comes again. Each comes once, none nearer than the one before it, but for the
        station's own hikes, which come first. Gives how many there are."""
        number, own = self.cards[chosen], self.own[chosen] if what == "h" else set()
        person = self.somebody(self.telegram.sent[number]["chat"])
        found: dict[str, float] = {}
        while True:
            name, number, minutes = self.near(what, number, person, chosen)
            if name in found:
                break
            assert name, "all was closed"
            found[name] = minutes
        assert name == next(iter(found)), f"{name} again, before the first"
        first = [one in own for one in found]
        assert first == sorted(first, reverse=True), (own, list(found))
        rest = [minutes for one, minutes in found.items() if one not in own]
        assert rest == sorted(rest), found
        return len(found)

    def near(self, what: str, number: int, person: int, chosen: str) -> tuple[str, int, float]:
        """Taps that button of a message about the chosen station, and checks what comes. Gives the station or the hike,
        or nothing if all was closed, then the number of its message, and roughly how many minutes it is away."""
        chat, language = self.telegram.sent[number]["chat"], self.language[person]
        first = number == self.cards[chosen]
        new = self.brings(number, person, rf"{what}:{self.key(chosen)}:{0 if first else r'\d+'}")
        self.chosen[what][chat] += 1
        found = self.check_hike(new, language, chosen=chosen) if what == "h" else self.check_trip(new, language, chosen)
        if not found:
            return found, new, 0
        self.recent["/hike" if what == "h" else "/trip"][chat].append(found)  # as if it had been drawn
        return found, new, self.check_way(what, new, language, chosen, found, first)

    def check_way(self, what: str, number: int, language: str, chosen: str, found: str, first: bool) -> float:
        """That the message says how to get there from the chosen station, and why a nearer one doesn't come. Gives the
        rough minutes. The proof knows no way but along a line, so it can say only of what is there that it's nearer."""
        lines, says = self.telegram.sent[number]["text"].splitlines(), SAYS_OF_A_CHOICE[language]
        here, all_ = self.stations[chosen], self.hikes if what == "h" else self.stations

        def called(one: str, of: dict[str, Any]) -> str:
            return one if language == "zh" else f"{of[one]['english']} {one}"

        def begins(one: str) -> list[str]:
            return list(all_[one]["start"]["codes"] if what == "h" else all_[one]["codes"])

        def bus(one: str) -> float:
            """With half the time between two of them."""
            return 15 + all_[one]["start"]["every"] / 2 if what == "h" and all_[one]["start"]["lines"] else 0

        name = called(chosen, self.stations)
        start = says["go"] if what == "h" else says["from"].format(name)
        line = next((line for line in lines if line.startswith(start)), "")
        ride = re.search(says["ride"], line)
        assert (ride is None) == (begins(found) == here["codes"]), (chosen, line)
        assert ride is None or what == "t" or f" {name} {' '.join(here['codes'])} → " in line, (chosen, line)
        stops, changes = (int(count or 0) for count in ride.groups()) if ride else (0, 0)
        minutes = stops * 2 + changes * 6 + bus(found)
        straight = along(here["codes"], begins(found))
        assert straight is None or (stops <= straight and (changes or stops == straight)), (chosen, line)
        letters = [{re.sub(r"\d.*", "", code) for code in codes} for codes in (here["codes"], begins(found))]
        assert ride is None or (stops and (changes or letters[0] & letters[1])), (chosen, line)

        passed = next((seen for line in lines if (seen := re.fullmatch(says["instead"], line))), None)
        out = self.out() if what == "h" else {"not then": self.half_days - {found}}
        own = self.own[chosen] if what == "h" else {chosen} & self.half_days
        if passed is not None:
            [skipped], [why] = (
                [one for one in all_ if called(one, all_) == passed[1]],
                [why for why in out if says[why] == passed[2]],
            )
            assert skipped in out[why] and (skipped in own or not own or not first), (chosen, passed[0])
            self.passed[why] += 1
        if first:
            nearer = set(own) if found not in own else set()
            for one in own if found in own else self.hikes if what == "h" else self.half_days:
                if (apart := along(here["codes"], begins(one))) is not None and apart * 2 + bus(one) < minutes:
                    nearer.add(one)
            assert nearer <= set().union(*out.values()), (chosen, found, nearer)
            assert passed is not None or not nearer, f"{found} for {chosen}, and not a word about {nearer}"
        return minutes

    def out(self) -> dict[str, set[str]]:
        """The hikes that must not come up now, by what the bot says about them."""
        storm = self.outdoors.sky == STORM  # then nobody can read the park's notices, and New Taipei's list
        return {
            "closed": self.shut if storm else self.shut | self.shut_there,
            "noticed": self.named | (self.on_the_hill if storm else self.named_by_the_park),
            "unread": self.over_there if self.outdoors.sky == HALF else set(),
            "weather": {STORM: self.flooded, FINE: self.roped}.get(self.outdoors.sky, set()),
        }

    def key(self, station: str) -> str:
        code: str = self.stations[station]["codes"][0]
        return code

    @staticmethod
    def somebody(chat: int, turn: int = 0) -> int:
        """Who writes or taps there. In a group, it's one after the other."""
        return chat if chat > 0 else (ANNA, BEN, CARO)[turn // len(ALLOWED) % 3]

    def press(self, number: int, person: int, data: str) -> str:
        """Taps the button of a message that carries that. Gives the tap."""
        message = self.telegram.sent[number]
        carried = [button.get("callback_data", "") for row in message["rows"] for button in row]
        [found] = [one for one in carried if re.fullmatch(data, one)]
        return self.telegram.tap(message["chat"], person, number, found)

    def turns_into(self, number: int, person: int, data: str) -> str:
        """Taps one that changes its own message. Gives what the bot says to it."""
        before, count = self.telegram.sent[number], len(self.telegram.sent)
        tap = self.press(number, person, data)
        self.telegram.wait(f"{data}, in the same message", lambda: self.telegram.sent[number] is not before)
        assert len(self.telegram.sent) == count, f"{data} brought a message"
        return self.telegram.answered.get(tap, "")

    def brings(self, number: int, person: int, data: str) -> int:
        """Taps one that brings another message. Gives its number."""
        before = len(self.telegram.sent)
        self.press(number, person, data)
        self.telegram.wait(f"an answer to {data}", lambda: len(self.telegram.sent) > before)
        self.others += 1
        return before + 1

    def no_hike(self, chinese: str, english: str) -> None:
        """What the bot says when it draws none, and when there is none near a station that somebody chose. The answer
        has a button to try again, and one for a station."""
        for person, words in ((ANNA, chinese), (BEN, english)):
            station, card = next(one for one in self.cards.items() if self.telegram.sent[one[1]]["chat"] == person)
            near = self.telegram.sent[self.brings(card, person, rf"h:{self.key(station)}:0")]
            for answer, retry in ((near, f"h:{self.key(station)}:0"), (self.ask(person, person, "/hike"), "h")):
                assert answer["text"].startswith(words), answer["text"]
                carried = [one["callback_data"] for one in answer["buttons"].values()]
                assert carried == [retry, "d", f"p:{retry}"], answer["buttons"]

    def ask_for_a_day(self, number: int, person: int, day: date | None, name: str) -> tuple[int, str, date]:
        """Taps 📅 on a message, and turns the calendar to that day, or to the first that the bot offers. Gives the
        number of the question, what the button for the day carries, and the day."""
        language, tail = self.language[person], self.then()
        question = self.brings(number, person, "p:.+")
        message = self.telegram.sent[question]
        assert SAYS_OF_A_DAY[language]["which"] in message["text"] and name in message["text"], message["text"]
        (label, soon), (_, other) = message["buttons"].items()
        found = re.fullmatch(rf"w:(.+)@(\d{{8}}){tail}", soon["callback_data"])
        assert found is not None and other["callback_data"] == f"c:0:{found[1]}{tail}", message["buttons"]
        idea, first = found[1], datetime.strptime(found[2], "%Y%m%d").date()
        assert first - self.today() in (timedelta(0), timedelta(days=1)), first
        assert label == in_words(first, language), label
        if day is None or day <= first:
            return question, soon["callback_data"], first

        monday, wanted = first - timedelta(days=first.weekday()), f"w:{idea}@{day:%Y%m%d}{tail}"
        for page in range(6):
            self.turns_into(question, person, re.escape(f"c:{page}:{idea}{tail}"))
            carried = [button["callback_data"] for button in self.telegram.sent[question]["buttons"].values()]
            shown = [monday + timedelta(days=28 * page + n) for n in range(28)]
            turns = [f"c:{to}:{idea}{tail}" for to in (page - 1, page + 1) if 0 <= to < 6]
            assert carried == [*(f"w:{idea}@{one:%Y%m%d}{tail}" for one in shown if one >= first), *turns], carried
            self.check_the_calendar(question, language)
            if wanted in carried:
                return question, wanted, day
        raise AssertionError(f"{day} isn't in the calendar")

    def check_the_calendar(self, number: int, language: str) -> None:
        """That each day is below its own year and month, and in the column of its weekday."""
        title, *rows, _ = self.telegram.sent[number]["rows"]
        names = [button["text"] for button in rows.pop(0)]
        assert names == (list("一二三四五六日") if language == "zh" else ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]), (
            names
        )
        for row in [title, *rows]:
            if len(row) == 1:
                [title] = row
                continue
            for column, button in enumerate(row):
                if button["callback_data"] != "x":
                    day = datetime.strptime(button["callback_data"].partition("@")[2][:8], "%Y%m%d").date()
                    above = f"{day.year} 年 {day.month} 月" if language == "zh" else f"{day:%B} {day.year}"
                    assert (title["text"], button["text"], column) == (above, f"{day.day}", day.weekday()), (title, day)

    def plan(self, number: int, person: int, day: date | None, name: str = "") -> tuple[int, date, bool]:
        """Taps 📅 on a message and chooses the day. Gives the number of the message that is for the day, the day, and
        whether it will do. If it won't, the question is still there, and says why."""
        question, data, day = self.ask_for_a_day(number, person, day, name)
        before, count = self.telegram.sent[question], len(self.telegram.sent)
        self.press(question, person, re.escape(data))
        self.telegram.wait(f"an answer to {data}", lambda: self.telegram.sent[question] is not before)
        gone = self.telegram.sent[question].get("gone", False)
        assert len(self.telegram.sent) == count + gone, f"{data} brought {len(self.telegram.sent) - count} messages"
        self.others += gone
        number, does = question + (count + 1 - question) * gone, gone or data.startswith("w:o:")
        if does and ":" in data.removeprefix("w:"):  # or else chance found it, and nobody has chosen it yet
            self.agree(number, self.idea(number), day)
        return number, day, does

    def starts_to_change(self, number: int, person: int) -> str:
        """Taps ✏️ on a plan. Then its message has the buttons that look for others, and nothing else changes. Gives how
        each of them ends."""
        before, day = self.telegram.sent[number], self.day_of(number)
        said = self.turns_into(number, person, "e:.+")
        assert SAYS_OF_PLANS[self.language[person]]["how"] in said, said
        assert {**self.telegram.sent[number], "rows": 0, "buttons": 0} == {**before, "rows": 0, "buttons": 0}
        self.changing = self.number_of(number)
        self.look_again(number, person, day)
        return self.then(day)

    def look_again(self, number: int, person: int, day: date) -> None:
        """Checks a message once more, without counting it twice. What an old one says was true in other weather."""
        if number <= self.telegram.old:
            self.check_the_day(number, day)
            return
        counted = {name: value.copy() for name, value in vars(self).items() if isinstance(value, Counter)}
        without = self.no_forecast_yet
        self.check_any(number, self.language[person], day)
        vars(self).update(counted)
        self.no_forecast_yet = without

    def check_any(self, number: int, language: str, day: date) -> tuple[str, str]:
        """Whatever it is about. Gives which command brings such a thing, and its name."""
        if self.telegram.sent[number]["text"].startswith("🚇"):
            return "d", self.check(number, language, day)
        if self.is_hike(self.telegram.sent[number], self.hikes):
            return "h", self.check_hike(number, language, day=day)
        return "t", self.check_trip(number, language, day=day)

    def day_of(self, number: int) -> date:
        """The day that a message's buttons carry."""
        [day] = {*re.findall(r"@(\d{8})", json.dumps(self.telegram.sent[number]["rows"]))}
        return datetime.strptime(day, "%Y%m%d").date()

    def leaves_it(self, number: int, person: int, text: str) -> None:
        """Taps ↩️: the message is as before, and so is the plan. But a station comes in the language of whoever taps."""
        day, about = self.day_of(number), (self.about(number), self.idea(number))
        self.turns_into(number, person, "b:.+")
        self.changing = None
        if number > self.telegram.old:
            assert self.telegram.sent[number]["text"] == text, self.telegram.sent[number]["text"]
        assert (self.about(number), self.idea(number)) == about or number > self.telegram.old, self.telegram.sent[
            number
        ]
        self.look_again(number, person, day)
        self.done["left as it was"] += 1

    def takes_it(self, number: int, person: int) -> None:
        """Taps 📌, or ✅ while changing a plan: from now on, this is the plan. Its message says the same as before. If
        chance drew what the chat plans for that day anyway, there is nothing to tap."""
        before, idea, day = self.telegram.sent[number], self.idea(number), self.day_of(number)
        if self.changing is None and self.planned_as(before["chat"], idea, day):
            return
        what = "changed" if self.changing else "kept"
        said = self.turns_into(number, person, "k:.+")
        assert said.startswith(SAYS_OF_PLANS[self.language[person]][what]), said
        assert self.telegram.sent[number]["text"] == before["text"]
        self.agree(number, idea, day)
        self.look_again(number, person, day)

    def cancels(self, number: int, person: int) -> tuple[str, date, int]:
        """Taps ❌ on a plan, and once more, as people do. Gives what is no longer planned."""
        chat, says = self.telegram.sent[number]["chat"], SAYS_OF_PLANS[self.language[person]]
        [data] = [
            b["callback_data"]
            for row in self.telegram.sent[number]["rows"]
            for b in row
            if b.get("callback_data", "").startswith("z:")
        ]
        said = self.turns_into(number, person, re.escape(data))
        self.telegram.tap(chat, person, number, data)
        its = int(data.partition("~")[2])
        idea, day = self.agreed[chat].pop(its)
        assert data == f"z:{idea}@{day:%Y%m%d}~{its}" and said == says["cancelled"], (data, said)
        undo = {"text": says["undo"], "callback_data": f"r{data[1:]}"}
        see = {"text": says["see"], "callback_data": "q"}
        assert self.telegram.sent[number]["rows"] == [[undo], [see]], self.telegram.sent[number]["rows"]
        self.check_the_last_list(chat)
        self.done["cancelled"] += 1
        return idea, day, its

    def undoes(self, number: int, person: int, plan: tuple[str, date, int]) -> None:
        idea, day, its = plan
        said = self.turns_into(number, person, re.escape(f"r:{idea}@{day:%Y%m%d}~{its}"))
        assert said.startswith(SAYS_OF_PLANS[self.language[person]]["kept"]), said
        chat = self.telegram.sent[number]["chat"]
        self.agreed[chat][its] = (idea, day)
        self.check_the_last_list(chat)

    def is_told_that_it_changed(self, number: int, person: int, data: str) -> None:
        """Taps a button of a message whose plan is another one by now."""
        said, says = self.turns_into(number, person, data), SAYS_OF_PLANS[self.language[person]]
        assert said.startswith(says["since"]), said
        assert self.telegram.sent[number]["rows"] == [[{"text": says["see"], "callback_data": "q"}]]
        self.done["told"] += 1

    def puts_in(self, person: int, number: int, idea: str, day: date) -> None:
        """Plans an idea with a button that isn't on that message."""
        before = self.telegram.sent[number]
        self.telegram.tap(before["chat"], person, number, f"k:{idea}@{day:%Y%m%d}")
        self.telegram.wait(f"{idea} to be planned", lambda: self.telegram.sent[number] is not before)
        self.agree(number, idea, day)

    def remember(self, what: str, number: int, name: str) -> None:
        """What the bot now also remembers as drawn, and counts among the plans."""
        chat = self.telegram.sent[number]["chat"]
        if number in self.climbed:
            self.climbs[name] += 1
        else:
            self.planned[what][chat] += 1
        self.recent["/hike" if what == "h" or number in self.climbed else "/draw"][chat].append(name)

    def plans(self, days: Collection[int | None]) -> None:
        """In every chat, somebody plans the last station, hike and half day for each of these days from now, or for the
        first that the bot offers. It's the same idea, on that day; and what its buttons bring is for that day too."""
        for turn, ahead in enumerate(days):
            wanted = None if ahead is None else self.today() + timedelta(days=ahead)
            for chat in ALLOWED:
                person = self.somebody(chat, turn * len(ALLOWED))
                self.plan_a_station(self.last["/draw", chat], person, wanted)
                self.plan_a_hike(self.last["/hike", chat], person, wanted)
                self.plan_half_a_day(self.last["/trip", chat], person, wanted)

    def plan_a_station(self, last: int, person: int, wanted: date | None) -> None:
        language = self.language[person]
        written = "en" if SAYS_OF_A_DAY["en"]["plan"] in self.telegram.sent[last]["buttons"] else "zh"
        name = self.check(last, written)
        number, day, _ = self.plan(last, person, wanted, name)
        assert self.check(number, language, day) == name
        if day == self.today():  # what else there is for today depends on the hour
            return
        text, then = self.telegram.sent[number]["text"], self.starts_to_change(number, person)
        hike = self.brings(number, person, f"h:{self.key(name)}:0{then}")
        self.remember("h", hike, self.check_hike(hike, language, chosen=name, day=day))
        half = self.brings(number, person, f"t:{self.key(name)}:0{then}")
        if found := self.check_trip(half, language, name, day):
            self.remember("t", half, found)
        menu = self.brings(number, person, f"m{then}")
        self.turns_into(menu, person, f"l:R{then}")
        self.turns_into(menu, person, rf"o:{self.key('淡水')}:\d+:0{then}")
        assert self.check(menu, language, day) == "淡水"
        another = self.brings(number, person, f"d{then}")
        self.remember("d", another, self.check(another, language, day))
        self.takes_or_leaves(number, person, text, random.choice((hike, half if found else menu, menu, another)))

    def takes_or_leaves(self, number: int, person: int, text: str, other: int) -> None:
        """Puts what somebody found in the place of the plan, or leaves it as it is."""
        if self.done["left as it was"] < self.done["changed"]:
            self.leaves_it(number, person, text)
            return
        self.takes_it(other, person)
        self.is_told_that_it_changed(number, person, "b:.+")

    def plan_a_hike(self, last: int, person: int, wanted: date | None) -> None:
        language, name = self.language[person], self.title(last)
        number, day, does = self.plan(last, person, wanted, name)
        assert does and self.check_hike(number, language, day=day) == name, self.telegram.sent[number]["text"]
        self.remember("h", number, name)
        if day > self.today():
            text, then = self.telegram.sent[number]["text"], self.starts_to_change(number, person)
            another = self.brings(number, person, f"h{then}")
            found = self.check_hike(another, language, day=day)
            assert found != name, f"{name} again"
            self.remember("h", another, found)
            self.takes_or_leaves(number, person, text, another)

    def plan_half_a_day(self, last: int, person: int, wanted: date | None) -> None:
        if not (name := self.title(last)):
            return  # all was closed
        language = self.language[person]
        number, day, does = self.plan(last, person, wanted, name)
        googled = day <= self.today() + timedelta(days=6)  # Google knows these days, and may call a place closed
        if not does:
            assert googled and last not in self.climbed, self.telegram.sent[number]["text"]
            assert SAYS_OF_A_DAY[language]["not then"] in self.telegram.sent[number]["text"]
            self.trips["not that day"] += 1
            return
        assert self.check_trip(number, language, day=day) == name, self.telegram.sent[number]["text"]
        self.remember("t", number, name)
        if last not in self.climbed:
            before, after = self.sights(last), self.sights(number)
            assert after <= before and (after == before or googled), (before, after)
        text, then = self.telegram.sent[number]["text"], self.starts_to_change(number, person)
        another = self.brings(number, person, f"t{then}")
        if found := self.check_trip(another, language, day=day):
            self.remember("t", another, found)
            self.takes_or_leaves(number, person, text, another)
        else:
            self.leaves_it(number, person, text)

    def plan_what_is_near(self) -> None:
        """In every chat, somebody plans the nearest hike and half day to a station, for a day that Google doesn't know
        yet. Those come from their place among the nearest, but it's this hike and this half day that is planned."""
        for turn, chat in enumerate(ALLOWED):
            person, day = self.somebody(chat, turn * len(ALLOWED)), self.today() + timedelta(days=9)
            language = self.language[person]
            chosen, card = next(one for one in self.cards.items() if self.telegram.sent[one[1]]["chat"] == chat)
            for what in "ht":
                found, near, _ = self.near(what, card, person, chosen)
                if not found:
                    continue  # all was closed
                number, _, does = self.plan(near, person, day, found)
                check = self.check_hike if what == "h" else self.check_trip
                assert does and check(number, language, chosen=chosen, day=day) == found, self.telegram.sent[number]
                assert self.planned_as(chat, self.idea(number), day)
                self.remember(what, number, found)

    def look_at_the_plans(self) -> None:
        """In every chat, somebody asks for the plans and opens one of each kind. One of them is cancelled and comes
        back, one moves to another day, and somebody cancels one that another person is changing."""
        for turn, chat in enumerate(ALLOWED):
            person = self.somebody(chat, turn * len(ALLOWED))
            language, older = self.language[person], self.asks_for_the_plans(chat, person)
            number = self.asks_for_the_plans(chat, person)
            shown = list(self.plans_of(chat))[:SHOWN]
            opened = [self.open(number, person, its) for its in {self.agreed[chat][n][0][0]: n for n in shown}.values()]
            one, other = random.choice(opened), random.choice(opened)
            number = self.goes_back(one, person)
            self.undoes(one, person, self.cancels(one, person))

            _, day = its = self.agreed[chat][self.number_of(other)]
            again = self.open(number, person, self.number_of(other))
            self.starts_to_change(other, person)
            moved, then, does = self.plan(other, person, self.today() + timedelta(days=40), self.about(other))
            assert does and then != day and its not in self.agreed[chat].values()
            assert self.look_at(moved, language, then, drawn=its[0][0] != "o") == self.about(again)
            self.is_told_that_it_changed(again, person, random.choice(("e:.+", "z:.+")))

            again = self.open(number, person, self.number_of(moved))
            suffix = self.starts_to_change(moved, person)
            self.changing = None
            self.cancels(again, person)
            another = self.brings(moved, person, f"[dht]{suffix}")  # it isn't about changing a plan any more
            self.look_at(another, language, then)
            before = self.telegram.sent[older]  # whose plans have changed since
            tap = self.telegram.tap(chat, person, older, suffix.replace(f"@{then:%Y%m%d}", "v"))
            self.telegram.wait("the older list", lambda n=older, b=before: self.telegram.sent[n] is not b)  # type: ignore[misc]
            assert self.telegram.answered[tap].startswith(SAYS_OF_PLANS[language]["since"])
            self.check_the_plans(older, language)

    def look_at(self, number: int, language: str, day: date, drawn: bool = True) -> str:
        """Checks what came for a day, whatever that is. The bot counts it as drawn, but for a station that nobody drew.
        Gives its name, or nothing if all was closed."""
        what, name = self.check_any(number, language, day)
        if name and (drawn or what != "d"):
            self.remember(what, number, name)
        return name

    def number_of(self, number: int) -> int:
        """The plan that a message is about."""
        [its] = {int(n) for n in re.findall(r"~(\d+)", json.dumps(self.telegram.sent[number]["rows"]))}
        return its

    def turn_a_plan(self) -> None:
        """A planned station with more places than fit. While somebody changes it, 🔄 shows the others, and ↩️ brings the
        planned ones back. ✅ plans the others: then they come from the list too."""
        for chat in (ANNA, BEN):
            language = self.language[chat]
            card = next(
                card
                for name, card in self.cards.items()
                if self.telegram.sent[card]["chat"] == chat and len(self.stations[name]["walks"]) > 3
            )
            number, day, _ = self.plan(card, chat, self.today() + timedelta(days=50), self.about(card))
            name, first, text = (
                self.check(number, language, day),
                self.names(number),
                self.telegram.sent[number]["text"],
            )
            self.starts_to_change(number, chat)
            self.turns_into(number, chat, r"o:\w+:\d+:1@.+")
            assert self.check(number, language, day) == name and self.names(number) != first
            self.leaves_it(number, chat, text)
            self.starts_to_change(number, chat)
            self.turns_into(number, chat, r"o:\w+:\d+:1@.+")
            others = self.names(number)
            self.takes_it(number, chat)
            opened = self.open(self.asks_for_the_plans(chat, chat), chat, self.number_of(number))
            assert self.names(opened) == others != first, (others, first)

    def asks_for_the_plans(self, chat: int, person: int) -> int:
        """Gives the number of the message that lists them."""
        self.ask(chat, person, "/plans@proof_bot" if chat < 0 else "/plans")
        self.lists[chat] = number, language = len(self.telegram.sent), self.language[person]
        self.check_the_plans(number, language)
        return number

    def goes_back(self, number: int, person: int) -> int:
        """Taps 📌 below a plan. Gives the number of the list that comes, which is the one that changes from then on."""
        self.lists[self.telegram.sent[number]["chat"]] = new, language = (
            self.brings(number, person, "q"),
            self.language[person],
        )
        self.check_the_plans(new, language)
        return new

    def plans_of(self, chat: int) -> dict[int, tuple[str, date]]:
        """By their numbers, in the order of the list."""
        return dict(sorted(self.agreed[chat].items(), key=lambda one: (one[1][1], one[0])))

    def called(self, idea: str, language: str, short: bool = False) -> str:
        """An idea's line in the list, or `short` on its button."""
        kind, found = idea[0], self.found(idea)
        if found is None:
            return SAYS_OF_PLANS[language]["gone"]
        name, english = found
        if short:
            return f"{ {'o': '🚇', 's': '🧭'}.get(kind, '⛰️') } {name if language == 'zh' else english}"
        trips = SAYS_OF_TRIPS[language]
        before = {"o": "🚇 ", "i": "⛰️ ", "s": trips["title"], "j": trips["with a hike"]}[kind]
        return f"{before}{name if language == 'zh' else f'{english} {name}'}"

    def found(self, idea: str) -> tuple[str, str] | None:
        """The names of its hike or station."""
        kind, thing, *_ = idea.split(":")
        if kind in "ij":
            named = {hike["id"]: (name, hike["english"]) for name, hike in self.hikes.items()}
        else:
            named = {self.key(name): (name, station["english"]) for name, station in self.stations.items()}
        return named.get(thing)

    def check_the_last_list(self, chat: int) -> None:
        """It changes with the plans, just after the message where somebody tapped."""
        if chat in self.lists:
            self.check_the_plans(*self.lists[chat])

    def check_the_plans(self, number: int, language: str) -> None:
        """That a list says what is planned in its chat, by day, and nothing else, with one button for each."""
        chat, says = self.telegram.sent[number]["chat"], SAYS_OF_PLANS[language]
        plans, rows, days = self.plans_of(chat), [], dict[date, list[str]]()
        for its, (idea, day) in list(plans.items())[:SHOWN]:
            over = f" · {says['ask']}" if day < self.today() else ""
            days.setdefault(day, [f"📅 {in_words(day, language)}{over}"]).append(self.called(idea, language))
            when = f"{day.month}/{day.day}" if language == "zh" else f"{day.day} {day:%b}"
            rows.append([(f"{self.called(idea, language, short=True)} · {when}", f"v~{its}")])

        parts = [says["title" if plans else "none"], *("\n".join(lines) for lines in days.values())]
        parts += [says["more"].format(len(plans) - SHOWN)] if len(plans) > SHOWN else []
        parts += [says["hint"]] if plans else []

        def as_it_must_be() -> bool:
            message = self.telegram.sent[number]
            buttons = [[(b["text"], b["callback_data"]) for b in row] for row in message["rows"]]
            fine = buttons == rows if plans else [data for [(_, data)] in buttons] == ["d", "h", "t"]
            return fine and message["text"].split("\n\n") == parts

        self.telegram.wait(f"a list of {parts} with {rows}", as_it_must_be, 5)
        self.done["lists"] += 1

    def open(self, number: int, person: int, its: int) -> int:
        """Taps a plan in the list. The same idea for the same day comes below it, with today's forecast, and buttons to
        change or cancel it. Gives the number of the message."""
        before, language = self.telegram.sent[number], self.language[person]
        idea, day = self.agreed[before["chat"]][its]
        new = self.brings(number, person, f"v~{its}")
        assert self.telegram.sent[number] is before, "the list is gone"
        assert (
            self.look_at(new, language, day, drawn=False) == (self.found(idea) or [""])[0]
            and self.number_of(new) == its
        ), idea
        self.done["opened"] += 1
        return new

    def they_went(self) -> None:
        """In every chat, somebody says that they went on a hike that was planned for yesterday, undoes it, and says it
        again, and that they are at a station today. They didn't go on a second hike, and a third is for another day
        now. From then on, the bot tells of the first two whenever they come up."""
        today, yesterday = self.today(), self.today() - timedelta(days=1)
        closed = self.out()["closed"] | self.out()["noticed"]
        dry = sorted(self.hikes.keys() - closed - self.flooded - self.on_the_hill)
        for turn, chat in enumerate(ALLOWED):
            person = self.somebody(chat, turn * len(ALLOWED))
            language, says = self.language[person], SAYS_OF_PLANS[self.language[person]]
            hike, other, third = (f"i:{self.hikes[name]['id']}" for name in random.sample(dry, 3))

            old, its = self.was_planned(chat, person, hike, yesterday)
            assert self.telegram.sent[old]["rows"] == self.asks_whether(hike, yesterday, its, language)
            tap = self.telegram.tap(chat, person, old, f"e:{hike}@{yesterday:%Y%m%d}~{its}")  # as one from before has
            answer = self.brings(self.asks_for_the_plans(chat, person), person, f"v~{its}")
            assert self.telegram.answered[tap].startswith(says["over"]) and says["ask"] in self.telegram.answered[tap]
            message = self.telegram.sent[answer]
            parts = [self.called(hike, language), f"📅 {in_words(yesterday, language)}", says["ask"]]
            assert message["text"].split("\n\n") == parts, message["text"]
            assert message["rows"] == self.asks_whether(hike, yesterday, its, language), message["rows"]
            self.goes(answer, person)
            self.is_told_that_it_changed(old, person, "z:.+")
            self.undoes(answer, person, (*self.went[chat].pop(its), its))
            self.goes(answer, person)

            planned = {idea.split(":")[1] for idea, _ in self.agreed[chat].values()}
            name = random.choice([name for name in sorted(self.worth) if self.key(name) not in planned])
            self.ask(chat, person, "/start@proof_bot" if chat < 0 else "/start")
            self.puts_in(person, len(self.telegram.sent), f"o:{self.key(name)}:7:0", today)
            [its] = [n for n, (idea, _) in self.agreed[chat].items() if idea.split(":")[1] == self.key(name)]
            self.goes(self.open(self.lists[chat][0], person, its), person)
            self.ask(chat, person, f"/mrt@proof_bot {name}" if chat < 0 else name)
            told = self.done["told of having been there"]
            assert self.check(len(self.telegram.sent), language) == name
            assert self.done["told of having been there"] == told + 1

            number, its = self.was_planned(chat, person, other, yesterday)
            self.undoes(number, person, self.cancels(number, person))
            self.cancels(number, person)

            number, self.changing = self.was_planned(chat, person, third, today - timedelta(days=WAITS))
            wanted, name = today + timedelta(days=20), (self.found(third) or ("",))[0]
            moved, day, does = self.plan(number, person, wanted, name)
            assert does and self.check_hike(moved, language, day=day) == name and day == wanted
            self.remember("h", moved, name)
            self.is_told_that_it_changed(number, person, "g:.+")

            before = self.telegram.sent[number]
            forgotten = today - timedelta(days=WAITS + 1)
            tap = self.telegram.tap(chat, person, number, f"r:{hike}@{forgotten:%Y%m%d}~{max(self.numbers) + 1}")
            self.asks_for_the_plans(chat, person)
            assert self.telegram.answered[tap] == says["over"] and self.telegram.sent[number] is before

    def was_planned(self, chat: int, person: int, idea: str, day: date) -> tuple[int, int]:
        """A plan whose day is over. One can't make such a plan, but one can undo that it was cancelled, and that button
        carries all of it. Gives the number of its message, and its own."""
        self.ask(chat, person, "/start@proof_bot" if chat < 0 else "/start")
        number, its = len(self.telegram.sent), max(self.numbers) + 1
        before = self.telegram.sent[number]
        self.telegram.tap(chat, person, number, f"r:{idea}@{day:%Y%m%d}~{its}")
        self.telegram.wait(f"{idea} to be planned", lambda: self.telegram.sent[number] is not before)
        self.agreed[chat][its] = (idea, day)
        self.numbers.add(its)
        self.check_the_last_list(chat)
        return number, its

    @staticmethod
    def asks_whether(idea: str, day: date, its: int, language: str) -> list[list[dict[str, str]]]:
        """The buttons below a plan whose day is over."""
        says, then = SAYS_OF_PLANS[language], f"@{day:%Y%m%d}~{its}"
        rows = [
            [("went", f"g:{idea}{then}"), ("not", f"z:{idea}{then}")],
            [("later", f"p:{idea}~{its}")],
            [("see", "q")],
        ]
        return [[{"text": says[what], "callback_data": data} for what, data in row] for row in rows]

    def goes(self, number: int, person: int) -> None:
        """Taps 🏁 on a plan, and once more, as people do. Then it's no plan any more."""
        message, says = self.telegram.sent[number], SAYS_OF_PLANS[self.language[person]]
        [data] = [b["callback_data"] for row in message["rows"] for b in row if b.get("callback_data", "")[:2] == "g:"]
        said = self.turns_into(number, person, re.escape(data))
        self.telegram.tap(message["chat"], person, number, data)
        its = int(data.partition("~")[2])
        before = self.badges_of(message["chat"], self.language[person])
        idea, day = self.went[message["chat"]][its] = self.agreed[message["chat"]].pop(its)
        assert data == f"g:{idea}@{day:%Y%m%d}~{its}" and said.startswith(says["noted"]), (data, said)
        now = self.badges_of(message["chat"], self.language[person])
        new = [f"{sign} {name}" for sign, names in now.items() for name in names if name not in before[sign]]
        earned = says["new"] + ("、" if self.language[person] == "zh" else ", ").join(new) if new else says["badges"]
        assert said.endswith(earned) if new else "🏅" not in said, (said, new)
        assert len(said) <= 200, said
        rows = [(says["undo it"], f"r{data[1:]}"), (earned, "f"), (says["see"], "q")]
        expected = [[{"text": text, "callback_data": carried}] for text, carried in rows]
        assert self.telegram.sent[number]["rows"] == expected, (self.telegram.sent[number]["rows"], expected)
        self.done["badges"] += len(new)
        self.check_the_last_list(message["chat"])
        self.done["came true"] += 1

    def plans_after_the_restart(self) -> None:
        """The bot still has them, and the buttons on lists and plans from before it still work."""
        for turn, chat in enumerate(ALLOWED):
            person, (old, _) = self.somebody(chat, turn * len(ALLOWED)), self.lists[chat]
            self.check_the_last_list(chat)
            soon, shut = self.today() + timedelta(days=3), self.out()["closed"] | self.out()["noticed"]
            shown = list(self.plans_of(chat).items())[:SHOWN]  # there's a storm on the first days
            fine = [n for n, (idea, day) in shown if day > soon and (self.found(idea) or [""])[0] not in shut]
            self.open(old, person, random.choice(fine))
            plans = self.agreed[chat]
            mine = [
                n
                for n, message in self.telegram.sent.items()
                if message["chat"] == chat
                and n <= self.telegram.old
                and '"e:' in json.dumps(message["rows"])
                and plans.get(self.number_of(n)) == (self.idea(n), self.day_of(n))
            ]
            number = random.choice(mine)
            text = self.telegram.sent[number]["text"]
            self.starts_to_change(number, person)
            self.leaves_it(number, person, text)
            self.undoes(number, person, self.cancels(number, person))
            self.asks_for_the_plans(chat, person)

    def open_in_the_storm(self) -> None:
        """A plan for tomorrow in the district where it thunders on all the days. The answer says why it won't do, below
        the list. It has the calendar, where another day moves the plan, and another hike for the same day, and one can
        cancel it."""
        for person in (ANNA, BEN):
            language, name = self.language[person], random.choice(sorted(self.flooded - self.shut - self.named))
            tomorrow, week = (self.today() + timedelta(days=ahead) for ahead in (1, 7))
            idea = f"i:{self.hikes[name]['id']}"
            self.ask(person, person, "/start")
            self.puts_in(person, len(self.telegram.sent), idea, tomorrow)
            [its] = [n for n, one in self.agreed[person].items() if one == (idea, tomorrow)]
            number = self.asks_for_the_plans(person, person)
            answer = self.brings(number, person, f"v~{its}")
            text = self.telegram.sent[answer]["text"]
            assert SAYS_OF_A_DAY[language]["not then"] in text and name in text, text
            assert ("雷雨" if language == "zh" else "thunder") in text, text
            self.goes_back(answer, person)
            plan = self.cancels(answer, person)
            number = self.goes_back(answer, person)
            self.undoes(answer, person, plan)

            answer, self.changing = self.brings(number, person, f"v~{its}"), its
            other = self.brings(answer, person, f"h{self.then(tomorrow)}")
            self.remember("h", other, self.check_hike(other, language, day=tomorrow))
            if person == BEN:
                self.takes_it(other, person)
                continue
            self.press(answer, person, f"w:{idea}{self.then(week)}")
            self.telegram.wait("the hike", lambda n=answer: self.telegram.sent[n].get("gone", False))  # type: ignore[misc]
            self.others += 1
            new = len(self.telegram.sent)
            self.agree(new, idea, week)
            assert self.check_hike(new, language, day=week) == name
            self.remember("h", new, name)

    def many_plans(self) -> None:
        """More than the list shows, and two that are no longer in the data. Then all are cancelled, one after the
        other, until the list is empty."""
        day = self.today() + timedelta(days=100)
        for person in (ANNA, BEN):
            language = self.language[person]
            self.ask(person, person, "/start")
            helps = len(self.telegram.sent)
            gone = ["i:gone", "s:X99:Q1"]
            for idea in [*(f"i:{hike['id']}" for hike in self.hikes.values()), *gone]:
                self.puts_in(person, helps, idea, day + timedelta(days=idea == gone[1]))
            over = self.telegram.tap(person, person, helps, f"k:i:gone@{self.today() - timedelta(1):%Y%m%d}")
            number = self.asks_for_the_plans(person, person)
            assert self.telegram.answered[over] == SAYS_OF_PLANS[language]["over"]
            assert len(self.agreed[person]) > SHOWN
            while self.agreed[person]:
                its, (idea, then) = next(iter(self.plans_of(person).items()))
                if idea in gone:
                    new = self.brings(number, person, f"v~{its}")
                    assert self.telegram.sent[new]["text"].startswith(SAYS_OF_PLANS[language]["gone"])
                    carried = [one["callback_data"][0] for one in self.telegram.sent[new]["buttons"].values()]
                    assert carried == ["z", "q"], "a plan that is gone can't be changed"
                    self.undoes(new, person, self.cancels(new, person))
                    self.cancels(new, person)
                    continue
                before = self.telegram.sent[helps]
                self.telegram.tap(person, person, helps, f"z:{idea}@{then:%Y%m%d}~{its}")
                self.telegram.wait("the undo button", lambda n=helps, b=before: self.telegram.sent[n] is not b)  # type: ignore[misc]
                del self.agreed[person][its]
                self.done["cancelled"] += 1
                self.check_the_last_list(person)

    def title(self, number: int) -> str:
        """The Chinese name of the hike or the station that a message is about, which comes last. None if it's about
        nothing."""
        first = self.telegram.sent[number]["text"].splitlines()[0]
        names = [name for name in (*self.hikes, *self.stations) if first.endswith(name) and first[0] in "⛰🧭"]
        return max(names, key=len, default="")

    def sights(self, number: int) -> set[str]:
        """The places of a half day, by their links, without the meal."""
        links = re.findall(r'^(?:🌙 )?<a href="([^"]+)"', self.telegram.sent[number]["html"], re.MULTILINE)
        return set(links)

    def plan_in_the_storm(self) -> None:
        """A hike from the fine days, in the district where it thunders on all the days. Tomorrow it won't do, and the
        question says why. A week from now nobody knows, and it comes and says so."""
        number = next(
            n
            for n, message in self.telegram.sent.items()
            if self.is_hike(message, self.flooded) and SAYS_OF_A_DAY["zh"]["plan"] in message["buttons"]
        )
        chat, name = self.telegram.sent[number]["chat"], self.title(number)
        person = self.somebody(chat)
        language, soon = self.language[person], self.today() + timedelta(days=1)
        question, _, does = self.plan(number, person, soon, name)
        message, words = self.telegram.sent[question], SAYS_OF_A_DAY[language]
        assert not does and words["not then"] in message["text"] and name in message["text"], message["text"]
        assert ("雷雨" if language == "zh" else "thunder") in message["text"], message["text"]
        other = self.brings(question, person, f"h@{soon:%Y%m%d}")
        self.remember("h", other, self.check_hike(other, language, day=soon))
        self.takes_it(other, person)
        week, before = self.today() + timedelta(days=7), message
        self.press(question, person, f"w:i:\\w+@{week:%Y%m%d}")
        self.telegram.wait("the hike", lambda: self.telegram.sent[question] is not before)
        number = len(self.telegram.sent)
        self.others += 1
        assert self.telegram.sent[question].get("gone")
        self.agree(number, self.idea(number), week)
        assert self.check_hike(number, language, day=week) == name
        self.remember("h", number, name)

    def is_hike(self, message: dict[str, Any], names: Collection[str]) -> bool:
        """Whether it's one of these hikes, and no half day."""
        first = message["text"].partition("\n")[0]
        return first.startswith("⛰️ ") and "半日遊" not in first and "Half" not in first and first.endswith((*names,))

    def plan_a_far_one(self, chinese: str, english: str) -> None:
        """While no hike will do on the next days, or no forecast can be read: the bot says so for tomorrow, but for a
        week from now a hike comes."""
        for person, words in ((ANNA, chinese), (BEN, english)):
            tomorrow, week = (self.today() + timedelta(days=ahead) for ahead in (1, 7))
            self.ask(person, person, "/hike")
            number, _, _ = self.plan(len(self.telegram.sent), person, tomorrow)
            answer, then = self.telegram.sent[number], f"@{tomorrow:%Y%m%d}"
            assert words in answer["text"], answer["text"]
            carried = [button["callback_data"] for button in answer["buttons"].values()]
            assert carried == [f"h{then}", f"d{then}", "p:h"], carried
            number, day, _ = self.plan(number, person, week)
            self.remember("h", number, self.check_hike(number, self.language[person], day=day))
            self.takes_it(number, person)

    def days_that_are_over(self) -> None:
        """A button for a day that is over is as good as one without a day; and what only fills the calendar does
        nothing."""
        last, over, count = self.last["/hike", ANNA], self.today() - timedelta(days=1), len(self.telegram.sent)
        filler = self.telegram.tap(ANNA, ANNA, last, "x")
        self.telegram.tap(ANNA, ANNA, last, f"h@{over:%Y%m%d}")
        self.telegram.wait("a hike", lambda: len(self.telegram.sent) > count)
        self.others += 1
        assert self.telegram.answered[filler] == "", self.telegram.answered[filler]
        days = Counter(self.days)
        self.remember("h", count + 1, self.check_hike(count + 1, self.language[ANNA]))
        self.days = days  # nobody drew it

    def names(self, number: int) -> list[str]:
        return re.findall(r'<a href="[^"]+">([^<]+)</a>', self.telegram.sent[number]["html"])

    def turn(self, chat: int, number: int) -> None:
        """Taps "other places" until the first come back: each place of the station comes once, in the same message, and
        for the same day if somebody chose one."""
        found = re.search(r'"d@(\d{8})~?(\d*)"', json.dumps(self.telegram.sent[number]["buttons"]))
        day = datetime.strptime(found[1], "%Y%m%d").date() if found else None
        self.changing = its if found and (its := int(found[2] or 0)) in self.agreed[chat] else None
        person, station = chat, self.telegram.sent[number]["text"].splitlines()[0].rsplit(" ", 1)[-1]
        first, seen, count = self.names(number), Counter(self.names(number)), len(self.telegram.sent)
        while True:
            before, onward = self.names(number), SAYS[self.language[person]][1]
            self.telegram.tap(chat, person, number, self.telegram.sent[number]["buttons"][onward]["callback_data"])
            self.telegram.wait("other places", lambda b=before: self.names(number) != b)  # type: ignore[misc]
            assert self.check(number, self.language[person], day) == station and len(self.telegram.sent) == count
            if self.names(number) == first:
                break
            seen.update(self.names(number))
        self.changing = None
        assert set(seen.values()) == {1} and len(seen) == len(self.stations[station]["walks"]), (station, seen)

    def old_buttons(self) -> None:
        """Anna and Ben tap each kind of button that is gone, on an old message. The bot says so, and nothing else
        happens but the answer to a last question, so that all is done by then."""
        for person in (ANNA, BEN):
            number = self.a_long_one(person)
            before = self.telegram.sent[number]
            taps = [self.telegram.tap(person, person, number, data) for data in OLD_BUTTONS]
            self.telegram.wait("the answers", lambda all_=taps: all(tap in self.telegram.answered for tap in all_))  # type: ignore[misc]
            self.ask(person, person, "/start")
            said = {self.telegram.answered[tap] for tap in taps}
            assert len(said) == 1 and said.pop().startswith(NO_LONGER[self.language[person]]), said
            assert self.telegram.sent[number] is before, "a button that is gone changed the message"

    def a_long_one(self, chat: int) -> int:
        """The chat's newest draw that has more places than fit in one message."""
        numbers = [n for n, message in self.telegram.sent.items() if message["chat"] == chat]
        others = SAYS[self.language[chat]][1]
        return next(n for n in reversed(numbers) if others in self.telegram.sent[n]["buttons"])

    def ask(self, chat: int, person: int, text: str, to: int | None = None) -> dict[str, Any]:
        before = len(self.telegram.sent)
        self.telegram.write(chat, person, text, to)
        self.telegram.wait(f"an answer to {text}", lambda: len(self.telegram.sent) > before)
        self.others += 1
        return self.telegram.sent[before + 1]

    def lets_friends_in(self) -> None:
        """Anna does, who owns the bot. Before that, Ben gets nothing but the id that Anna needs for it. Caro has never
        pressed START, so the bot can't tell them. A group comes in once Anna uses the bot there, and with no other."""
        says, there = SAYS_OF_THE_WHITELIST["zh"], "@proof_bot"
        self.is_told_their_id(BEN)
        self.gets_nothing(*((BEN, BEN, text) for text in ("/draw", "頂溪", "/whitelist", f"/whitelist {BEN}")))
        self.lists_them()
        self.lets_in(BEN)
        number = self.lists_them()
        self.takes_off(BEN, "remove")
        self.turns_into(number, ANNA, f"a:{BEN}:1")  # which is still there, on the older list
        self.check_the_whitelist(number)
        self.lets_in(BEN)
        self.whitelist[CARO] = False
        for asked, answer in (
            (BEN, says["already"].format(f"{NAMES[BEN]} · {BEN}")),
            (CARO, says["unseen"].format(CARO)),
            (ANNA, says["already"].format(f"{NAMES[ANNA]} · {ANNA}")),
            ("remove 1009", says["not on it"].format(1009)),
        ):
            told = self.ask(ANNA, ANNA, f"/whitelist {asked}")
            assert (told["chat"], told["text"], told["rows"]) == (ANNA, answer, []), told
        for wrong in ("@caro", f"{GROUP}", "0", "1003 1004", "remove", "add 1004", "1" * 20):
            assert self.ask(ANNA, ANNA, f"/whitelist {wrong}")["text"].startswith(says["no id"]), wrong

        self.gets_nothing((BEN, BEN, "/whitelist"), (BEN, BEN, f"/whitelist {STRANGER}"))  # Ben is in, but no owner
        self.gets_nothing((GROUP, BEN, f"/mrt{there}"), (OTHER_GROUP, BEN, f"/mrt{there}"), (GROUP, ANNA, "頂溪"))
        for group in (GROUP, OTHER_GROUP):
            for person in (ANNA, DORA):  # whoever is there may use it from then on
                assert self.ask(group, person, f"/mrt{there}")["chat"] == group
            self.whitelist[group] = False
        self.gets_nothing((GROUP, ANNA, f"/whitelist{there}"))  # there, others would see the names
        number = self.lists_them()
        for friend in (BEN, CARO):
            self.lets_google(number, friend, True)

    def is_told_their_id(self, person: int) -> None:
        """Somebody who isn't on the whitelist presses START. They can copy their id, or run a bot of their own."""
        told, says = self.ask(person, person, "/start"), SAYS_OF_THE_WHITELIST[self.language[person]]
        assert told["chat"] == person and says["id"].format(person) in told["text"], told["text"]
        assert f"<code>{person}</code>" in told["html"] and f'<a href="{CODE}">' in told["html"], told["html"]
        assert told["rows"] == [[{"text": says["copy"], "copy_text": {"text": f"{person}"}}]], told["rows"]

    def lets_in(self, friend: int) -> None:
        """Anna does, and they have pressed START: first they are told, with what the bot can do, and then Anna is."""
        before = len(self.telegram.sent)
        self.telegram.write(ANNA, ANNA, f"/whitelist {friend}")
        self.telegram.wait("the two answers", lambda: len(self.telegram.sent) >= before + 2)
        self.others += 2
        self.whitelist[friend] = False
        welcome, answer = (self.telegram.sent[before + number] for number in (1, 2))
        assert (welcome["chat"], answer["chat"]) == (friend, ANNA), (welcome, answer)
        assert welcome["text"].startswith(SAYS_OF_THE_WHITELIST[self.language[friend]]["welcome"]), welcome["text"]
        assert [one["callback_data"] for one in welcome["buttons"].values()] == ["d", "h", "t", "m", "q"], welcome
        assert answer["text"] == SAYS_OF_THE_WHITELIST["zh"]["in"].format(f"{NAMES[friend]} · {friend}"), answer["text"]

    def takes_off(self, friend: int, word: str) -> None:
        said = self.ask(ANNA, ANNA, f"/whitelist {word} {friend}")["text"]
        assert said == SAYS_OF_THE_WHITELIST["zh"]["off"].format(f"{NAMES[friend]} · {friend}"), said
        del self.whitelist[friend]

    def gets_nothing(self, *writes: tuple[int, int, str]) -> None:
        """Nobody gets an answer to these. The bot takes one thing after the other, so once Anna has the answer to a
        last question, it has seen them."""
        before = len(self.telegram.sent)
        for write in writes:
            self.telegram.write(*write)
        assert self.ask(ANNA, ANNA, "/mrt")["chat"] == ANNA and len(self.telegram.sent) == before + 1, writes

    def lists_them(self) -> int:
        """Anna asks for the whitelist. Gives the number of the message."""
        self.ask(ANNA, ANNA, "/whitelist")
        number = len(self.telegram.sent)
        self.check_the_whitelist(number)
        return number

    def check_the_whitelist(self, number: int) -> None:
        """That it has whom Anna let in, and nobody else, and for each person a switch for Google. The bot learns a name
        only from Telegram, which has none of whoever never wrote to it."""
        message, says = self.telegram.sent[number], SAYS_OF_THE_WHITELIST["zh"]
        names = {one: NAMES[one] if one in self.telegram.known else "" for one in self.whitelist}
        lines = [("👥 " if one < 0 else "") + (f"{name} · {one}" if name else f"{one}") for one, name in names.items()]
        title, listed, _, *google = message["text"].split("\n\n")
        assert (message["chat"], title, listed.splitlines()) == (ANNA, "🔑 白名單", lines or [says["nobody"]]), message
        friends = {one: may for one, may in self.whitelist.items() if one > 0}
        assert google == ([says["google"]] if friends else []), google
        assert [button for row in message["rows"] for button in row] == [
            {"text": f"{'✅' if may else '⬜'} {names[one] or one}", "callback_data": f"a:{one}:{int(not may)}"}
            for one, may in friends.items()
        ], message["rows"]

    def lets_google(self, number: int, friend: int, may: bool) -> None:
        """Anna taps their name on the whitelist, which changes in place."""
        self.turns_into(number, ANNA, f"a:{friend}:{int(may)}")
        self.whitelist[friend] = may
        self.check_the_whitelist(number)

    def spends_nothing(self) -> None:
        """While Anna doesn't let Caro ask Google, none of Caro's half days costs a question, however it comes; nor does
        one of Dora's, who is only in the group. Caro can't turn it on. Then Anna takes Caro off the whitelist, and
        lets them in again: they still have their plans."""
        number, asked = self.lists_them(), self.google.asked
        self.lets_google(number, CARO, False)
        made_up = self.telegram.tap(CARO, CARO, self.last["/trip", CARO], f"a:{CARO}:1")
        self.unasked = True
        for chat, person in ((GROUP, DORA), (CARO, CARO)):
            self.ask(chat, person, "/trip@proof_bot" if chat < 0 else "/trip")
            half_day = len(self.telegram.sent)
            name = self.check_trip(half_day, self.language[person])
            assert name, "nobody knows that anything is closed"
            self.remember("t", half_day, name)
        assert self.telegram.answered[made_up] == "", self.telegram.answered[made_up]
        self.plan_half_a_day(half_day, CARO, self.today() + timedelta(days=4))
        chosen, card = next(one for one in self.cards.items() if self.telegram.sent[one[1]]["chat"] == CARO)
        self.near("t", card, CARO, chosen)
        soon = [self.today() + timedelta(days=ahead) for ahead in range(1, 7)]  # Google knows the hours of these
        its = next(n for n, (idea, day) in self.plans_of(CARO).items() if idea[0] in "sj" and day in soon)
        self.open(self.asks_for_the_plans(CARO, CARO), CARO, its)
        self.unasked = False
        assert self.google.asked == asked, f"{self.google.asked - asked} questions for whoever may not ask any"

        self.takes_off(CARO, "RM")
        self.gets_nothing((CARO, CARO, "/plans"), (CARO, CARO, "/trip"), (CARO, CARO, "頂溪"))
        self.lets_in(CARO)
        self.asks_for_the_plans(CARO, CARO)
        self.lets_google(self.lists_them(), CARO, True)
        self.ask(CARO, CARO, "/trip")
        if name := self.check_trip(len(self.telegram.sent), self.language[CARO]):
            self.remember("t", len(self.telegram.sent), name)

    def strangers(self) -> int:
        """Everything a stranger can do, then a draw in each chat on the whitelist: the bot takes one thing after the
        other, so once the draws are there, it has seen the rest. Only START gets an answer, which is their id."""
        self.is_told_their_id(STRANGER)
        sent = len(self.telegram.sent)
        texts = (
            "/draw",
            "/hike",
            "/trip",
            "/mrt",
            "/mrt 頂溪",
            "/plans",
            "/badges",
            "/lang",
            "/whitelist",
            "頂溪",
            "hi",
        )
        writes = [(STRANGER, STRANGER, text) for text in (*texts, f"/whitelist {STRANGER}")]
        # Not even a friend gets one, in a group where Anna hasn't used the bot.
        writes += [(STRANGE_GROUP, BEN, text) for text in ("/start", "/draw", "/mrt 頂溪", "/plans", "頂溪")]
        for write in writes:
            self.telegram.write(*write)
        old = self.a_long_one(ANNA)
        buttons = [b["callback_data"] for b in self.telegram.sent[old]["buttons"].values() if "url" not in b]
        buttons += ["h", "t", "l", "l:R", "p:h", "c:0:h", "x", "q", "f", f"w:h@{self.today():%Y%m%d}", *OLD_BUTTONS]
        its, (idea, day) = next(iter(self.plans_of(ANNA).items()))
        buttons += [f"v~{its}", *(f"{does}:{idea}@{day:%Y%m%d}~{its}" for does in "kebzrg"), f"a:{STRANGER}:1"]
        taps = {self.telegram.tap(chat, STRANGER, old, data) for chat in (STRANGER, STRANGE_GROUP) for data in buttons}
        self.draws(len(ALLOWED))
        assert len(self.telegram.sent) == sent + len(ALLOWED), "a stranger got a message"
        got = Counter(message["chat"] for message in self.telegram.sent.values())
        assert got.keys() == {*ALLOWED, STRANGER} and got[STRANGER] == 1, got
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
        commands = ["draw", "hike", "trip", "mrt", "plans", "badges", "lang", "start"]
        everyones = {(0, language): commands for language in ("", "zh")}
        assert telegram.commands == everyones, telegram.commands
        self.lets_friends_in()

        started = time.monotonic()
        self.draws(DRAWS // 2)
        half = time.monotonic() - started
        self.draws(HIKES // 3, "/hike")
        fine, park = dict(self.days), {name for name, hike in self.hikes.items() if hike["park"]} - self.shut
        assert park & self.seen_hikes.keys() == park - self.named_by_the_park, "not each open one in the park came up"
        self.turn(ANNA, self.a_long_one(ANNA))
        self.turn(BEN, self.a_long_one(BEN))
        buttons = self.choose()
        typed = self.type()
        self.type_what_is_unclear()
        self.nearest("h")
        round_ = {chosen: self.onward("h", chosen) for chosen in ("象山", "劍潭", "頂溪")}
        self.draws(TRIPS * 2 // 5 - SILENT_TRIPS, "/trip")  # so that Google still answers the plans
        asked_before, self.google.down = self.google.asked, True
        self.draws(SILENT_TRIPS, "/trip")
        assert self.google.asked - asked_before <= 2 * SILENT_TRIPS, "it asked a silent Google again"
        self.google.down = False
        by_google, googles_share = dict(self.trips), self.google.asked
        self.spends_nothing()
        self.plans((None, 1, 2, 5, 9, 60))
        self.plan_what_is_near()
        self.look_at_the_plans()
        self.turn_a_plan()
        for chat in ALLOWED:
            self.asks_for_the_badges(chat, self.somebody(chat))  # they have none yet
        self.they_went()
        self.earn_badges()
        self.days_that_are_over()
        assert self.google.asked < FREE, self.google.asked
        self.old_buttons()
        of, worth = len(self.stations), len(self.worth)
        chinese = f"🎲 大台北 {of} 個捷運與輕軌站，值得跑一趟的有 {worth} 個。"
        english = f"🎲 Greater Taipei has {of} metro and light rail stations, and {worth} are worth a trip."
        for person, words in ((ANNA, chinese), (BEN, english)):
            help = self.ask(person, person, "/start")
            assert help["text"].startswith(words), help["text"]
            assert [one["callback_data"] for one in help["buttons"].values()] == ["d", "h", "t", "m", "q"], help[
                "buttons"
            ]
            assert "data.gov.tw/dataset/7777" in help["html"] and "openstreetmap.org/copyright" in help["html"]
            assert "data.gov.tw/dataset/145689" in help["html"] and "opendata.cwa.gov.tw" in help["html"]
            assert "www.ymsnp.gov.tw" in help["html"] and "newtaipei.travel" in help["html"], help["html"]
            assert "www.northguan-nsa.gov.tw" in help["html"], help["html"]
        menu = self.brings(len(telegram.sent), BEN, "m")
        assert self.ask(BEN, BEN, "/lang")["text"].startswith("好")
        self.language[BEN] = "zh"

        self.restart(STORM)
        annas = {(ANNA, language): [*commands, "whitelist"] for language in ("", "zh")}
        assert telegram.commands == {**everyones, **annas}, telegram.commands  # Anna has pressed START by now
        self.lists_them()
        in_storms = self.hikes.keys() - self.shut - self.named - self.flooded - self.on_the_hill  # each comes up again
        maps_ = {files("adventopia").joinpath("maps", f"{self.hikes[one]['id']}.jpg").read_bytes() for one in in_storms}
        forgotten = telegram.files.pop(next(file for file, map_ in telegram.files.items() if map_ in maps_))
        started = time.monotonic()
        self.turn(ANNA, self.a_long_one(ANNA))  # its buttons are from before the restart, and so are the next five
        self.draws(DRAWS // 2 - 2 * len(ALLOWED))  # which also checks that Ben's Chinese and the last ones are kept
        half += time.monotonic() - started
        self.old_buttons()  # Ben's Telegram is English, but he chose Chinese by now
        for data in ("l:BL", "l", "l:R", rf"o:{self.key('象山')}:\d+:0"):  # on lines from before the restart
            self.turns_into(menu, BEN, data)
        assert self.check(menu, "zh") == "象山"
        self.plans_after_the_restart()
        for chat in ALLOWED:
            self.asks_for_the_badges(chat, self.somebody(chat))
        others = self.strangers()  # with five more draws
        self.nearest("t")
        self.draws(TRIPS * 3 // 5, "/trip")
        assert self.google.asked == FREE, self.google.asked
        round_["half days"] = self.onward("t", "頂溪")
        assert self.ask(BEN, BEN, "/lang")["text"].startswith("OK")
        self.language[BEN] = "en"
        self.seen_hikes.clear()
        self.draws(HIKES * 2 // 3 - BLIND, "/hike")
        in_the_storm = self.seen_hikes.keys() | set()
        self.plan_in_the_storm()
        self.open_in_the_storm()
        self.nearest("h")

        self.restart(HALF)
        self.seen_hikes.clear()
        self.draws(BLIND, "/hike")
        in_taipei = len(self.seen_hikes)
        self.nearest("h")

        self.restart(TYPHOON)
        self.no_hike("到後天都沒有合適的山", "No hike will do")
        self.plan_a_far_one("沒有合適的山", ": no hike will do.")
        self.restart(DOWN)
        self.no_hike("現在讀不到氣象署的預報", "I can't read the weather office's forecast")
        self.plan_a_far_one("現在讀不到氣象署的預報", "I can't read the weather office's forecast")
        self.many_plans()
        self.draws(len(ALLOWED))

        draws, places = sum(self.seen_stations.values()), len(self.seen_places)
        assert draws == DRAWS and sum(self.days.values()) == HIKES, (draws, self.days)
        assert self.seen_stations.keys() <= self.worth and self.seen_trips.keys() <= self.half_days
        assert len(telegram.sent) == DRAWS + HIKES + TRIPS + self.others, telegram.calls
        half_days, hikes = (self.chosen[what].total() for what in "th")
        assert self.trips["none"] <= (TRIPS + half_days) // 20, self.trips
        assert not telegram.pictures, "a picture whose text never came"
        climbs = len(self.climbed)
        planned = self.planned["h"]
        maps = HIKES + climbs + hikes + planned.total()
        assert (sum(self.maps.values()), telegram.calls["sendPhoto"]) == (maps, maps + 1), (telegram.calls, self.maps)
        without = HIKES // len(ALLOWED) + planned[NO_PICTURES]
        without += [*self.climbed.values(), *self.chosen["h"].elements()].count(NO_PICTURES)
        assert (self.maps["none"], self.maps["lost"]) == (without, 1), self.maps
        assert sum(self.climbs.values()) == climbs, (self.climbs, climbs)
        hour = datetime.now(
            TAIPEI
        ).hour  # from two until five it's too late for a hike today, and too soon for tomorrow's
        assert climbs > TRIPS // 20 or 13 <= hour < 18, climbs
        assert telegram.uploads.pop(forgotten) == 2 and set(telegram.uploads.values()) == {1}, telegram.uploads.values()
        open_ = self.hikes.keys() - self.shut - self.named
        assert in_the_storm == in_storms, f"never drawn: {in_storms - in_the_storm}"
        told = open_ - self.named_by_the_park - self.shut_there - self.roped
        assert {round_[one] for one in ("象山", "劍潭", "頂溪")} == {len(told)}, round_
        assert self.seen_on_the_list.keys() == self.listed.keys() - self.shut_there, self.seen_on_the_list
        assert len(self.half_days) - 12 <= round_["half days"] <= len(self.half_days), round_  # a few need daylight
        assert all(self.passed[why] for why in ("closed", "noticed", "unread", "weather")), self.passed
        report("1,000 stations", f"in {len(ALLOWED)} chats: none repeated one of its chat's last {REMEMBERED}")
        report("Which", f"{len(self.seen_stations)} of the {len(self.worth)} worth a trip came up, and no other")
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
        report("In one district", f"thunder on all three days: never {'、'.join(self.flooded)}, which is there")
        report(
            "In one city",
            f"without New Taipei's forecast {BLIND} hikes, on {in_taipei} in Taipei, and none that goes over there; a "
            f"wind warning for New Taipei was on each of its hikes, on no other, and never on {'、'.join(self.roped)}, "
            "which has ropes and came up only without one",
        )
        report("In a typhoon", "no hike, and none while no forecast can be read; stations still come up")
        report(
            "Closed trails", f"never {'、'.join(sorted(self.shut | self.named))}; each message says that nobody checked"
        )
        report(
            "The park",
            f"never {'、'.join(self.named_by_the_park)}, which its notice names; when it didn't answer, its "
            f"{len(park)} open hikes came up, and each message said so",
        )
        report(
            "The scenic area",
            f"{'、'.join(self.on_the_hill)} came with its old notice, whatever a new one said of a festival there or a "
            "closed beach, and never once a new one closed it",
        )
        beside, ended, ending = (
            next(name for name, line in self.listed.items() if line == one) for one in (BESIDE, ENDED, ENDING)
        )
        report(
            "New Taipei's list",
            f"never {'、'.join(self.shut_there)}, which it names; {beside}, which it leaves open, and {ended}, closed "
            f"until yesterday, came with its words, and {ending}, closed until today, only for tomorrow",
        )
        report(
            "Gone buttons", "🚫 不適合我們 and what came after it, on old messages: each tap is told so, and no more"
        )
        report(
            f"{TRIPS} half days",
            f"at {len(self.seen_trips)} stations, and {half_days} near one that somebody chose: "
            f"{self.trips['with a restaurant']} with a restaurant and {self.trips['with a night market']} with a night "
            f"market; none had a place that Google calls closed, and {self.trips['none']} times all was closed",
        )
        report(
            "With a hike",
            f"{climbs} of them, on {len(self.climbs)} hikes; {self.trips['with a hike and a restaurant']} "
            "have a restaurant that is open between the hike and the last bus home",
        )
        bare, its_own = (
            sum(not here for here in of.values())
            for of in ({n: s["walks"] for n, s in self.stations.items()}, self.own)
        )
        report(
            "Choosing",
            f"/mrt, typed or tapped, gives the lines, and their {buttons} buttons open all {len(self.stations)} "
            f"stations in the same message; {bare} of them say that there's no place to recommend",
        )
        report(
            "Typing",
            f"{typed} names and numbers, in Chinese and English, by themselves, after /mrt or as a reply: each opened "
            "its station",
        )
        report(
            "Unclear names",
            "國小 asks which of three, Dinxi and 丁溪 offer 頂溪, and 謝謝 says how to write a name; in a group, "
            "whoever didn't ask the bot got no answer",
        )
        report(
            "Nearest hike",
            f"from each station in fine weather and in a storm: one of its own at {len(self.stations) - its_own}, and "
            "from the others with the ride there, and no nearer one on the same line",
        )
        report(
            "Nearest half day",
            f"from each station: its own at {len(self.half_days)} if it's open, and from the others as for a hike",
        )
        report(
            "Passed over",
            f"a nearer hike that is closed {self.passed['closed']} times, one in a new notice "
            f"{self.passed['noticed']}, one in thunder or wind {self.passed['weather']}, one without a forecast "
            f"{self.passed['unread']}, and a station with nothing at that hour {self.passed['not then']}: each message "
            "said which, and why",
        )
        report(
            "A bit farther",
            f"from 象山, 劍潭 and 頂溪 all {round_['頂溪']} open hikes, and from 頂溪 {round_['half days']} half days: "
            "each once, the nearest first, and then from the start again",
        )
        report(
            "Plan a day",
            f"{self.planned['d'].total()} stations, {planned.total()} hikes and {self.planned['t'].total()} half days "
            "for a day up to 60 days from now: the same idea on that day, and what its buttons bring is for it too; "
            f"{self.trips['not that day']} times Google said that all was closed then, and the question came back",
        )
        report(
            "The plans",
            f"{self.done['planned']} made, {self.done['changed']} changed with ✅ or to another day, "
            f"{self.done['left as it was']} left as they were, {self.done['opened']} opened and "
            f"{self.done['cancelled']} cancelled, also after a restart; the list always had what its chat plans, "
            f"{self.done['lists']} times; {self.done['told']} taps on what was no longer planned were told so",
        )
        report(
            "On LINE",
            f"{self.done['ready for LINE']} times a plan had a button that sends it there: with its own date, never as "
            "today or tomorrow, and nothing from a forecast or Google",
        )
        assert self.done["told of having been there"] > 2 * len(ALLOWED), self.done
        report(
            "Been there",
            f"{self.done['came true']} plans came true, some undone and noted again; from then on, "
            f"{self.done['told of having been there']} messages about these hikes and stations said so, also after a "
            "restart, and no other did",
        )
        report(
            "Badges",
            f"{self.done['badges']} earned with 🏁, each named at once, and {self.done['given back']} given back with "
            f"↩️; /badges had the right count of hikes, metres, stations and lines {self.done['asked for the badges']} "
            "times, in each chat its own, also after a restart",
        )
        report(
            "Without a forecast",
            f"{self.no_forecast_yet} hikes were for a day that it doesn't reach yet, and each said so; for tomorrow "
            "none came in thunder, in a typhoon or while no forecast can be read",
        )
        report(
            "Google",
            f"{by_google['by Google']} half days took {googles_share} questions; at {FREE} it got no more, also after "
            f"the restart; then, while it was down, and for whoever may not ask it, {self.trips['unchecked']} said "
            "that nobody checked the hours",
        )
        report("Languages", "Chinese or English as each person's Telegram, or as they chose; the Chinese name always")
        report(
            "The whitelist",
            "the owner lets friends in by their ids, and groups by using the bot there, and takes them off; a restart "
            "changes nothing; Google got no question for whoever may not ask it, which is up to the owner alone",
        )
        report(
            "Strangers",
            f"{others} messages and taps from two chats that aren't on the whitelist: no answer to any, but START says "
            "the id that the owner needs",
        )
        report(
            "Four restarts",
            "it kept the last stations, hikes, plans, where each chat has been, and languages; old buttons still work",
        )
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
    except AssertionError, KeyError, StopIteration, ValueError:
        print("WRONG\n" + traceback.format_exc(), flush=True)
        return 1
    print("DONE", flush=True)
    time.sleep(60)  # the script outside looks at the bot's log, and then removes both
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(inside() if sys.argv[1:] == ["inside"] else outside())
