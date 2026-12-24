"""Proves that the bot does what docs/brief.md asks: 1,000 draws, strangers, a restart, and no data sources.

    uv run --no-sync python scripts/prove.py

It builds the image and starts it as staging does, on a Docker network with no way out. A stand-in for Telegram (this
same file, in a second container) writes and taps as people would, and checks every answer against places.json. It
needs Docker, no token, and under a minute once the image's base is there. It exits with 1 if anything is wrong."""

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
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "123456:proof-of-the-first-piece"
DRAWS, REMEMBERED = 1000, 20

ANNA, BEN, CARO = 1001, 1002, 1003  # on the list, each in a private chat with the bot
GROUP, OTHER_GROUP = -1001234567890, -2002  # and two groups, everyone in them
ALLOWED = (ANNA, BEN, CARO, GROUP, OTHER_GROUP)
STRANGER, STRANGE_GROUP = 6666, -7777
TELEGRAMS = {ANNA: "zh-hant", BEN: "en", CARO: None, STRANGER: "zh-hant"}  # the language of each one's Telegram


# ---- Outside: the image, the network and the two containers ----


def docker(*arguments: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *arguments], capture_output=True, text=True, encoding="utf-8")
    if check and done.returncode:
        raise SystemExit(f"docker {arguments[0]} failed:\n{(done.stderr or done.stdout)[-3000:]}")
    return done.stdout + done.stderr


def outside() -> int:
    name = f"random-taiwalk-proof-{uuid.uuid4().hex[:8]}"
    image, bot, telegram = "random-taiwalk:proof", f"{name}-bot", f"{name}-telegram"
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
        }
        as_staging = ["--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "-v", f"{name}:/data", "--network", name]
        environment = [part for key, value in settings.items() for part in ("-e", f"{key}={value}")]
        docker("run", "-d", "--name", bot, *as_staging, *environment, image)
        assert inside.stdout is not None
        for line in inside.stdout:
            if line.startswith("RESTART"):
                docker("restart", bot)
            elif line.startswith("DONE"):  # before the stand-in goes, which the bot would log as an error
                health = docker("inspect", "-f", "{{.State.Health.Status}}", bot).strip()
                return look_at_the_log(docker("logs", bot), health)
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


def look_at_the_log(log: str, health: str) -> int:
    named = [int(chat) for chat in re.findall(r"No answer to chat (-?\d+)", log)]
    runs = log.count("Application started")
    fine = {
        "it's healthy": health == "healthy",
        "no token in it": TOKEN not in log,
        "each stranger named once a run": Counter(named) == {STRANGER: 1, STRANGE_GROUP: 1},
        "no errors": "ERROR" not in log and "Traceback" not in log,
        "one restart": runs == 2,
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
        self.answered: set[str] = set()  # taps
        self.commands: dict[str, list[str]] = {}

    def answer(self, method: str, given: dict[str, str]) -> Any:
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
                self.answered.add(given["callback_query_id"])
                return True
            if method in ("sendMessage", "editMessageText"):
                number = int(given["message_id"]) if method == "editMessageText" else len(self.sent) + 1
                self.sent[number] = as_telegram_takes_it(given)
                self.changed.notify_all()
                chat = int(given["chat_id"])
                return {"message_id": number, "date": 1_798_000_000, "chat": chat_of(chat), "text": "x"}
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


def as_telegram_takes_it(given: dict[str, str]) -> dict[str, Any]:
    """A message as people see it, if Telegram would accept it."""
    text = given["text"]
    bare = re.sub(r'</?(?:b|i|a)(?: href="[^"]*")?>', "", text)
    assert given["parse_mode"] == "HTML" and "<" not in bare and ">" not in bare, f"not Telegram's HTML: {text}"
    assert 0 < len(html.unescape(bare)) <= 4096
    rows = json.loads(given["reply_markup"])["inline_keyboard"] if "reply_markup" in given else []
    buttons = {button["text"]: button for row in rows for button in row}
    for button in buttons.values():
        assert ("url" in button) != ("callback_data" in button), button
        assert len(button.get("callback_data", "").encode()) <= 64, button
    return {"chat": int(given["chat_id"]), "html": text, "text": html.unescape(bare), "buttons": buttons}


def chat_of(chat: int) -> dict[str, Any]:
    return {"id": chat, "type": "private" if chat > 0 else "supergroup" if chat < -(10**12) else "group", "title": "x"}


def who(person: int) -> dict[str, Any]:
    language = {"language_code": TELEGRAMS[person]} if TELEGRAMS[person] else {}
    return {"id": person, "is_bot": False, "first_name": "Someone", **language}


def serve(telegram: Telegram) -> None:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
            _, bot, method = self.path.split("/")
            assert bot == f"bot{TOKEN}"
            try:
                status, answer = 200, {"ok": True, "result": telegram.answer(method, dict(parse_qsl(body)))}
            except Exception as wrong:
                status, answer = 400, {"ok": False, "error_code": 400, "description": f"Bad Request: {wrong}"}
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


class Proof:
    def __init__(self, telegram: Telegram) -> None:
        self.telegram = telegram
        data = json.loads(files("random_taiwalk").joinpath("places.json").read_text(encoding="utf-8"))
        self.stations: dict[str, Any] = {station["name"]: station for station in data["stations"]}
        self.places = {place["id"]: place for place in data["places"]}
        self.closed = {name for _, name in data["closed"]}
        self.recent = {chat: deque[str](maxlen=REMEMBERED) for chat in ALLOWED}
        self.last: dict[int, int] = {}  # each chat's last draw
        self.language = {ANNA: "zh", BEN: "en", CARO: "zh"}
        self.seen_stations: Counter[str] = Counter()
        self.seen_places: Counter[str] = Counter()

    def draws(self, times: int) -> None:
        """In every chat by turns: tapped on the chat's last draw, or typed. In a group, by one after the other."""
        for i in range(times // len(ALLOWED)):
            before, asked = len(self.telegram.sent), {}
            for chat in ALLOWED:
                asked[chat] = person = chat if chat > 0 else (ANNA, BEN, CARO)[i % 3]
                if i % 2 == 0 and chat in self.last:
                    self.telegram.tap(chat, person, self.last[chat], "d")
                else:
                    self.telegram.write(chat, person, "/draw@proof_bot" if chat < 0 else "/draw")
            self.telegram.wait("the draws", lambda n=before: len(self.telegram.sent) >= n + len(ALLOWED))  # type: ignore[misc]
            for number in range(before + 1, before + len(ALLOWED) + 1):
                chat = self.telegram.sent[number]["chat"]
                station = self.check(number, self.language[asked[chat]])
                assert station not in self.recent[chat], f"{station} again, within {REMEMBERED} draws, in {chat}"
                self.recent[chat].append(station)
                self.seen_stations[station] += 1
                self.last[chat] = number

    def check(self, number: int, language: str) -> str:
        """That a draw says what it should. Gives the station."""
        message = self.telegram.sent[number]
        lines = message["text"].splitlines()
        again, others, food, unchecked = SAYS[language]
        name: str = lines[0].removeprefix("🚇 ").rsplit(" ", 1)[-1]  # the Chinese name comes last, or alone
        station = self.stations[name]
        assert lines[0] == f"🚇 {name}" if language == "zh" else lines[0] == f"🚇 {station['english']} {name}", lines[0]
        assert all(any(line.endswith(f" {code}") for line in lines[1:4]) for code in station["codes"]), lines
        assert lines[-1].startswith(unchecked), f"it doesn't say that the hours aren't checked: {lines[-1]}"

        walks = {self.places[id]["name"]: (self.places[id], minutes) for id, minutes in station["walks"]}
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
        assert list(buttons) == [again, *([others] if len(walks) > 3 else []), food], list(buttons)
        assert buttons[food]["url"].startswith("https://www.google.com/maps/search/?api=1&query="), buttons[food]
        return name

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

    def a_long_one(self, chat: int) -> int:
        """The chat's newest draw that has more places than fit in one message."""
        numbers = [n for n, message in self.telegram.sent.items() if message["chat"] == chat]
        return next(n for n in reversed(numbers) if len(self.telegram.sent[n]["buttons"]) == 3)

    def ask(self, chat: int, person: int, text: str) -> dict[str, Any]:
        before = len(self.telegram.sent)
        self.telegram.write(chat, person, text)
        self.telegram.wait(f"an answer to {text}", lambda: len(self.telegram.sent) > before)
        return self.telegram.sent[before + 1]

    def strangers(self) -> int:
        """Everything a stranger can do, then a draw in each chat on the list: the bot takes one thing after the other,
        so once the draws are there, it has seen the rest."""
        sent = len(self.telegram.sent)
        writes = [(STRANGER, STRANGER, text) for text in ("/start", "/draw", "/lang", "hello")]
        writes.append((STRANGE_GROUP, ANNA, "/draw"))  # not even a friend, in a group that isn't on the list
        for write in writes:
            self.telegram.write(*write)
        old = self.a_long_one(ANNA)
        buttons = [b["callback_data"] for b in self.telegram.sent[old]["buttons"].values() if "url" not in b]
        taps = {self.telegram.tap(chat, STRANGER, old, data) for chat in (STRANGER, STRANGE_GROUP) for data in buttons}
        self.draws(len(ALLOWED))
        assert len(self.telegram.sent) == sent + len(ALLOWED), "a stranger got a message"
        assert all(message["chat"] in ALLOWED for message in self.telegram.sent.values())
        assert not taps & self.telegram.answered, "a stranger's tap was answered"
        return len(writes) + len(taps)

    def run(self) -> None:
        telegram = self.telegram
        telegram.wait("the bot", lambda: telegram.calls["getUpdates"] > 0, 60)
        assert not telegram.sent, "it wrote first"
        assert telegram.commands == {"": ["draw", "lang", "start"], "zh": ["draw", "lang", "start"]}, telegram.commands

        started = time.monotonic()
        self.draws(DRAWS // 2)
        self.turn(ANNA, self.a_long_one(ANNA))
        self.turn(BEN, self.a_long_one(BEN))
        assert self.ask(BEN, BEN, "/lang")["text"].startswith("好")
        self.language[BEN] = "zh"
        for person, words in ((ANNA, "大台北 155 個"), (CARO, "大台北 155 個")):
            help = self.ask(person, person, "/start")
            assert help["text"].startswith(words) and list(help["buttons"]) == ["🎲 抽一站"], help["text"]
            assert "data.gov.tw/dataset/7777" in help["html"] and "openstreetmap.org/copyright" in help["html"]
        half = time.monotonic() - started

        runs = telegram.calls["getMe"]
        print("RESTART", flush=True)
        telegram.wait("the restart", lambda: telegram.calls["getMe"] > runs, 60)
        polls = telegram.calls["getUpdates"]
        telegram.wait("the bot, after its restart", lambda: telegram.calls["getUpdates"] > polls, 60)
        telegram.old = len(telegram.sent)
        started = time.monotonic()
        self.turn(ANNA, self.a_long_one(ANNA))  # its buttons are from before the restart, and so are the next five
        self.draws(DRAWS // 2 - len(ALLOWED))  # which also checks that Ben's Chinese and the last stations are kept
        others = self.strangers()  # with the last draws

        draws, places = sum(self.seen_stations.values()), len(self.seen_places)
        assert draws == DRAWS and telegram.calls["sendMessage"] == DRAWS + 3, telegram.calls
        report("1,000 draws", f"in {len(ALLOWED)} chats: none repeated one of its chat's last {REMEMBERED} stations")
        report("Stations", f"{len(self.seen_stations)} of the {len(self.stations)} came up")
        report("Places", f"{places} of the {len(self.places)} came up, all within 15 minutes on foot")
        report(
            "Closed",
            f"none of the {len(self.closed)} that the sources mark as closed: {'、'.join(sorted(self.closed))}",
        )
        report("Other places", "each place of a station comes once, in the same message")
        report("Languages", "Chinese or English as each person's Telegram, or as they chose; the Chinese name always")
        report("Strangers", f"{others} messages and taps from two chats that aren't on the list: no answer to any")
        report("A restart", "halfway: it kept the last stations and the languages; buttons on old messages still work")
        report("No data sources", "the bot's network had no way out")
        report("Speed", f"{(half + time.monotonic() - started) / DRAWS * 1000:.0f} ms a draw")


def no_way_out() -> bool:
    for host in ("data.gov.tw", "1.1.1.1"):
        try:
            socket.create_connection((host, 443), 2).close()
            return False
        except OSError:
            pass
    return True


def inside() -> int:
    telegram = Telegram()
    serve(telegram)
    try:
        assert no_way_out(), "the bot's network reaches the internet"
        Proof(telegram).run()
    except AssertionError, KeyError, StopIteration:
        print("WRONG\n" + traceback.format_exc(), flush=True)
        return 1
    print("DONE", flush=True)
    time.sleep(60)  # the script outside looks at the bot's log, and then removes both
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(inside() if sys.argv[1:] == ["inside"] else outside())
