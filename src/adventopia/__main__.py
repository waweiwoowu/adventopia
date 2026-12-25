"""Starts the bot: `adventopia`, with its settings in the environment (.env.staging.example says which)."""

import logging
import os
import re
import sys
import tempfile
from pathlib import Path

from telegram import Update
from telegram.error import InvalidToken

from adventopia import hikes, outside, places
from adventopia.bot import Bot
from adventopia.store import Store

log = logging.getLogger("adventopia")
ALIVE = Path(tempfile.gettempdir()) / "adventopia-alive"  # the Dockerfile's health check reads it


class Discreet(logging.Formatter):
    """Leaves the token out of every line, since it's in the address of each call to Telegram."""

    def __init__(self, token: str) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._token = token

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self._token, "<token>")


def allowed_chats(setting: str) -> frozenset[int]:
    ids = re.split(r"[\s,]+", setting.strip()) if setting.strip() else []
    if wrong := [id for id in ids if not re.fullmatch(r"-?\d+", id)]:
        sys.exit(f"TELEGRAM_ALLOWED_CHAT_IDS: {', '.join(wrong)} is not a chat's id, which is a number")
    return frozenset(int(id) for id in ids)


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN is empty: @BotFather gives one when you send it /newbot")
    allowed = allowed_chats(os.environ.get("TELEGRAM_ALLOWED_CHAT_IDS", ""))
    api = os.environ.get("TELEGRAM_API_URL") or "https://api.telegram.org"

    handler = logging.StreamHandler()
    handler.setFormatter(Discreet(token))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every call

    stations, hills = places.load(), hikes.load()
    weather = os.environ.get("WEATHER_URL") or outside.WEATHER
    notices = os.environ.get("NOTICES_URL") or outside.NOTICES
    park = os.environ.get("PARK_URL") or outside.PARK
    store = Store(Path(os.environ.get("DATA_DIR", "data")) / "adventopia.db")
    log.info(
        "%s of %s stations, and %s hikes; chats on the list: %s",
        len(stations.stations),
        stations.of,
        len(hills.hikes),
        len(allowed),
    )
    bot = Bot(stations, hills, outside.Outside(weather, notices, park), store, allowed)
    try:
        bot.application(token, api, ALIVE).run_polling(
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY],
            drop_pending_updates=True,  # nobody waits for an answer to what they asked hours ago
            bootstrap_retries=-1,  # without Telegram at the start, it waits
        )
    except InvalidToken:  # whose own text has the token in it
        sys.exit("Telegram doesn't know this TELEGRAM_BOT_TOKEN")
    finally:
        store.close()


if __name__ == "__main__":
    main()
