"""Starts the bot: `adventopia`, with its settings in the environment (.env.staging.example says which)."""

import logging
import os
import re
import sys
import tempfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from telegram import Update
from telegram.error import InvalidToken

from adventopia import google, hikes, outside, places
from adventopia.bot import Bot
from adventopia.store import Store
from adventopia.when import TAIPEI

log = logging.getLogger("adventopia")
ALIVE = Path(tempfile.gettempdir()) / "adventopia-alive"  # the Dockerfile's health check reads it
OWNER, BEFORE = "OWNER_TELEGRAM_ID", "TELEGRAM_ALLOWED_CHAT_IDS"  # and what it was called until 28 December 2026


class Discreet(logging.Formatter):
    """Leaves the token out of every line, since it's in the address of each call to Telegram, and Google's key too."""

    def __init__(self, token: str, key: str = "") -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._secrets = {secret: name for secret, name in ((token, "<token>"), (key, "<key>")) if secret}

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        for secret, name in self._secrets.items():
            line = line.replace(secret, name)
        return line


def owner_in(settings: Mapping[str, str]) -> int | None:
    """Whose bot it is. None if nobody has said so yet. The older name still works, if it has one person's id: then a
    new version of the bot starts with an old file, and an old version still starts too."""
    now, before = (settings.get(name, "").strip() for name in (OWNER, BEFORE))
    if now and not re.fullmatch(r"\d+", now):
        sys.exit(f"{OWNER} must be one person's id, which is a number")
    if not now and before and not re.fullmatch(r"\d+", before):
        sys.exit(f"{BEFORE} is now {OWNER}, and takes only your own id. You let in the others with /whitelist")
    return int(now or before) if now or before else None


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN is empty: @BotFather gives one when you send it /newbot")
    owner = owner_in(os.environ)
    api = os.environ.get("TELEGRAM_API_URL") or "https://api.telegram.org"
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()

    handler = logging.StreamHandler()
    handler.setFormatter(Discreet(token, key))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every call

    stations, hills = places.load(), hikes.load()
    weather = os.environ.get("WEATHER_URL") or outside.WEATHER
    notices = os.environ.get("NOTICES_URL") or outside.NOTICES
    park = os.environ.get("PARK_URL") or outside.PARK
    scenic = os.environ.get("SCENIC_URL") or outside.SCENIC
    closures = os.environ.get("CLOSURES_URL") or outside.CLOSURES
    store = Store(Path(os.environ.get("DATA_DIR", "data")) / "adventopia.db")
    log.info(
        "%s of %s stations, and %s hikes; %s; on the whitelist: %s",
        len(stations.worth),
        len(stations.stations),
        len(hills.hikes),
        "Google knows the hours" if key else "no key for Google, so nobody knows the hours",
        len(store.whitelist()),
    )
    if owner is None:
        log.warning("%s is empty, so nobody can use the bot: send it /start, and it says your id", OWNER)
    elif not os.environ.get(OWNER, "").strip():
        log.warning("%s is now %s: please rename it in the env file", BEFORE, OWNER)
    asks = None
    if key:
        asks = google.Google(
            key,
            lambda: store.may_ask(datetime.now(TAIPEI).date(), google.FREE),
            os.environ.get("GOOGLE_URL") or google.API,
        )
    elsewhere = outside.Outside(weather, notices, park, scenic, closures)
    bot = Bot(stations, hills, elsewhere, asks, store, owner)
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
