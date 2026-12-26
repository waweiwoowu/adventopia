"""The Telegram bot. It answers only the chats on its list, and never writes first."""

import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from telegram import (
    BotCommand,
    CallbackQuery,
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
from adventopia.places import Place, Places, Station
from adventopia.store import HIKE, PLACE, STATION, Store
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
        app.add_handler(CallbackQueryHandler(self._which, pattern=r"^n:\w+:\d+:\d+$"))
        app.add_handler(CallbackQueryHandler(self._not_here, pattern=r"^[xu]:(s:\w+:\d+:\d+|p:\w+:\d+:\d+:\w+)$"))
        app.add_handler(CallbackQueryHandler(self._not_that_hike, pattern=r"^[xu]:h:\w+(:t)?$"))
        app.add_handler(CallbackQueryHandler(self._trip, pattern=r"^t$"))
        app.add_handler(CallbackQueryHandler(self._not_that_trip, pattern=r"^t[nbxu]:\w+:\w+(\+\w+)?(:\w+)?$"))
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
        never, without = self.store.excluded(chat, STATION), self.store.excluded(chat, PLACE)
        station = draw.station(self.places.stations.values(), self.store.recent(chat), never, without)
        if station is None:
            first = [[_button(SAYS[language]["first_hike"], "h")]]
            await message.reply_text(SAYS[language]["only_excluded"], reply_markup=InlineKeyboardMarkup(first))
            return
        text, buttons = self._shows(chat, station, random.randrange(10**6), 0, language)
        await message.reply_text(text, reply_markup=buttons)
        self.store.drew(chat, station.key)

    async def _others(self, update: Update, context: Context) -> None:
        """The station's next places, in the same message."""
        message, language = await self._asked(update)
        _, key, seed, number = _tapped(update)[1]
        if (station := self.places.stations.get(key)) is None:
            return  # an old message, and the station is no longer worth a trip
        await _edit(message, *self._shows(message.chat.id, station, int(seed), int(number), language))

    async def _which(self, update: Update, context: Context) -> None:
        """What isn't for them: the station, or one of the places in the message? It also lists what they excluded here
        before, to take it back."""
        message, language = await self._asked(update)
        _, key, seed, number = _tapped(update)[1]
        if (station := self.places.stations.get(key)) is None:
            return
        says, chat, here = SAYS[language], message.chat.id, f"{key}:{seed}:{number}"
        without = self.store.excluded(chat, PLACE)
        shown = [place for place, _ in draw.page(station, int(seed), int(number), without)]
        gone = [place for place, _ in station.walks if place.id in without]
        if key in self.store.excluded(chat, STATION):  # on another message
            rows = [_button(says["include"].format(texts.name(station, language)), f"u:{STATION}:{here}")]
        else:
            rows = [_button(says["exclude_station"].format(texts.name(station, language)), f"x:{STATION}:{here}")]
        rows += [_button(says["exclude"].format(texts.name(p, language)), f"x:{PLACE}:{here}:{p.id}") for p in shown]
        rows += [_button(says["include"].format(texts.name(p, language)), f"u:{PLACE}:{here}:{p.id}") for p in gone]
        rows.append(_button(says["return"], f"o:{here}"))
        text, _ = self._shows(chat, station, int(seed), int(number), language)
        await _edit(message, text, InlineKeyboardMarkup([[button] for button in rows]))

    async def _not_here(self, update: Update, context: Context) -> None:
        """The chat excludes a station or a place, or takes that back. The message then shows what is left."""
        message, language = self._heard(update)
        query, (sign, kind, key, seed, number, *rest) = _tapped(update)
        station = self.places.stations.get(key)
        place = next((p for p, _ in station.walks if [p.id] == rest), None) if station is not None else None
        if station is None or (kind == PLACE and place is None):
            await query.answer()  # an old message, and it's no longer among the places
            return
        chat = message.chat.id
        before = draw.worth_a_trip(station, self.store.excluded(chat, PLACE))
        said = self._decides(chat, sign, kind, place or station, language)
        if before and not draw.worth_a_trip(station, self.store.excluded(chat, PLACE)):
            said += SAYS[language]["excluded_too"]
        await query.answer(said)
        gone = place if sign == "x" else None
        await _edit(message, *self._shows(chat, station, int(seed), int(number), language, gone))

    async def _not_that_hike(self, update: Update, context: Context) -> None:
        """The same for a hike. Only the buttons change: the rest of the message was true when it was drawn."""
        message, language = self._heard(update)
        query, (sign, _, id, *half_day) = _tapped(update)
        if (hike := self.hikes.hikes.get(id)) is None:
            await query.answer()
            return
        await query.answer(self._decides(message.chat.id, sign, HIKE, hike, language))
        await _edit(message, None, self._hike_buttons(message.chat.id, hike, language, bool(half_day)))

    def _decides(self, chat: int, sign: str, kind: str, idea: Station | Place | Hike, language: str) -> str:
        """Remembers it, and gives the words that whoever tapped sees for a moment."""
        (self.store.exclude if sign == "x" else self.store.include)(
            chat, kind, idea.key if isinstance(idea, Station) else idea.id
        )
        return SAYS[language]["excluded" if sign == "x" else "included"].format(texts.name(idea, language))

    async def _hike(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        says, chat, news = SAYS[language], message.chat.id, await self.outside.news()
        never, recent, now = self.store.excluded(chat, HIKE), self.store.recent_hikes(chat), datetime.now(TAIPEI)
        hikes = [hike for hike in self.hikes.hikes.values() if hike.id not in never]
        if (outing := draw.hike(hikes, recent, now, news)) is None:
            if news.forecast is None or news.alerts is None:
                why = "no_forecast"
            else:  # is it the weather, or what they excluded?
                why = "no_hike" if draw.hike(self.hikes.hikes.values(), (), now, news) is None else "only_excluded"
            instead = [[_button(says["retry"], "h"), _button(says["first"], "d")]]
            await message.reply_text(says[why], reply_markup=InlineKeyboardMarkup(instead))
            return
        await self._send_hike(message, outing.hike, texts.hike(outing, language), language)

    async def _send_hike(self, message: Message, hike: Hike, text: str, language: str, half_day: bool = False) -> None:
        """The hike under its map, or after it if the text is too long for that. If the map doesn't get through, such as
        in a group that forbids pictures, the text comes alone."""
        buttons = self._hike_buttons(message.chat.id, hike, language, half_day)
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

    def _hike_buttons(self, chat: int, hike: Hike, language: str, half_day: bool = False) -> InlineKeyboardMarkup:
        """Those of a hike, or of a half day with one, whose taps then come back as such."""
        says = SAYS[language]
        route = InlineKeyboardButton(says["route"], url=texts.route(hike))
        there = InlineKeyboardButton(says["there"], url=texts.way_there(hike))
        never = hike.id in self.store.excluded(chat, HIKE)
        data = f"{'u' if never else 'x'}:{HIKE}:{hike.id}{':t' if half_day else ''}"
        not_us = _button(says["undo" if never else "not_us"], data)
        again = _button(says["again_trip"], "t") if half_day else _button(says["again_hike"], "h")
        return InlineKeyboardMarkup([[again, route], [there, not_us]])

    async def _trip(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        if random.random() < trip.CLIMBS and await self._climb(message, language):
            return
        says, chat, now = SAYS[language], message.chat.id, datetime.now(TAIPEI)
        never, without = self.store.excluded(chat, STATION), self.store.excluded(chat, PLACE)
        stations = self.places.stations.values()
        found = await trip.trip(stations, self.store.recent(chat), now, self.google, never, without)
        if found is None:
            some = draw.station(stations, (), never, without)
            instead = [[_button(says["retry_trip"], "t"), _button(says["first_hike"], "h")]]
            why = says["no_trip" if some is not None else "only_excluded"]
            await message.reply_text(why, reply_markup=InlineKeyboardMarkup(instead))
            return
        buttons = self._trip_buttons(chat, found.station, [place for place, _, _ in found.sights], language)
        await message.reply_text(texts.trip(found, language), reply_markup=buttons)
        self.store.drew(chat, found.station.key)

    async def _climb(self, message: Message, language: str) -> bool:
        """A half day with a hike, if one will do. Gives whether it did."""
        chat, news = message.chat.id, await self.outside.news()
        never, recent = self.store.excluded(chat, HIKE), self.store.recent_hikes(chat)
        hikes = [hike for hike in self.hikes.hikes.values() if hike.id not in never]
        found = await trip.climb(hikes, recent, datetime.now(TAIPEI), news, self.google)
        if found is not None:
            await self._send_hike(message, found.outing.hike, texts.climb(found, language), language, half_day=True)
        return found is not None

    def _trip_buttons(
        self, chat: int, station: Station, places: list[Place], language: str, choose: bool = False
    ) -> InlineKeyboardMarkup:
        """Those of a half day. With `choose`, what of it isn't for them, or is again."""
        says, here = SAYS[language], f"{station.key}:{'+'.join(place.id for place in places)}"
        if not choose:
            eat = InlineKeyboardButton(says["food"], url=texts.food(station, language))
            return InlineKeyboardMarkup(
                [[_button(says["again_trip"], "t")], [eat, _button(says["not_us"], f"tn:{here}")]]
            )
        rows = []
        ideas: list[tuple[Station | Place, str, str]] = [(station, STATION, station.key)]
        ideas += [(place, PLACE, place.id) for place in places]
        for idea, kind, id in ideas:
            gone, name = id in self.store.excluded(chat, kind), texts.name(idea, language)
            words = "include" if gone else "exclude_station" if kind == STATION else "exclude"
            rows.append([_button(says[words].format(name), f"t{'u' if gone else 'x'}:{here}:{id}")])
        return InlineKeyboardMarkup([*rows, [_button(says["return"], f"tb:{here}")]])

    async def _not_that_trip(self, update: Update, context: Context) -> None:
        """What of a half day isn't for them. Only the buttons change, as with a hike."""
        message, language = self._heard(update)
        query, (sign, key, ids, *which) = _tapped(update)
        station, said = self.places.stations.get(key), None
        near = {place.id: place for place, _ in station.walks} if station is not None else {}
        places = [near[id] for id in ids.split("+") if id in near]
        if station is None or not places:
            await query.answer()  # an old message, and they're no longer among the places
            return
        if which == [key]:
            said = self._decides(message.chat.id, sign[1], STATION, station, language)
        elif which and which[0] in near:
            said = self._decides(message.chat.id, sign[1], PLACE, near[which[0]], language)
        await query.answer(said)
        await _edit(message, None, self._trip_buttons(message.chat.id, station, places, language, sign != "tb"))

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

    def _shows(
        self, chat: int, station: Station, seed: int, number: int, language: str, gone: Place | None = None
    ) -> tuple[str, InlineKeyboardMarkup]:
        """A page of the station's places, and its buttons, which hold all that the next tap needs. A place that is just
        gone has a button to get it back."""
        says, without, here = SAYS[language], self.store.excluded(chat, PLACE), f"{station.key}:{seed}"
        row = [_button(says["again"], "d")]
        if (pages := draw.pages(station, without)) > 1:
            row.append(_button(says["others"], f"o:{here}:{(number + 1) % pages}"))
        eat = InlineKeyboardButton(says["food"], url=texts.food(station, language))
        if station.key in self.store.excluded(chat, STATION):
            not_us = _button(says["undo"], f"u:{STATION}:{here}:{number}")
        else:
            not_us = _button(says["not_us"], f"n:{here}:{number}")
        rows = [row, [eat, not_us]]
        if gone is not None:
            back = says["include"].format(texts.name(gone, language))
            rows.append([_button(back, f"u:{PLACE}:{here}:{number}:{gone.id}")])
        text = texts.station(station, draw.page(station, seed, number, without), language)
        return text, InlineKeyboardMarkup(rows)

    async def _close(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        await self.outside.close()
        if self.google is not None:
            await self.google.close()


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _tapped(update: Update) -> tuple[CallbackQuery, list[str]]:
    """The tap, and the parts of what its button carries."""
    assert update.callback_query is not None and update.callback_query.data is not None  # its handler's pattern
    return update.callback_query, update.callback_query.data.split(":")


async def _edit(message: Message, text: str | None, buttons: InlineKeyboardMarkup) -> None:
    """Without a text, only the buttons."""
    try:
        if text is None:
            await message.edit_reply_markup(buttons)
        else:
            await message.edit_text(text, reply_markup=buttons)
    except BadRequest as error:
        if "not modified" not in str(error):  # it was tapped twice
            raise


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
