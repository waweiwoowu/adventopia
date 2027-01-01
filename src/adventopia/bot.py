"""The Telegram bot. It answers its owner, and the people and groups on the owner's whitelist. It never writes first,
except to tell somebody that the owner has let them in."""

import asyncio
import contextlib
import logging
import random
import re
import sqlite3
import time
from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import Any

from telegram import (
    BotCommand,
    BotCommandScopeChat,
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
    Update,
    User,
)
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, NetworkError, TelegramError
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

from adventopia import badges, draw, plan, texts, trip
from adventopia.draw import Outing
from adventopia.google import Google
from adventopia.hikes import Hike, Hikes
from adventopia.metro import Metro
from adventopia.names import Names
from adventopia.outside import News, Outside
from adventopia.places import LINES, Place, Places, Station
from adventopia.plan import ANY, Then
from adventopia.store import Store
from adventopia.texts import CHINESE, ENGLISH, SAYS
from adventopia.trip import Climb, Trip
from adventopia.when import DARK, TAIPEI, too_late

log = logging.getLogger(__name__)

COMMANDS = ("draw", "hike", "trip", "mrt", "plans", "badges", "lang", "start")
PATIENCE = 30  # seconds for Telegram to answer after it got a picture: it can take more than the library's 5
BACKUP = 60 * 60  # seconds between two looks whether the day has its copy of the database
START = re.compile(r"/start\b")
ID = re.compile(r"-?[1-9]\d{0,15}")  # Telegram's are shorter than 2**52; that of a group has a minus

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
        owner: int | None,
    ) -> None:
        self.places, self.hikes, self.outside, self.google = places, hikes, outside, google
        self.metro, self.names = Metro(places.stations.values()), Names(places.stations.values())
        self.store, self.owner = store, owner
        self._strangers: dict[int, str] = {}  # and the language of each, for when the owner lets them in
        self._copies: asyncio.Task[None] | None = None  # makes those of the database, while the bot runs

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
            .post_init(self._begin)
            .post_shutdown(self._close)
            .build()
        )
        app.add_handler(TypeHandler(Update, self._only_the_allowed), group=-1)
        app.add_handler(CommandHandler("draw", self._draw))
        app.add_handler(CommandHandler("hike", self._hike))
        app.add_handler(CommandHandler("trip", self._trip))
        app.add_handler(CommandHandler("mrt", self._choose))
        app.add_handler(CommandHandler("plans", self._plans))
        app.add_handler(CommandHandler("badges", self._badges))
        app.add_handler(CommandHandler("lang", self._switch))
        app.add_handler(CommandHandler(["start", "help"], self._help))
        only_here = filters.User(self.owner) & filters.ChatType.PRIVATE  # nobody else is to see the names
        app.add_handler(CommandHandler("whitelist", self._whitelist, only_here))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._typed))
        # Each of these can end in a day that somebody chose, and the number of a plan that they are changing. And it
        # begins with "w:" if it's an answer to the question for the day, which is then no longer needed.
        for tapped, pattern in (
            (self._draw, "d"),
            (self._hike, "(w:)?h"),
            (self._trip, "(w:)?t"),
            (self._choose, "m"),
            (self._menu, f"l(:({'|'.join(LINES)}))?"),
            (self._page, r"(w:)?o:\w+:\d+:\d+"),
            (self._nearest_hike, r"(w:)?h:\w+:\d+"),
            (self._nearest_trip, r"(w:)?t:\w+:\d+(:[\w+]+)?"),
            (self._this, r"w:[ijs]:[\w:+]+"),
            (self._plans, "q"),
            (self._badges, "f"),
            (self._open, "v"),
            (self._keep, r"k:[ijos]:[\w:+]+"),
            (self._change, r"e:[ijos]:[\w:+]+"),
            (self._leave_it, r"b:[ijos]:[\w:+]+"),
            (self._cancel, r"z:[ijos]:[\w:+]+"),
            (self._went, r"g:[ijos]:[\w:+]+"),
            (self._undo, r"r:[ijos]:[\w:+]+"),
        ):
            app.add_handler(CallbackQueryHandler(tapped, pattern=f"^{pattern}{plan.THEN}$"))
        app.add_handler(CallbackQueryHandler(self._which_day, pattern=r"^p:"))
        app.add_handler(CallbackQueryHandler(self._calendar, pattern=r"^c:\d:"))
        app.add_handler(CallbackQueryHandler(self._nothing, pattern=r"^x$"))
        app.add_handler(CallbackQueryHandler(self._lets_google, pattern=r"^a:\d+:[01]$"))
        app.add_handler(CallbackQueryHandler(self._no_longer))  # any other
        app.add_error_handler(_log)
        return app

    async def _only_the_allowed(self, update: Update, context: Context) -> None:
        """Lets through the owner, and the people and groups on the whitelist. Nobody else gets an answer, not even to a
        tap; but whoever presses START is told their id, which the owner needs to let them in."""
        chat, person, message = update.effective_chat, update.effective_user, update.message
        if chat is None or person is None:
            raise ApplicationHandlerStop
        if person.id == self.owner or chat.id in self.store.whitelist():
            return
        if chat.id not in self._strangers and len(self._strangers) < 1000:
            self._strangers[chat.id] = texts.language(person.language_code)
            log.warning("Chat %s (%s) isn't on the whitelist", chat.id, chat.type)
        if chat.type == ChatType.PRIVATE and message is not None and START.match(message.text or ""):
            _, language = self._heard(update)
            copy = InlineKeyboardButton(SAYS[language]["copy_id"], copy_text=CopyTextButton(f"{chat.id}"))
            await message.reply_text(texts.stranger(chat.id, language), reply_markup=InlineKeyboardMarkup([[copy]]))
        raise ApplicationHandlerStop

    async def _whitelist(self, update: Update, context: Context) -> None:
        """The owner's: shows who else may use the bot, lets somebody in by their id, or takes them off."""
        message, language = await self._asked(update)
        buttons = None
        match [word.lower() for word in context.args or ["list"]]:
            case ["list"]:
                text, buttons = await self._members(context, language)
            case ["remove" | "rm" | "del", id] if ID.fullmatch(id):
                what = "is_off" if self.store.take_off(int(id)) else "was_off"
                text = await _about_member(what, int(id), context, language)
            case [id] if ID.fullmatch(id) and int(id) > 0:  # a group comes in once the owner uses the bot there
                what = "was_in"
                if int(id) != self.owner and self.store.let_in(int(id)):
                    what = "is_in" if await self._welcomes(int(id), context) else "is_in_unseen"
                text = await _about_member(what, int(id), context, language)
            case _:
                text = SAYS[language]["no_id"]
        await message.reply_text(text, reply_markup=buttons)

    async def _members(self, context: Context, language: str) -> tuple[str, InlineKeyboardMarkup | None]:
        """The whitelist, with a switch for each person: whether they may ask Google."""
        whitelist = self.store.whitelist()
        names = dict(zip(whitelist, await asyncio.gather(*(_name(id, context) for id in whitelist)), strict=True))
        switches = [
            _button(f"{'✅' if may else '⬜'} {names[id] or id}", f"a:{id}:{0 if may else 1}")
            for id, may in whitelist.items()
            if id > 0
        ]
        text = texts.members(names, context.bot.username, self.google is not None, language)
        return text, InlineKeyboardMarkup(_rows(switches, 2)) if switches else None

    async def _lets_google(self, update: Update, context: Context) -> None:
        """Turns one of those switches."""
        message, language = await self._asked(update)
        if _person(update).id == self.owner:  # only the owner has them, but a tap can be made up
            person, may = map(int, _tapped(update))
            self.store.lets_google(person, bool(may))
            await _edit(message, *await self._members(context, language))

    async def _welcomes(self, person: int, context: Context) -> bool:
        """Tells somebody that they're in: their START still waits for its answer. Gives whether that got through, since
        Telegram lets no bot write to people who never pressed it."""
        language = self.store.language(person) or self._strangers.get(person, CHINESE)
        text, buttons = self._introduction(language)
        try:
            await context.bot.send_message(person, f"{SAYS[language]['welcome']}\n\n{text}", reply_markup=buttons)
        except TelegramError as error:
            log.warning("Can't tell %s that they're in: %r", person, error)
            return False
        return True

    def _googles(self, update: Update) -> Google | None:
        """Google, if whoever wrote or tapped may ask it: the owner, and those whom the owner lets."""
        person = _person(update).id
        return self.google if person == self.owner or self.store.whitelist().get(person) else None

    async def _draw(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        chat = message.chat.id
        station = draw.order(self.places.worth, self.store.recent(chat))[0]
        text, buttons = self._card(chat, station, _seed(), 0, language, _then(update))
        await message.reply_text(text, reply_markup=buttons)
        self.store.drew(chat, station.key)

    async def _choose(self, update: Update, context: Context) -> None:
        """The lines of the metro, to choose a station from; or the station that somebody named after the command."""
        if context.args:
            await self._named(update, " ".join(context.args))
            return
        message, language = await self._asked(update)
        text, buttons = _lines(language, _then(update))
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
            text, buttons = self._card(message.chat.id, found[0], _seed(), 0, language)
        else:
            says = SAYS[language]
            text = says["which_station" if fits else "similar_station" if found else "no_station"]
            buttons = self._to_choose(found, _button(says["choose"], "m"), language)
        await message.reply_text(text, reply_markup=buttons)

    async def _menu(self, update: Update, context: Context) -> None:
        """The stations of a line, or the lines again, in the same message."""
        message, language = await self._asked(update)
        line, then = "".join(_tapped(update)), _then(update)
        await _edit(message, *(self._stations(line, language, then) if line else _lines(language, then)))

    async def _page(self, update: Update, context: Context) -> None:
        """The station that somebody chose, or its next places, in the same message."""
        message, language = await self._asked(update)
        (key, seed, number), then = _tapped(update), _then(update)
        if (station := self.places.stations.get(key)) is not None:  # or else it's gone since that message
            then = self._chosen(update, message, f"o:{key}:{seed}:{number}", then)
            card = self._card(message.chat.id, station, int(seed), int(number), language, then)
            await _edit(message, *card)
            if _chose(update):
                await self._relist(message.chat.id, context)

    async def _no_longer(self, update: Update, context: Context) -> None:
        """A button that only old messages have: 🚫 不適合我們, and those that came after it."""
        _, language = self._heard(update)
        assert update.callback_query is not None
        await update.callback_query.answer(SAYS[language]["no_longer"])

    async def _nothing(self, update: Update, context: Context) -> None:
        """What only fills the calendar: the months, the weekdays, and the days that are over."""
        assert update.callback_query is not None
        await update.callback_query.answer()

    async def _hike(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        recent, news = self.store.recent_hikes(message.chat.id), await self.outside.news()
        now, then = datetime.now(TAIPEI), _then(update)
        outing = draw.hike(self.hikes.hikes.values(), recent, now, news, chosen=then.day)
        if outing is None:
            await self._no_hike(message, news, language, "h", then)
        else:
            await self._send(message, outing, _idea_of(outing), then, language)
        await self._answered(update, context)

    async def _this(self, update: Update, context: Context) -> None:
        """The same hike or half day on the day that somebody chose for it, or why not."""
        message, language = await self._asked(update)
        idea, (day, number) = _idea(update), _then(update)
        found = await self._find(idea, day := day or _today(), self._googles(update))
        if found is None:
            return  # it's gone since that message
        if isinstance(found, str):
            await _edit(message, *self._not_that_day(idea, Then(day, number), found, language))
            return
        idea, then = _idea_of(found), Then(_day_of(found), number)  # Google may call one of the places closed now
        await self._send(message, found, idea, self._chosen(update, message, idea, then), language)
        await self._answered(update, context)

    async def _find(self, idea: str, day: date, google: Google | None) -> Outing | Trip | Climb | str | None:
        """The hike or the half day on that day, or why it won't do then. None if it's gone from the data."""
        kind, key, *ids = idea.split(":")
        if kind == "s":
            if (station := self.places.stations.get(key)) is None:
                return None
            here = trip.only(station, ids[0].split("+"))
            return await trip.trip([here], datetime.now(TAIPEI), google, day) or "now"
        if (hike := self.hikes.hikes.get(key)) is None:
            return None
        news, now = await self.outside.news(), datetime.now(TAIPEI)
        if kind == "i":
            return draw.hike([hike], (), now, news, chosen=day) or draw.why_not(hike, now, news, day)
        climb = await trip.climb([hike], (), now, news, google, day)
        return climb or draw.why_not(hike, now, news, day, dry=True)

    async def _nearest_hike(self, update: Update, context: Context) -> None:
        """The nearest hike to the station that somebody chose, or the next nearest from a number on. After the farthest
        it begins again."""
        message, language = await self._asked(update)
        (key, number), then = _tapped(update), _then(update)
        if (station := self.places.stations.get(key)) is None:
            return
        news, now = await self.outside.news(), datetime.now(TAIPEI)
        near = _from(int(number), self.metro.nearest_hikes(station, self.hikes.hikes.values()))
        if (outing := draw.first_hike([hike for hike, _ in near], now, news, then.day)) is None:
            await self._no_hike(message, news, language, f"h:{key}:{number}", then)
        else:
            found, idea = [hike for hike, _ in near].index(outing.hike), _idea_of(outing)
            first, way = near[0][0], near[found][1]
            why = (first, draw.why_not(first, now, news, then.day)) if found else None
            this, next_ = (f"h:{key}:{(int(number) + found + more) % len(near)}" for more in (0, 1))
            further = _button(SAYS[language]["further_hike"], plan.on(next_, then))
            if not found:  # or else it isn't the one that somebody chose the day for
                then = self._chosen(update, message, idea, then)
            text = texts.hike(outing, language, way, why, self._been(message.chat.id, idea))
            await self._send(message, outing, idea, then, language, text, further, this)
        await self._answered(update, context)

    async def _no_hike(self, message: Message, news: News, language: str, retry: str, then: Then) -> None:
        says, now = SAYS[language], datetime.now(TAIPEI)
        if draw.unread(news, now, then.day):
            text = says["no_forecast"]
        else:
            text = says["no_hike"] if then.day is None else texts.no_hike_then(then.day, now.date(), language)
        instead = [
            [_button(says["retry"], plan.on(retry, then)), _button(says["first"], plan.on("d", then))],
            [_button(says["plan"], plan.on(f"p:{retry}", Then(None, then.number)))],
        ]
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(instead))

    async def _send(
        self,
        message: Message,
        found: Outing | Trip | Climb,
        idea: str,
        then: Then,
        language: str,
        text: str = "",
        further: InlineKeyboardButton | None = None,
        ask: str = "",
    ) -> None:
        """A hike or half a day, with the buttons for the idea. `text` is its own unless it's near a station that
        somebody chose: then `further` brings the next nearest, and 📅 asks for `ask`."""
        buttons = self._buttons(message.chat.id, idea, then, language, further, ask)
        been = self._been(message.chat.id, idea)
        if isinstance(found, Trip):
            await message.reply_text(text or texts.trip(found, language, been=been), reply_markup=buttons)
            self.store.drew(message.chat.id, found.station.key)
        elif isinstance(found, Climb):
            await self._send_hike(message, found.outing.hike, texts.climb(found, language, been), buttons)
        else:
            await self._send_hike(message, found.hike, text or texts.hike(found, language, been=been), buttons)

    async def _send_hike(self, message: Message, hike: Hike, text: str, buttons: InlineKeyboardMarkup) -> None:
        """The hike under its map, or after it if the text is too long for that. If the map doesn't get through, such as
        in a group that forbids pictures, the text comes alone."""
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
        (message, language), then, google = await self._asked(update), _then(update), self._googles(update)
        found: Trip | Climb | None = None
        if random.random() < trip.CLIMBS:
            news, recent = await self.outside.news(), self.store.recent_hikes(message.chat.id)
            hikes, now = self.hikes.hikes.values(), datetime.now(TAIPEI)
            found = await trip.climb(hikes, recent, now, news, google, then.day)
        if found is None:
            stations = draw.order(self.places.worth, self.store.recent(message.chat.id))
            found = await trip.trip(stations, datetime.now(TAIPEI), google, then.day)
        if found is None:
            await _no_trip(message, language, "t", then)
        else:
            then = then._replace(day=then.day and _day_of(found))  # it can be too late for the chosen one
            await self._send(message, found, _idea_of(found), then, language)
        await self._answered(update, context)

    async def _nearest_trip(self, update: Update, context: Context) -> None:
        """Half a day at the station that somebody chose or at the nearest that has one, or from a number on at the next
        nearest. After the farthest it begins again. For another day, the first one keeps its places."""
        message, language = await self._asked(update)
        (key, number, *ids), then = _tapped(update), _then(update)
        if (station := self.places.stations.get(key)) is None:
            return
        near = _from(int(number), self.metro.nearest(station, filter(trip.has_one, self.places.stations.values())))
        stations = [one for one, _ in near]
        if ids:
            stations[0] = trip.only(stations[0], ids[0].split("+"))
        if (found := await trip.trip(stations, datetime.now(TAIPEI), self._googles(update), then.day)) is None:
            await _no_trip(message, language, f"t:{key}:{(int(number) + 1) % len(near)}", then)
        else:
            place, idea = stations.index(found.station), _idea_of(found)
            then = then._replace(day=then.day and _day_of(found))
            instead, been = near[0][0] if place else None, self._been(message.chat.id, idea)
            text = texts.trip(found, language, near[place][1], instead, been)
            this, next_ = (f"t:{key}:{(int(number) + place + more) % len(near)}" for more in (0, 1))
            further = _button(SAYS[language]["further_trip"], plan.on(next_, then))
            if not place:  # as for a hike
                then = self._chosen(update, message, idea, then)
            ask = f"{this}:{idea.split(':')[2]}"
            await self._send(message, found, idea, then, language, text, further, ask)
        await self._answered(update, context)

    async def _which_day(self, update: Update, context: Context) -> None:
        """Asks whether an idea is for today, or tomorrow if it's too late, or for another day."""
        message, language = await self._asked(update)
        idea, number = _idea(update), _then(update).number
        if (about := self._about(idea)) is None:
            return
        what, first = about
        soon = texts.first_up(texts.the_day(first, _today(), language))
        choice = [
            [_button(soon, plan.on(f"w:{idea}", Then(first, number)))],
            [_button(SAYS[language]["other_day"], plan.on(f"c:0:{idea}", Then(None, number)))],
        ]
        await message.reply_text(texts.which_day(what, language), reply_markup=InlineKeyboardMarkup(choice))

    async def _calendar(self, update: Update, context: Context) -> None:
        """The same question, with a page of the calendar."""
        message, language = await self._asked(update)
        page, _, idea = _idea(update).partition(":")
        if (about := self._about(idea)) is not None:
            what, first = about
            days = InlineKeyboardMarkup(_days(idea, first, int(page), language, _then(update).number))
            await _edit(message, texts.which_day(what, language), days)

    def _not_that_day(self, idea: str, then: Then, why: str, language: str) -> tuple[str, InlineKeyboardMarkup]:
        """Why the idea won't do on that day, and the calendar again, or another idea for the day."""
        about, day = self._about(idea), then.day
        assert about is not None and day is not None  # whoever calls it has looked
        what, first = about
        assert what is not None  # chance didn't choose it
        name, kind = ("again_hike", "h") if idea[0] == "i" else ("again_trip", "t")
        rows = _days(idea, first, plan.page_of(day, first), language, then.number)
        rows.append([_button(SAYS[language][name], plan.on(kind, then))])
        return texts.not_that_day(what, day, _today(), why, language), InlineKeyboardMarkup(rows)

    def _chosen(self, update: Update, message: Message, idea: str, then: Then) -> Then:
        """Plans the idea, or puts it in the place of a plan, if somebody has just chosen the day for it. After that,
        it's no longer about changing one."""
        if then.day is None or not _chose(update):
            return then
        if then.number is None:
            self.store.plan(message.chat.id, idea, then.day)
        else:
            self.store.change(message.chat.id, then.number, idea, then.day)
        return Then(then.day)

    async def _answered(self, update: Update, context: Context) -> None:
        """Takes the question for the day away, if that is what was tapped: the idea for that day is there now."""
        if _chose(update) and update.effective_message is not None:
            with contextlib.suppress(BadRequest):  # it was tapped twice
                await update.effective_message.delete()
            await self._relist(update.effective_message.chat.id, context)

    def _buttons(
        self,
        chat: int,
        idea: str,
        then: Then,
        language: str,
        further: InlineKeyboardButton | None = None,
        ask: str = "",
    ) -> InlineKeyboardMarkup:
        """What stands below an idea. Once it's planned, one can only change or cancel that, or open a page elsewhere.
        Before that, and while somebody changes a plan, the buttons look for other ideas, for the same day if it has
        one. Then nothing is planned or changed until somebody taps 📌 or ✅, or chooses a day."""
        says, day, plans = SAYS[language], then.day, self.store.plans(chat, _today())
        if day is not None and then.number is None:
            for number, (planned, its_day) in plans.items():
                if its_day == day and plan.same(idea, planned):
                    return self._planned(planned, Then(day, number), language)
        if then.number not in plans:
            then = Then(day)  # somebody has cancelled it since
        rows = self._others(idea, then, language, further)
        which = _button(says["plan" if day is None else "move"], plan.on(f"p:{ask or idea}", Then(None, then.number)))
        if then.number is not None:
            old, its_day = plans[then.number]
            here = plan.same(idea, old) and day == its_day
            if not here or idea != old:
                instead = texts.instead_of(self._what(*old.split(":")), language)
                rows.append([_button(says["these_places"] if here else instead, plan.on(f"k:{idea}", then))])
            rows.append([which])
            if here:
                rows[-1].append(_button(says["leave_it"], plan.on(f"b:{old}", then)))
        elif day is not None:
            rows.append([_button(says["keep"], plan.on(f"k:{idea}", then)), which])
        elif idea[0] in "ij":
            rows[-1].append(which)
        else:
            rows.append([which])
        return InlineKeyboardMarkup(rows)

    def _planned(self, idea: str, then: Then, language: str) -> InlineKeyboardMarkup:
        """What stands below a plan. From its day on, one can say that they went. If its hike or station is gone from
        the data, one can't change it, or send it to anybody."""
        says, what, today = SAYS[language], self._what(*idea.split(":")), _today()
        assert then.day is not None  # every plan has one
        if then.day < today:
            return self._did_you_go(idea, then, language)
        rows = [[_button(says["cancel"], plan.on(f"z:{idea}", then))], [_button(says["see_plans"], "q")]]
        if what is not None:
            rows[0].insert(0, _button(says["change_plan"], plan.on(f"e:{idea}", then)))
            rows[1].insert(0, _on_line(idea, then.day, what, language))
        if then.day == today:
            rows.insert(0, [_button(says["went"], plan.on(f"g:{idea}", then))])
        if what is not None:
            rows.insert(0, _hike_links(what, language) if isinstance(what, Hike) else [_food(what, language)])
        return InlineKeyboardMarkup(rows)

    def _did_you_go(self, idea: str, then: Then, language: str) -> InlineKeyboardMarkup:
        """What stands below a plan once its day is over, or nearly."""
        says = SAYS[language]
        rows = [
            [
                _button(says["went"], plan.on(f"g:{idea}", then)),
                _button(says["did_not_go"], plan.on(f"z:{idea}", then)),
            ],
            [_button(says["see_plans"], "q")],
        ]
        if self._what(*idea.split(":")) is not None:
            rows.insert(1, [_button(says["go_later"], plan.on(f"p:{idea}", Then(None, then.number)))])
        return InlineKeyboardMarkup(rows)

    def _others(
        self, idea: str, then: Then, language: str, further: InlineKeyboardButton | None
    ) -> list[list[InlineKeyboardButton]]:
        """Those that look for other ideas, which hold all that the next tap needs, and the links."""
        says, (kind, key, *rest) = SAYS[language], idea.split(":")
        if kind in "ij":
            name, data = ("again_hike", "h") if kind == "i" else ("again_trip", "t")
            route, there = _hike_links(self.hikes.hikes[key], language)
            return [[further or _button(says[name], plan.on(data, then)), route], [there]]
        station = self.places.stations[key]
        see = [_food(station, language)]
        if kind == "s":
            return [[further or _button(says["again_trip"], plan.on("t", then)), *see]]
        (seed, number), pages = rest, draw.pages(station)
        here = [
            _button(says["trip_here" if trip.has_one(station) else "nearest_trip"], plan.on(f"t:{key}:0", then)),
            _button(says["hike_here" if key in self.hikes.stations else "nearest_hike"], plan.on(f"h:{key}:0", then)),
        ]
        if pages > 1:
            see.insert(0, _button(says["others"], plan.on(f"o:{key}:{seed}:{(int(number) + 1) % pages}", then)))
        return [here, see, [_button(says["again"], plan.on("d", then)), _button(says["choose"], plan.on("m", then))]]

    async def _plans(self, update: Update, context: Context) -> None:
        """What the chat plans, with a button to open each."""
        message, language = await self._asked(update)
        text, buttons = self._list(message.chat.id, language)
        sent = await message.reply_text(text, reply_markup=buttons)
        self.store.listed(message.chat.id, sent.message_id, language)

    def _list(self, chat: int, language: str) -> tuple[str, InlineKeyboardMarkup]:
        """The chat's plans. Without any, it offers to find an idea."""
        says, today = SAYS[language], _today()
        plans = self.store.plans(chat, today)
        those = [(idea, day, self._what(*idea.split(":"))) for idea, day in plans.values()]
        shown = those[: plan.SHOWN]
        rows = [
            [_button(texts.on_a_plan(*one, language), plan.on("v", Then(None, number)))]
            for number, one in zip(plans, shown, strict=False)
        ]
        if not plans:
            rows = [
                [_button(says[name], to)] for name, to in (("first", "d"), ("first_hike", "h"), ("first_trip", "t"))
            ]
        return texts.plans(shown, len(those) - len(shown), today, language), InlineKeyboardMarkup(rows)

    async def _badges(self, update: Update, context: Context) -> None:
        """What the chat has done so far, and its badges."""
        message, language = await self._asked(update)
        says = SAYS[language]
        ideas = [
            [_button(says["first"], "d"), _button(says["first_hike"], "h")],
            [_button(says["first_trip"], "t"), _button(says["see_plans"], "q")],
        ]
        text = texts.badges(self._tally(message.chat.id), language)
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(ideas))

    def _tally(self, chat: int, without: int | None = None) -> badges.Tally:
        """What the chat has done, or had before it noted the plan with that number."""
        ideas = [idea for number, (idea, _) in self.store.done(chat).items() if number != without]
        return badges.tally(ideas, self.hikes.hikes, self.places.stations)

    async def _relist(self, chat: int, context: Context) -> None:
        """The last list of the chat's plans shows them as they are now: it's often just above the one that changed."""
        if (last := self.store.last_list(chat)) is None:
            return
        number, language = last
        text, buttons = self._list(chat, language)
        try:
            await context.bot.edit_message_text(text, chat_id=chat, message_id=number, reply_markup=buttons)
        except BadRequest:  # it's the same, or somebody has deleted it
            pass
        except TelegramError as error:  # the plan has changed all the same
            log.warning("The list in chat %s is still the old one: %r", chat, error)

    async def _open(self, update: Update, context: Context) -> None:
        """A plan from the list, in a message of its own: with the newest forecast, or why it won't do any more. If it's
        too late for it, the bot asks whether they went."""
        (message, language), number, today = self._heard(update), _then(update).number, _today()
        assert update.callback_query is not None
        chat, says = message.chat.id, SAYS[language]
        its = None if number is None else self.store.plans(chat, today).get(number)
        if its is None:
            await update.callback_query.answer(says["changed_since"])
            await _edit(message, *self._list(chat, language))
            return
        await update.callback_query.answer()
        (idea, day), then = its, Then(its[1], number)
        what = self._what(*idea.split(":"))
        if isinstance(what, Station) and idea[0] == "o" and day >= today:
            _, _, seed, page = idea.split(":")
            text, buttons = self._card(chat, what, int(seed), int(page), language, Then(day))
            await message.reply_text(text, reply_markup=buttons)
            return
        found = None if what is None else DARK if day < today else await self._find(idea, day, self._googles(update))
        if what is None or found is None:
            text = texts.gone(day, today, language)
            await message.reply_text(text, reply_markup=self._planned(idea, then, language))
        elif day <= today and (found == DARK or (not isinstance(found, str) and _day_of(found) != day)):
            text = texts.did_you_go(idea, day, what, today, language)
            await message.reply_text(text, reply_markup=self._did_you_go(idea, then, language))
        elif isinstance(found, str):
            text, days = self._not_that_day(idea, then, found, language)
            rows = [*days.inline_keyboard]
            if day == today:  # they may have been there before the weather changed
                rows.append((_button(says["went"], plan.on(f"g:{idea}", then)),))
            rows.append((_button(says["cancel"], plan.on(f"z:{idea}", then)), _button(says["see_plans"], "q")))
            await message.reply_text(text, reply_markup=InlineKeyboardMarkup(rows))
        else:
            await self._send(message, found, idea, Then(day), language)

    async def _keep(self, update: Update, context: Context) -> None:
        """Plans an idea that somebody found for a day, or puts it in the place of the plan that they are changing."""
        if (tapped := await self._planning(update)) is None:
            return
        message, language, idea, day, number = tapped
        if number is None:
            self.store.plan(message.chat.id, idea, day)
        else:
            self.store.change(message.chat.id, number, idea, day)
        await self._now(update, message, "kept" if number is None else "changed", language, idea, Then(day))
        await self._relist(message.chat.id, context)

    async def _change(self, update: Update, context: Context) -> None:
        """Gives a plan the buttons that look for other ideas. It changes only once somebody has found one."""
        if (tapped := await self._planning(update, still=True)) is not None:
            message, language, idea, day, number = tapped
            await self._now(update, message, "how_to_change", language, idea, Then(day, number))

    async def _leave_it(self, update: Update, context: Context) -> None:
        """Back to the plan as it is. A station may show other places by now."""
        if (tapped := await self._planning(update, still=True)) is None:
            return
        message, language, idea, day, _ = tapped
        what, (kind, _, *rest) = self._what(*idea.split(":")), idea.split(":")
        if kind == "o" and isinstance(what, Station):
            assert update.callback_query is not None
            await update.callback_query.answer()
            seed, page = map(int, rest)
            await _edit(message, *self._card(message.chat.id, what, seed, page, language, Then(day)))
        else:
            await self._now(update, message, "", language, idea, Then(day))

    async def _cancel(self, update: Update, context: Context) -> None:
        """Cancels a plan, also one whose day is over if they didn't go, with a button to undo it."""
        await self._end(update, context, went=False)

    async def _went(self, update: Update, context: Context) -> None:
        """Notes that they went, with a button to undo it, and one for the badges, which names those that are new. From
        then on, whatever comes up there says so."""
        await self._end(update, context, went=True)

    async def _end(self, update: Update, context: Context, went: bool) -> None:
        if (tapped := await self._planning(update, over=True)) is None:
            return
        message, language, idea, day, number = tapped
        assert update.callback_query is not None
        chat, says = message.chat.id, SAYS[language]
        its, done = self.store.plans(chat, _today()).get(number or 0), self.store.done(chat).get(number or 0)
        twice = done == (idea, day) if went else done is None  # it's no plan any more, just as this button wants it
        if number is None or (its != (idea, day) if its else not twice):
            await self._changed_since(update, message, language)
            return
        (self.store.went if went else self.store.cancel)(chat, number)
        said = says["noted" if went else "cancelled"]
        rows = [[_button(says["undo_went" if went else "undo"], plan.on(f"r:{idea}", Then(day, number)))]]
        if went:
            before = self._tally(chat, without=number).badges
            new = [badge for badge in self._tally(chat).badges if badge not in before]
            earned = texts.new_badges(new, language) if new else ""
            said = f"{said} {earned}".strip()
            rows.append([_button(earned or says["see_badges"], "f")])
        await update.callback_query.answer(said)
        await _swap(message, InlineKeyboardMarkup([*rows, [_button(says["see_plans"], "q")]]))
        await self._relist(chat, context)

    async def _undo(self, update: Update, context: Context) -> None:
        """Makes a plan again of one that somebody cancelled, or noted as done."""
        if (tapped := await self._planning(update, over=True)) is not None:
            message, language, idea, day, number = tapped
            its = self.store.plans(message.chat.id, _today()).get(number or 0)
            if number is None or its not in (None, (idea, day)):  # it came back below another message, and changed
                await self._changed_since(update, message, language)
                return
            self.store.bring_back(message.chat.id, idea, day, number)
            await self._now(update, message, "kept", language, idea, Then(day))
            await self._relist(message.chat.id, context)

    async def _planning(
        self, update: Update, still: bool = False, over: bool = False
    ) -> tuple[Message, str, str, date, int | None] | None:
        """The message, the language, and what the button carries for a plan. None if its day is over, unless it may be
        `over` and the plan still waits, or with `still` if the plan is another one by now: then the bot has said so."""
        (message, language), idea, (day, number) = self._heard(update), _idea(update), _carried(update)[1]
        assert update.callback_query is not None
        if day is None or day < _today() - timedelta(days=plan.WAITS if over else 0):
            its = None if number is None else self.store.plans(message.chat.id, _today()).get(number)
            if day is not None and its == (idea, day):  # this message is from before, and now it asks whether they went
                await self._now(update, message, "over_did_you_go", language, idea, Then(day))
            else:
                await update.callback_query.answer(SAYS[language]["over"])
            return None
        if still:
            its = None if number is None else self.store.plans(message.chat.id, _today()).get(number)
            if its != (idea, day) or self._what(*idea.split(":")) is None:
                await self._changed_since(update, message, language)
                return None
        return message, language, idea, day, number

    async def _now(self, update: Update, message: Message, says: str, language: str, idea: str, then: Then) -> None:
        """Tells whoever tapped, and gives the message the buttons that its idea has now."""
        assert update.callback_query is not None
        await update.callback_query.answer(SAYS[language][says] if says else None)
        await _swap(message, self._buttons(message.chat.id, idea, then, language))

    async def _changed_since(self, update: Update, message: Message, language: str) -> None:
        """What a message about a plan says once the plan is another one."""
        assert update.callback_query is not None
        await update.callback_query.answer(SAYS[language]["changed_since"])
        await _swap(message, InlineKeyboardMarkup([[_button(SAYS[language]["see_plans"], "q")]]))

    def _about(self, idea: str) -> tuple[Station | Hike | None, date] | None:
        """What an idea is about, unless chance still has to find it, and the first day for it: today, or tomorrow if
        it's too late. None if it's gone since that message."""
        now, (kind, *rest) = datetime.now(TAIPEI), idea.split(":")
        what = self._what(kind, *rest) if rest else None
        if rest and what is None:
            return None
        if isinstance(what, Station) or kind == "t":
            return what, trip.setting_off(now).date()
        late = all(too_late(hike, now.date(), now) for hike in ([what] if what else self.hikes.hikes.values()))
        return what, now.date() + timedelta(days=late)

    def _what(self, kind: str, key: str, number: str = "0", *_: str) -> Station | Hike | None:
        """The hike or the station that such a button carries: itself, or by its number among the nearest to one."""
        hikes, stations = self.hikes.hikes, self.places.stations
        if kind in "ij":
            return hikes.get(key)
        station = stations.get(key)
        if station is None or kind in "os":
            return station
        if kind == "h":
            return _from(int(number), self.metro.nearest_hikes(station, hikes.values()))[0][0]
        return _from(int(number), self.metro.nearest(station, filter(trip.has_one, stations.values())))[0][0]

    async def _switch(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        other = ENGLISH if language == CHINESE else CHINESE
        self.store.speaks(_person(update).id, other)
        await message.reply_text(SAYS[other]["language"])

    async def _help(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        text, buttons = self._introduction(language)
        await message.reply_text(text, reply_markup=buttons)

    def _introduction(self, language: str) -> tuple[str, InlineKeyboardMarkup]:
        """What the bot does, and buttons to begin with."""
        says = SAYS[language]
        first = [
            [_button(says["first"], "d"), _button(says["first_hike"], "h")],
            [_button(says["first_trip"], "t"), _button(says["choose"], "m")],
            [_button(says["see_plans"], "q")],
        ]
        return texts.about(self.places, self.hikes, language), InlineKeyboardMarkup(first)

    def _card(
        self, chat: int, station: Station, seed: int, number: int, language: str, then: Then = ANY
    ) -> tuple[str, InlineKeyboardMarkup]:
        """A page of the station's places, and its buttons."""
        idea, when = f"o:{station.key}:{seed}:{number}", texts.the_day(then.day, _today(), language) if then.day else ""
        text = texts.station(station, draw.page(station, seed, number), language, when, self._been(chat, idea))
        return text, self._buttons(chat, idea, then, language)

    def _been(self, chat: int, idea: str) -> date | None:
        """The last day on which the chat went to that hike or station, as somebody said below its plan."""
        done = self.store.done(chat).values()  # the newest first
        return next((day for other, day in done if plan.same_place(idea, other)), None)

    def _stations(self, line: str, language: str, then: Then) -> tuple[str, InlineKeyboardMarkup]:
        """Those of a line, in their order."""
        back = _button(SAYS[language]["other_lines"], plan.on("l", then))
        return texts.stations(line, language), self._to_choose(self.metro.lines[line], back, language, then)

    def _to_choose(
        self, stations: list[Station], other: InlineKeyboardButton, language: str, then: Then = ANY
    ) -> InlineKeyboardMarkup:
        """A button for each, which also says whether there is a hike, and another one below."""
        seed, hikes = _seed(), self.hikes.stations
        buttons = [
            _button(texts.on_a_button(one, one.key in hikes, language), plan.on(f"o:{one.key}:{seed}:0", then))
            for one in stations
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
        if person.id == self.owner and message.chat.type != ChatType.PRIVATE:
            self.store.let_in(message.chat.id)  # where the owner uses the bot, everyone may
        return message, self.store.language(person.id) or texts.language(person.language_code)

    async def _begin(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        self._copies = asyncio.create_task(self._back_up())
        await self._name_the_commands(app)

    async def _back_up(self) -> None:
        """Makes the day's copy of the database in the first hour after midnight, or at the start if the bot was off. If
        that fails, it says so and tries again."""
        while True:
            try:
                if (copy := self.store.back_up(_today())) is not None:
                    log.info("The day's copy of the database: %s", copy.name)
            except (sqlite3.Error, OSError) as error:
                log.error("No copy of the database: %r", error)
            await asyncio.sleep(BACKUP)

    async def _name_the_commands(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        """What Telegram lists when someone types a slash. In the owner's chat, /whitelist is there too."""
        for language, code in ((ENGLISH, None), (CHINESE, "zh")):
            commands = [BotCommand(name, SAYS[language][name]) for name in (*COMMANDS, "whitelist")]
            await app.bot.set_my_commands(commands[:-1], language_code=code)
            if self.owner is not None:
                try:
                    await app.bot.set_my_commands(commands, BotCommandScopeChat(self.owner), code)
                except BadRequest as error:  # the owner has never pressed START
                    log.warning("The owner's menu has no /whitelist until the next start: %r", error)

    async def _close(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        if self._copies is not None:
            self._copies.cancel()
        await self.outside.close()
        if self.google is not None:
            await self.google.close()


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _rows(buttons: list[InlineKeyboardButton], wide: int) -> list[tuple[InlineKeyboardButton, ...]]:
    return list(batched(buttons, wide, strict=False))


def _days(idea: str, first: date, page: int, language: str, changes: int | None) -> list[list[InlineKeyboardButton]]:
    """A page of the calendar, from the first day on that will do, with the year and the month above its days. It may be
    for a plan that one `changes`."""
    says, page = SAYS[language], min(page, plan.PAGES - 1)
    rows: list[list[InlineKeyboardButton]] = []
    for month, weeks in plan.months(first, page).items():
        rows.append([_button(texts.month(month, language), "x")])
        if len(rows) == 1:
            rows.append([_button(name, "x") for name in texts.weekdays(language)])
        for week in weeks:
            rows.append(
                [
                    _button(f"{day.day}", plan.on(f"w:{idea}", Then(day, changes))) if day else _button("·", "x")
                    for day in week
                ]
            )
    turn = [("earlier", page - 1), ("later_days", page + 1)]
    rows.append(
        [
            _button(says[where], plan.on(f"c:{to}:{idea}", Then(None, changes)))
            for where, to in turn
            if 0 <= to < plan.PAGES
        ]
    )
    return rows


def _idea_of(found: Outing | Trip | Climb) -> str:
    """As a button carries it. A message has the places of a half day by when they close, which is another order on
    another day; here the same places are always the same."""
    if isinstance(found, Trip):
        return f"s:{found.station.key}:{'+'.join(sorted(place.id for place, _, _ in found.sights))}"
    return f"j:{found.outing.hike.id}" if isinstance(found, Climb) else f"i:{found.hike.id}"


def _day_of(found: Outing | Trip | Climb) -> date:
    if isinstance(found, Trip):
        return found.start.date()
    return (found.outing if isinstance(found, Climb) else found).window.day


def _carried(update: Update) -> tuple[str, Then]:
    """What the button carries, and its day and its plan. A command carries nothing."""
    query = update.callback_query
    return plan.split(query.data) if query is not None and query.data is not None else ("", ANY)


def _tapped(update: Update) -> list[str]:
    """What the button carries after its first letter."""
    return _carried(update)[0].removeprefix("w:").split(":")[1:]


def _idea(update: Update) -> str:
    """The idea in a button that does something with it."""
    return _carried(update)[0].partition(":")[2]


def _chose(update: Update) -> bool:
    """Whether somebody has just chosen a day."""
    return _carried(update)[0].startswith("w:")


def _then(update: Update) -> Then:
    """The day that somebody chose, and the plan that they are changing. Once the day is over, the button is as good as
    one without."""
    then = _carried(update)[1]
    return then if then.day is None or then.day >= _today() else ANY


def _today() -> date:
    return datetime.now(TAIPEI).date()


def _seed() -> int:
    """For the order of a station's places."""
    return random.randrange(10**6)


def _from[T](number: int, near: list[T]) -> list[T]:
    """The same, beginning at that number."""
    number %= len(near)
    return near[number:] + near[:number]


async def _edit(message: Message, text: str, buttons: InlineKeyboardMarkup | None) -> None:
    with _twice():
        await message.edit_text(text, reply_markup=buttons)


async def _swap(message: Message, buttons: InlineKeyboardMarkup) -> None:
    """Only the buttons, which a map's message has too."""
    with _twice():
        await message.edit_reply_markup(buttons)


@contextlib.contextmanager
def _twice() -> Iterator[None]:
    """Whoever taps twice asks for the same change again, which Telegram refuses."""
    try:
        yield
    except BadRequest as error:
        if "not modified" not in str(error):
            raise


async def _no_trip(message: Message, language: str, retry: str, then: Then) -> None:
    says = SAYS[language]
    instead = [
        [_button(says["retry_trip"], plan.on(retry, then)), _button(says["first_hike"], plan.on("h", then))],
        [_button(says["plan"], plan.on(f"p:{retry}", Then(None, then.number)))],
    ]
    await message.reply_text(says["no_trip"], reply_markup=InlineKeyboardMarkup(instead))


def _lines(language: str, then: Then = ANY) -> tuple[str, InlineKeyboardMarkup]:
    """The lines of the metro."""
    buttons = [_button(texts.sign(line, language), plan.on(f"l:{line}", then)) for line in LINES]
    return SAYS[language]["lines"], InlineKeyboardMarkup(_rows(buttons, 2))


def _hike_links(hike: Hike, language: str) -> list[InlineKeyboardButton]:
    says = SAYS[language]
    route = InlineKeyboardButton(says["route"], url=texts.route(hike))
    return [route, InlineKeyboardButton(says["there"], url=texts.way_there(hike))]


def _on_line(idea: str, day: date, what: Station | Hike, language: str) -> InlineKeyboardButton:
    """Sends a plan to friends on LINE. The bot itself sends nothing there: whoever taps does, on their phone."""
    kind, _, *rest = idea.split(":")
    walks: Sequence[tuple[Place, int]] = ()
    if isinstance(what, Station):
        walks = (
            draw.page(what, int(rest[0]), int(rest[1])) if kind == "o" else trip.only(what, rest[0].split("+")).walks
        )
    return InlineKeyboardButton(SAYS[language]["on_line"], url=texts.on_line(idea, day, what, walks, language))


def _food(station: Station, language: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(SAYS[language]["food"], url=texts.food(station, language))


def _person(update: Update) -> User:
    assert update.effective_user is not None  # as in _asked
    return update.effective_user


async def _name(id: int, context: Context) -> str:
    """What a person or a group is called now. The bot asks Telegram each time, and keeps no names. It's empty if
    Telegram doesn't say, since it tells a bot only of those who have written to it."""
    try:
        return (await context.bot.get_chat(id)).effective_name or ""
    except TelegramError:
        return ""


async def _about_member(what: str, id: int, context: Context, language: str) -> str:
    return texts.on_the_whitelist(what, id, await _name(id, context), context.bot.username, language)


async def _log(update: object, context: Context) -> None:
    log.error("An update failed", exc_info=context.error)
