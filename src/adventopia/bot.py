"""The Telegram bot. It answers only the chats on its list, and never writes first."""

import logging
import random
import time
from datetime import datetime
from itertools import batched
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
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, NetworkError
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    Defaults,
    MessageHandler,
    TypeHandler,
    filters,
)
from telegram.request import HTTPXRequest

from adventopia import draw, texts, trip
from adventopia.google import Google
from adventopia.hikes import Hike, Hikes
from adventopia.metro import Metro
from adventopia.names import Names
from adventopia.outside import News, Outside
from adventopia.places import LINES, Places, Station
from adventopia.store import Store
from adventopia.texts import CHINESE, ENGLISH, SAYS
from adventopia.trip import Trip
from adventopia.when import TAIPEI

log = logging.getLogger(__name__)

COMMANDS = ("draw", "hike", "trip", "mrt", "lang", "start")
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
        self.metro, self.names = Metro(places.stations.values()), Names(places.stations.values())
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
        app.add_handler(CommandHandler("mrt", self._choose))
        app.add_handler(CommandHandler("lang", self._switch))
        app.add_handler(CommandHandler(["start", "help"], self._help))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._typed))
        app.add_handler(CallbackQueryHandler(self._draw, pattern=r"^d$"))
        app.add_handler(CallbackQueryHandler(self._hike, pattern=r"^h$"))
        app.add_handler(CallbackQueryHandler(self._trip, pattern=r"^t$"))
        app.add_handler(CallbackQueryHandler(self._choose, pattern=r"^m$"))
        app.add_handler(CallbackQueryHandler(self._menu, pattern=rf"^l(:({'|'.join(LINES)}))?$"))
        app.add_handler(CallbackQueryHandler(self._page, pattern=r"^o:\w+:\d+:\d+$"))
        app.add_handler(CallbackQueryHandler(self._nearest_hike, pattern=r"^h:\w+:\d+$"))
        app.add_handler(CallbackQueryHandler(self._nearest_trip, pattern=r"^t:\w+:\d+$"))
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
        station = draw.order(self.places.worth, self.store.recent(chat))[0]
        text, buttons = self._card(station, _seed(), 0, language)
        await message.reply_text(text, reply_markup=buttons)
        self.store.drew(chat, station.key)

    async def _choose(self, update: Update, context: Context) -> None:
        """The lines of the metro, to choose a station from; or the station that somebody named after the command."""
        if context.args:
            await self._named(update, " ".join(context.args))
            return
        message, language = await self._asked(update)
        text, buttons = _lines(language)
        await message.reply_text(text, reply_markup=buttons)

    async def _typed(self, update: Update, context: Context) -> None:
        """The name of a station. In a group, people also talk with each other: there it must be a reply to the bot, and
        nothing but the name, unless the bot had asked for one."""
        message = update.effective_message
        assert message is not None and message.text is not None  # its handler's filter
        if message.chat.type != ChatType.PRIVATE:
            before = message.reply_to_message
            if before is None or before.from_user is None or before.from_user.id != context.bot.id:
                return
            asked = before.text in [says["lines"] for says in SAYS.values()]
            if not asked and self.names.exact(message.text) is None:
                return
        await self._named(update, message.text)

    async def _named(self, update: Update, name: str) -> None:
        """The station of that name, or those that it may be."""
        message, language = await self._asked(update)
        found, fits = self.names.find(name)
        if fits and len(found) == 1:
            text, buttons = self._card(found[0], _seed(), 0, language)
        else:
            says = SAYS[language]
            text = says["which_station" if fits else "similar_station" if found else "no_station"]
            buttons = self._to_choose(found, _button(says["choose"], "m"), language)
        await message.reply_text(text, reply_markup=buttons)

    async def _menu(self, update: Update, context: Context) -> None:
        """The stations of a line, or the lines again, in the same message."""
        message, language = await self._asked(update)
        line = "".join(_tapped(update))
        await _edit(message, *(self._stations(line, language) if line else _lines(language)))

    async def _page(self, update: Update, context: Context) -> None:
        """The station that somebody chose, or its next places, in the same message."""
        message, language = await self._asked(update)
        key, seed, number = _tapped(update)
        if (station := self.places.stations.get(key)) is not None:  # or else it's gone since that message
            await _edit(message, *self._card(station, int(seed), int(number), language))

    async def _no_longer(self, update: Update, context: Context) -> None:
        """A button that only old messages have: 🚫 不適合我們, and those that came after it."""
        _, language = self._heard(update)
        assert update.callback_query is not None
        await update.callback_query.answer(SAYS[language]["no_longer"])

    async def _hike(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        recent, news = self.store.recent_hikes(message.chat.id), await self.outside.news()
        if (outing := draw.hike(self.hikes.hikes.values(), recent, datetime.now(TAIPEI), news)) is None:
            await self._no_hike(message, news, language, "h")
            return
        again = _button(SAYS[language]["again_hike"], "h")
        await self._send_hike(message, outing.hike, texts.hike(outing, language), language, again)

    async def _nearest_hike(self, update: Update, context: Context) -> None:
        """The nearest hike to the station that somebody chose, or the next nearest from a number on. After the farthest
        it begins again."""
        message, language = await self._asked(update)
        key, number = _tapped(update)
        if (station := self.places.stations.get(key)) is None:
            return
        news, now = await self.outside.news(), datetime.now(TAIPEI)
        near = _from(int(number), self.metro.nearest_hikes(station, self.hikes.hikes.values()))
        if (outing := draw.first_hike([hike for hike, _ in near], now, news)) is None:
            await self._no_hike(message, news, language, f"h:{key}:{number}")
            return
        found = [hike for hike, _ in near].index(outing.hike)
        first, way = near[0][0], near[found][1]
        text = texts.hike(outing, language, way, (first, draw.why_not(first, now, news)) if found else None)
        further = _button(SAYS[language]["further_hike"], f"h:{key}:{(int(number) + found + 1) % len(near)}")
        await self._send_hike(message, outing.hike, text, language, further)

    async def _no_hike(self, message: Message, news: News, language: str, retry: str) -> None:
        says, unknown = SAYS[language], news.forecast is None or news.alerts is None
        instead = [[_button(says["retry"], retry), _button(says["first"], "d")]]
        await message.reply_text(
            says["no_forecast" if unknown else "no_hike"], reply_markup=InlineKeyboardMarkup(instead)
        )

    async def _send_hike(
        self, message: Message, hike: Hike, text: str, language: str, again: InlineKeyboardButton
    ) -> None:
        """The hike under its map, or after it if the text is too long for that. If the map doesn't get through, such as
        in a group that forbids pictures, the text comes alone."""
        buttons = _hike_buttons(hike, language, again)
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
        stations = draw.order(self.places.worth, self.store.recent(message.chat.id))
        if (found := await trip.trip(stations, datetime.now(TAIPEI), self.google)) is None:
            await _no_trip(message, language, "t")
            return
        again = _button(SAYS[language]["again_trip"], "t")
        await self._send_trip(message, found, texts.trip(found, language), language, again)

    async def _nearest_trip(self, update: Update, context: Context) -> None:
        """Half a day at the station that somebody chose or at the nearest that has one, or from a number on at the next
        nearest. After the farthest it begins again."""
        message, language = await self._asked(update)
        key, number = _tapped(update)
        if (station := self.places.stations.get(key)) is None:
            return
        near = _from(int(number), self.metro.nearest(station, filter(trip.has_one, self.places.stations.values())))
        found = await trip.trip([one for one, _ in near], datetime.now(TAIPEI), self.google)
        if found is None:
            await _no_trip(message, language, f"t:{key}:{(int(number) + 1) % len(near)}")
            return
        place = [one for one, _ in near].index(found.station)
        text = texts.trip(found, language, near[place][1], near[0][0] if place else None)
        further = _button(SAYS[language]["further_trip"], f"t:{key}:{(int(number) + place + 1) % len(near)}")
        await self._send_trip(message, found, text, language, further)

    async def _send_trip(
        self, message: Message, found: Trip, text: str, language: str, again: InlineKeyboardButton
    ) -> None:
        eat = InlineKeyboardButton(SAYS[language]["food"], url=texts.food(found.station, language))
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup([[again, eat]]))
        self.store.drew(message.chat.id, found.station.key)

    async def _climb(self, message: Message, language: str) -> bool:
        """A half day with a hike, if one will do. Gives whether it did."""
        news, recent = await self.outside.news(), self.store.recent_hikes(message.chat.id)
        found = await trip.climb(self.hikes.hikes.values(), recent, datetime.now(TAIPEI), news, self.google)
        if found is not None:
            again = _button(SAYS[language]["again_trip"], "t")
            await self._send_hike(message, found.outing.hike, texts.climb(found, language), language, again)
        return found is not None

    async def _switch(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        other = ENGLISH if language == CHINESE else CHINESE
        self.store.speaks(_person(update).id, other)
        await message.reply_text(SAYS[other]["language"])

    async def _help(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        says = SAYS[language]
        first = [
            [_button(says["first"], "d"), _button(says["first_hike"], "h")],
            [_button(says["first_trip"], "t"), _button(says["choose"], "m")],
        ]
        text = texts.about(self.places, self.hikes, language)
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(first))

    def _card(self, station: Station, seed: int, number: int, language: str) -> tuple[str, InlineKeyboardMarkup]:
        """A page of the station's places, and its buttons, which hold all that the next tap needs."""
        says, key, pages = SAYS[language], station.key, draw.pages(station)
        plan = [
            _button(says["trip_here" if trip.has_one(station) else "nearest_trip"], f"t:{key}:0"),
            _button(says["hike_here" if key in self.hikes.stations else "nearest_hike"], f"h:{key}:0"),
        ]
        see = [InlineKeyboardButton(says["food"], url=texts.food(station, language))]
        if pages > 1:
            see.insert(0, _button(says["others"], f"o:{key}:{seed}:{(number + 1) % pages}"))
        another = [_button(says["again"], "d"), _button(says["choose"], "m")]
        text = texts.station(station, draw.page(station, seed, number), language)
        return text, InlineKeyboardMarkup([plan, see, another])

    def _stations(self, line: str, language: str) -> tuple[str, InlineKeyboardMarkup]:
        """Those of a line, in their order."""
        back = _button(SAYS[language]["other_lines"], "l")
        return texts.stations(line, language), self._to_choose(self.metro.lines[line], back, language)

    def _to_choose(self, stations: list[Station], other: InlineKeyboardButton, language: str) -> InlineKeyboardMarkup:
        """A button for each, which also says whether there is a hike, and another one below."""
        seed, hikes = _seed(), self.hikes.stations
        buttons = [
            _button(texts.on_a_button(one, one.key in hikes, language), f"o:{one.key}:{seed}:0") for one in stations
        ]
        return InlineKeyboardMarkup([*_rows(buttons, 3 if language == CHINESE else 2), [other]])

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


def _rows(buttons: list[InlineKeyboardButton], wide: int) -> list[tuple[InlineKeyboardButton, ...]]:
    return list(batched(buttons, wide, strict=False))


def _tapped(update: Update) -> list[str]:
    """What the button carries after its first letter."""
    assert update.callback_query is not None and update.callback_query.data is not None  # its handler's pattern
    return update.callback_query.data.split(":")[1:]


def _seed() -> int:
    """For the order of a station's places."""
    return random.randrange(10**6)


def _from[T](number: int, near: list[T]) -> list[T]:
    """The same, beginning at that number."""
    number %= len(near)
    return near[number:] + near[:number]


async def _edit(message: Message, text: str, buttons: InlineKeyboardMarkup) -> None:
    try:
        await message.edit_text(text, reply_markup=buttons)
    except BadRequest as error:
        if "not modified" not in str(error):  # it was tapped twice
            raise


async def _no_trip(message: Message, language: str, retry: str) -> None:
    says = SAYS[language]
    instead = [[_button(says["retry_trip"], retry), _button(says["first_hike"], "h")]]
    await message.reply_text(says["no_trip"], reply_markup=InlineKeyboardMarkup(instead))


def _lines(language: str) -> tuple[str, InlineKeyboardMarkup]:
    """The lines of the metro."""
    buttons = [_button(texts.sign(line, language), f"l:{line}") for line in LINES]
    return SAYS[language]["lines"], InlineKeyboardMarkup(_rows(buttons, 2))


def _hike_buttons(hike: Hike, language: str, again: InlineKeyboardButton) -> InlineKeyboardMarkup:
    says = SAYS[language]
    route = InlineKeyboardButton(says["route"], url=texts.route(hike))
    there = InlineKeyboardButton(says["there"], url=texts.way_there(hike))
    return InlineKeyboardMarkup([[again, route], [there]])


def _person(update: Update) -> User:
    assert update.effective_user is not None  # as in _asked
    return update.effective_user


async def _name_the_commands(app: Application[Any, Any, Any, Any, Any, Any]) -> None:
    """What Telegram lists when someone types a slash."""
    for language, code in ((ENGLISH, None), (CHINESE, "zh")):
        commands = [BotCommand(name, SAYS[language][name]) for name in COMMANDS]
        await app.bot.set_my_commands(commands, language_code=code)


async def _log(update: object, context: Context) -> None:
    log.error("An update failed", exc_info=context.error)
