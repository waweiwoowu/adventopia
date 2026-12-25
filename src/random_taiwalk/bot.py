"""The Telegram bot. It answers only the chats on its list, and never writes first."""

import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, Message, Update, User
from telegram.constants import ParseMode
from telegram.error import BadRequest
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

from random_taiwalk import draw, texts
from random_taiwalk.hikes import Hikes
from random_taiwalk.outside import Outside
from random_taiwalk.places import Places, Station
from random_taiwalk.store import Store
from random_taiwalk.texts import CHINESE, ENGLISH, SAYS
from random_taiwalk.when import TAIPEI

log = logging.getLogger(__name__)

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
    def __init__(self, places: Places, hikes: Hikes, outside: Outside, store: Store, allowed: frozenset[int]) -> None:
        self.places, self.hikes, self.outside, self.store, self.allowed = places, hikes, outside, store, allowed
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
        app.add_handler(CommandHandler("lang", self._switch))
        app.add_handler(CommandHandler(["start", "help"], self._help))
        app.add_handler(CallbackQueryHandler(self._draw, pattern=r"^d$"))
        app.add_handler(CallbackQueryHandler(self._hike, pattern=r"^h$"))
        app.add_handler(CallbackQueryHandler(self._others, pattern=r"^o:\w+:\d+:\d+$"))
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
        station = draw.station(self.places.stations.values(), self.store.recent(message.chat.id))
        text, buttons = self._shows(station, random.randrange(10**6), 0, language)
        await message.reply_text(text, reply_markup=buttons)
        self.store.drew(message.chat.id, station.key)

    async def _others(self, update: Update, context: Context) -> None:
        """The station's next places, in the same message."""
        message, language = await self._asked(update)
        assert update.callback_query is not None and update.callback_query.data is not None  # its handler's pattern
        _, key, seed, number = update.callback_query.data.split(":")
        if (station := self.places.stations.get(key)) is None:
            return  # an old message, and the station is no longer worth a trip
        text, buttons = self._shows(station, int(seed), int(number), language)
        try:
            await message.edit_text(text, reply_markup=buttons)
        except BadRequest as error:
            if "not modified" not in str(error):  # it was tapped twice
                raise

    async def _hike(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        says, chat, news = SAYS[language], message.chat.id, await self.outside.news()
        hikes, recent = self.hikes.hikes.values(), self.store.recent_hikes(chat)
        if (outing := draw.hike(hikes, recent, datetime.now(TAIPEI), news)) is None:
            unknown = news.forecast is None or news.alerts is None
            buttons = [[_button(says["retry"], "h"), _button(says["first"], "d")]]
            text = says["no_forecast" if unknown else "no_hike"]
            await message.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons))
            return
        route = InlineKeyboardButton(says["route"], url=texts.route(outing.hike))
        there = InlineKeyboardButton(says["there"], url=texts.way_there(outing.hike))
        buttons = [[_button(says["again_hike"], "h"), route], [there]]
        await message.reply_text(texts.hike(outing, language), reply_markup=InlineKeyboardMarkup(buttons))
        self.store.drew_hike(chat, outing.hike.id)

    async def _switch(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        other = ENGLISH if language == CHINESE else CHINESE
        self.store.speaks(_person(update).id, other)
        await message.reply_text(SAYS[other]["language"])

    async def _help(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        first = [_button(SAYS[language]["first"], "d"), _button(SAYS[language]["first_hike"], "h")]
        text = texts.about(self.places, self.hikes, language)
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup([first]))

    async def _asked(self, update: Update) -> tuple[Message, str]:
        """The message to answer, and the language of whoever wrote or tapped."""
        if update.callback_query is not None:
            await update.callback_query.answer()
        message, person = update.effective_message, _person(update)
        assert message is not None  # only commands and the bot's own buttons come here
        return message, self.store.language(person.id) or texts.language(person.language_code)

    def _shows(self, station: Station, seed: int, number: int, language: str) -> tuple[str, InlineKeyboardMarkup]:
        """A page of the station's places, and its buttons, which hold all that the next tap needs."""
        says = SAYS[language]
        row = [_button(says["again"], "d")]
        if (pages := draw.pages(station)) > 1:
            row.append(_button(says["others"], f"o:{station.key}:{seed}:{(number + 1) % pages}"))
        eat = InlineKeyboardButton(says["food"], url=texts.food(station, language))
        text = texts.station(station, draw.page(station, seed, number), language)
        return text, InlineKeyboardMarkup([row, [eat]])

    async def _close(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        await self.outside.close()


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _person(update: Update) -> User:
    assert update.effective_user is not None  # as in _asked
    return update.effective_user


async def _name_the_commands(app: Application[Any, Any, Any, Any, Any, Any]) -> None:
    """What Telegram lists when someone types a slash."""
    for language, code in ((ENGLISH, None), (CHINESE, "zh")):
        commands = [BotCommand(name, SAYS[language][name]) for name in ("draw", "hike", "lang", "start")]
        await app.bot.set_my_commands(commands, language_code=code)


async def _log(update: object, context: Context) -> None:
    log.error("An update failed", exc_info=context.error)
