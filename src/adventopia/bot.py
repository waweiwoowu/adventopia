"""The Telegram bot. It answers only the chats on its list, and never writes first."""

import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
    Update,
    User,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    Defaults,
    TypeHandler,
)
from telegram.request import HTTPXRequest

from adventopia import draw, texts, trip
from adventopia.google import Google
from adventopia.hikes import Hike, Hikes
from adventopia.outside import Outside
from adventopia.places import Places, Station
from adventopia.store import Store
from adventopia.texts import CHINESE, ENGLISH, SAYS
from adventopia.when import TAIPEI

log = logging.getLogger(__name__)

PATIENCE = 30  # seconds for Telegram to answer after it got a picture: it can take more than the library's 5

type Context = ContextTypes.DEFAULT_TYPE


class Polling(HTTPXRequest):
    """Asks Telegram what's new, and notes the time of each answer in a file, which the container's health check reads:
    a bot that can't reach Telegram isn't healthy, though it runs."""

    def __init__(self, alive: Path, **settings: Any) -> None:
        super().__init__(**settings)
        self._alive = alive

    async def do_request(self, *args: Any, **kwargs: Any) -> tuple[int, bytes]:
        status, body = await super().do_request(*args, **kwargs)
        if status == 200:
            self._alive.write_text(str(time.time()))
        return status, body


class Bot:
    def __init__(
        self,
        places: Places,
        hikes: Hikes,
        outside: Outside,
        google: Google | None,
        store: Store,
        allowed: frozenset[int],
    ) -> None:
        self.places, self.hikes, self.outside, self.google = places, hikes, outside, google
        self.store, self.allowed = store, allowed
        self._strangers: set[int] = set()

    def application(self, token: str, api: str, alive: Path) -> Application[Any, Any, Any, Any, Any, Any]:
        app = (
            Application.builder()
            .token(token)
            .base_url(f"{api}/bot")
            .base_file_url(f"{api}/file/bot")
            .get_updates_request(Polling(alive, connection_pool_size=1))
            .defaults(
                Defaults(
                    parse_mode=ParseMode.HTML,
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                    do_quote=False,
                )
            )
            .post_init(_name_the_commands)
            .post_shutdown(self._close)
            .build()
        )
        app.add_handler(TypeHandler(Update, self._only_the_allowed), group=-1)
        app.add_handler(CommandHandler("draw", self._draw))
        app.add_handler(CommandHandler("hike", self._hike))
        app.add_handler(CommandHandler("trip", self._trip))
        app.add_handler(CommandHandler("lang", self._switch))
        app.add_handler(CommandHandler(["start", "help"], self._help))
        app.add_handler(CallbackQueryHandler(self._draw, pattern=r"^d$"))
        app.add_handler(CallbackQueryHandler(self._hike, pattern=r"^h$"))
        app.add_handler(CallbackQueryHandler(self._others, pattern=r"^o:\w+:\d+:\d+$"))
        app.add_handler(CallbackQueryHandler(self._trip, pattern=r"^t$"))
        app.add_handler(CallbackQueryHandler(self._no_longer))  # any other
        app.add_error_handler(_log)
        return app

    async def _only_the_allowed(self, update: Update, context: Context) -> None:
        """Lets nothing through from another chat: no answer, not even to a tap."""
        chat = update.effective_chat
        if chat is not None and chat.id in self.allowed:
            return
        if chat is not None and chat.id not in self._strangers and len(self._strangers) < 1000:
            self._strangers.add(chat.id)
            log.warning("No answer to chat %s (%s): it isn't in TELEGRAM_ALLOWED_CHAT_IDS", chat.id, chat.type)
        raise ApplicationHandlerStop

    async def _draw(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        chat = message.chat.id
        station = draw.station(self.places.stations.values(), self.store.recent(chat))
        assert station is not None  # there are always some, recent or not
        text, buttons = _shows(station, random.randrange(10**6), 0, language)
        await message.reply_text(text, reply_markup=buttons)
        self.store.drew(chat, station.key)

    async def _others(self, update: Update, context: Context) -> None:
        """The station's next places, in the same message."""
        message, language = await self._asked(update)
        assert update.callback_query is not None and update.callback_query.data is not None  # its handler's pattern
        _, key, seed, number = update.callback_query.data.split(":")
        if (station := self.places.stations.get(key)) is None:
            return  # an old message, and the station is no longer worth a trip
        text, buttons = _shows(station, int(seed), int(number), language)
        try:
            await message.edit_text(text, reply_markup=buttons)
        except BadRequest as error:
            if "not modified" not in str(error):  # it was tapped twice
                raise

    async def _no_longer(self, update: Update, context: Context) -> None:
        """A button that only old messages have: 🚫 不適合我們, and those that came after it."""
        _, language = self._heard(update)
        assert update.callback_query is not None
        await update.callback_query.answer(SAYS[language]["no_longer"])

    async def _hike(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        says, chat, news = SAYS[language], message.chat.id, await self.outside.news()
        recent, now = self.store.recent_hikes(chat), datetime.now(TAIPEI)
        if (outing := draw.hike(self.hikes.hikes.values(), recent, now, news)) is None:
            why = "no_forecast" if news.forecast is None or news.alerts is None else "no_hike"
            instead = [[_button(says["retry"], "h"), _button(says["first"], "d")]]
            await message.reply_text(says[why], reply_markup=InlineKeyboardMarkup(instead))
            return
        await self._send_hike(message, outing.hike, texts.hike(outing, language), language)

    async def _send_hike(self, message: Message, hike: Hike, text: str, language: str, half_day: bool = False) -> None:
        """The hike under its map, or after it if the text is too long for that. If the map doesn't get through, such as
        in a group that forbids pictures, the text comes alone."""
        buttons = _hike_buttons(hike, language, half_day)
        self.store.drew_hike(message.chat.id, hike.id)  # first, since it can arrive without an answer from Telegram
        under = texts.fits_under_a_picture(text)
        try:
            await self._send_map(message, hike.picture, text if under else None, buttons if under else None)
        except NetworkError as error:  # what Telegram refuses is one too
            log.warning("No map in chat %s: %r", message.chat.id, error)
            under = False
        if not under:
            await message.reply_text(text, reply_markup=buttons)

    async def _send_map(
        self, message: Message, picture: bytes, text: str | None, buttons: InlineKeyboardMarkup | None
    ) -> None:
        """Telegram keeps what it gets, so each map goes there only once, and after that only its name."""

        async def send(photo: bytes | str) -> Message:
            return await message.reply_photo(photo, caption=text, reply_markup=buttons, read_timeout=PATIENCE)

        if (file := self.store.file(picture)) is not None:
            try:
                await send(file)
                return
            except BadRequest as error:
                if "file" not in str(error):  # it doesn't know the name any more, or the bot is another one now
                    raise
        sent = await send(picture)
        self.store.sent(picture, sent.photo[-1].file_id)

    async def _trip(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        if random.random() < trip.CLIMBS and await self._climb(message, language):
            return
        says, chat, now = SAYS[language], message.chat.id, datetime.now(TAIPEI)
        found = await trip.trip(self.places.stations.values(), self.store.recent(chat), now, self.google)
        if found is None:
            instead = [[_button(says["retry_trip"], "t"), _button(says["first_hike"], "h")]]
            await message.reply_text(says["no_trip"], reply_markup=InlineKeyboardMarkup(instead))
            return
        eat = InlineKeyboardButton(says["food"], url=texts.food(found.station, language))
        buttons = InlineKeyboardMarkup([[_button(says["again_trip"], "t"), eat]])
        await message.reply_text(texts.trip(found, language), reply_markup=buttons)
        self.store.drew(chat, found.station.key)

    async def _climb(self, message: Message, language: str) -> bool:
        """A half day with a hike, if one will do. Gives whether it did."""
        news, recent = await self.outside.news(), self.store.recent_hikes(message.chat.id)
        found = await trip.climb(self.hikes.hikes.values(), recent, datetime.now(TAIPEI), news, self.google)
        if found is not None:
            await self._send_hike(message, found.outing.hike, texts.climb(found, language), language, half_day=True)
        return found is not None

    async def _switch(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        other = ENGLISH if language == CHINESE else CHINESE
        self.store.speaks(_person(update).id, other)
        await message.reply_text(SAYS[other]["language"])

    async def _help(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        says = SAYS[language]
        first = [[_button(says["first"], "d"), _button(says["first_hike"], "h")], [_button(says["first_trip"], "t")]]
        text = texts.about(self.places, self.hikes, language)
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(first))

    async def _asked(self, update: Update) -> tuple[Message, str]:
        """The message to answer, and the language of whoever wrote or tapped. A tap needs an answer of its own, or the
        button keeps waiting."""
        if update.callback_query is not None:
            await update.callback_query.answer()
        return self._heard(update)

    def _heard(self, update: Update) -> tuple[Message, str]:
        message, person = update.effective_message, _person(update)
        assert message is not None  # only commands and the bot's own buttons come here
        return message, self.store.language(person.id) or texts.language(person.language_code)

    async def _close(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        await self.outside.close()
        if self.google is not None:
            await self.google.close()


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _shows(station: Station, seed: int, number: int, language: str) -> tuple[str, InlineKeyboardMarkup]:
    """A page of the station's places, and its buttons, which hold all that the next tap needs."""
    says, row = SAYS[language], [_button(SAYS[language]["again"], "d")]
    if (pages := draw.pages(station)) > 1:
        row.append(_button(says["others"], f"o:{station.key}:{seed}:{(number + 1) % pages}"))
    eat = InlineKeyboardButton(says["food"], url=texts.food(station, language))
    return texts.station(station, draw.page(station, seed, number), language), InlineKeyboardMarkup([row, [eat]])


def _hike_buttons(hike: Hike, language: str, half_day: bool) -> InlineKeyboardMarkup:
    """Those of a hike, or of a half day with one."""
    says = SAYS[language]
    again = _button(says["again_trip"], "t") if half_day else _button(says["again_hike"], "h")
    route = InlineKeyboardButton(says["route"], url=texts.route(hike))
    there = InlineKeyboardButton(says["there"], url=texts.way_there(hike))
    return InlineKeyboardMarkup([[again, route], [there]])


def _person(update: Update) -> User:
    assert update.effective_user is not None  # as in _asked
    return update.effective_user


async def _name_the_commands(app: Application[Any, Any, Any, Any, Any, Any]) -> None:
    """What Telegram lists when someone types a slash."""
    for language, code in ((ENGLISH, None), (CHINESE, "zh")):
        commands = [BotCommand(name, SAYS[language][name]) for name in ("draw", "hike", "trip", "lang", "start")]
        await app.bot.set_my_commands(commands, language_code=code)


async def _log(update: object, context: Context) -> None:
    log.error("An update failed", exc_info=context.error)
