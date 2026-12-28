"""The Telegram bot. It answers only the chats on its list, and never writes first."""

import contextlib
import logging
import random
import re
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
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

from adventopia import draw, plan, texts, trip
from adventopia.draw import Outing
from adventopia.google import Google
from adventopia.hikes import Hike, Hikes
from adventopia.metro import Metro
from adventopia.names import Names
from adventopia.outside import News, Outside
from adventopia.places import LINES, Places, Station
from adventopia.store import Store
from adventopia.texts import CHINESE, ENGLISH, SAYS
from adventopia.trip import Climb, Trip
from adventopia.when import TAIPEI, too_late

log = logging.getLogger(__name__)

COMMANDS = ("draw", "hike", "trip", "mrt", "plans", "lang", "start")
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
        app.add_handler(CommandHandler("plans", self._plans))
        app.add_handler(CommandHandler("lang", self._switch))
        app.add_handler(CommandHandler(["start", "help"], self._help))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._typed))
        # Each of these can end in a day that somebody chose. And it begins with "w:" if it's an answer to the question
        # for the day, which is then no longer needed, or with "v:" if it's from the list of plans, which stays.
        for tapped, pattern in (
            (self._draw, "d"),
            (self._hike, "(w:)?h"),
            (self._trip, "(w:)?t"),
            (self._choose, "m"),
            (self._menu, f"l(:({'|'.join(LINES)}))?"),
            (self._page, r"([wv]:)?o:\w+:\d+:\d+"),
            (self._nearest_hike, r"(w:)?h:\w+:\d+"),
            (self._nearest_trip, r"(w:)?t:\w+:\d+(:[\w+]+)?"),
            (self._this_hike, r"[wv]:i:\w+"),
            (self._this_climb, r"[wv]:j:\w+"),
            (self._this_trip, r"[wv]:s:\w+:[\w+]+"),
            (self._plans, "q"),
            (self._keep, r"k:[ijos]:[\w:+]+"),
            (self._cancel, r"z:[ijos]:[\w:+]+"),
            (self._undo, r"r:[ijos]:[\w:+]+"),
        ):
            app.add_handler(CallbackQueryHandler(tapped, pattern=f"^{pattern}{plan.DAY}$"))
        app.add_handler(CallbackQueryHandler(self._which_day, pattern=r"^p:"))
        app.add_handler(CallbackQueryHandler(self._calendar, pattern=r"^c:\d:"))
        app.add_handler(CallbackQueryHandler(self._nothing, pattern=r"^x$"))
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
        text, buttons = self._card(chat, station, _seed(), 0, language, _day(update))
        await message.reply_text(text, reply_markup=buttons)
        self.store.drew(chat, station.key)

    async def _choose(self, update: Update, context: Context) -> None:
        """The lines of the metro, to choose a station from; or the station that somebody named after the command."""
        if context.args:
            await self._named(update, " ".join(context.args))
            return
        message, language = await self._asked(update)
        text, buttons = _lines(language, _day(update))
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
        line, day = "".join(_tapped(update)), _day(update)
        await _edit(message, *(self._stations(line, language, day) if line else _lines(language, day)))

    async def _page(self, update: Update, context: Context) -> None:
        """The station that somebody chose, or its next places, in the same message."""
        message, language = await self._asked(update)
        (key, seed, number), day = _tapped(update), _day(update)
        if (station := self.places.stations.get(key)) is not None:  # or else it's gone since that message
            self._chosen(update, message, f"o:{key}:{seed}:{number}", day)
            card = self._card(message.chat.id, station, int(seed), int(number), language, day)
            await _in_place(update, message, *card)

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
        now, day = datetime.now(TAIPEI), _day(update)
        outing = draw.hike(self.hikes.hikes.values(), recent, now, news, chosen=day)
        if outing is None:
            await self._no_hike(message, news, language, "h", day)
        else:
            await self._send_drawn_hike(message, outing, language, day)
        await _answered(update)

    async def _this_hike(self, update: Update, context: Context) -> None:
        """The hike on the day that somebody chose for it, or why not."""
        message, language = await self._asked(update)
        [id], day = _tapped(update), _day(update) or _today()
        if (hike := self.hikes.hikes.get(id)) is None:
            return
        news, now = await self.outside.news(), datetime.now(TAIPEI)
        if (outing := draw.hike([hike], (), now, news, chosen=day)) is None:
            another = _button(SAYS[language]["again_hike"], plan.on("h", day))
            why = draw.why_not(hike, now, news, day)
            await self._not_that_day(update, message, f"i:{id}", day, why, language, another)
            return
        self._chosen(update, message, f"i:{id}", day)
        await self._send_drawn_hike(message, outing, language, day)
        await _answered(update)

    async def _send_drawn_hike(self, message: Message, outing: Outing, language: str, day: date | None) -> None:
        again = _button(SAYS[language]["again_hike"], plan.on("h", day))
        dates = self._dates(message.chat.id, f"i:{outing.hike.id}", day, language)
        await self._send_hike(message, outing.hike, texts.hike(outing, language), language, again, dates)

    async def _nearest_hike(self, update: Update, context: Context) -> None:
        """The nearest hike to the station that somebody chose, or the next nearest from a number on. After the farthest
        it begins again."""
        message, language = await self._asked(update)
        (key, number), day = _tapped(update), _day(update)
        if (station := self.places.stations.get(key)) is None:
            return
        news, now = await self.outside.news(), datetime.now(TAIPEI)
        near = _from(int(number), self.metro.nearest_hikes(station, self.hikes.hikes.values()))
        if (outing := draw.first_hike([hike for hike, _ in near], now, news, day)) is None:
            await self._no_hike(message, news, language, f"h:{key}:{number}", day)
        else:
            found = [hike for hike, _ in near].index(outing.hike)
            first, way = near[0][0], near[found][1]
            text = texts.hike(outing, language, way, (first, draw.why_not(first, now, news, day)) if found else None)
            this, next_ = (f"h:{key}:{(int(number) + found + more) % len(near)}" for more in (0, 1))
            further = _button(SAYS[language]["further_hike"], plan.on(next_, day))
            if not found:  # or else it isn't the one that somebody chose the day for
                self._chosen(update, message, f"i:{first.id}", day)
            dates = self._dates(message.chat.id, f"i:{outing.hike.id}", day, language, this)
            await self._send_hike(message, outing.hike, text, language, further, dates)
        await _answered(update)

    async def _no_hike(self, message: Message, news: News, language: str, retry: str, day: date | None) -> None:
        says, now = SAYS[language], datetime.now(TAIPEI)
        if draw.unread(news, now, day):
            text = says["no_forecast"]
        else:
            text = says["no_hike"] if day is None else texts.no_hike_then(day, now.date(), language)
        instead = [
            [_button(says["retry"], plan.on(retry, day)), _button(says["first"], plan.on("d", day))],
            [_plan(retry, language)],
        ]
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(instead))

    async def _send_hike(
        self,
        message: Message,
        hike: Hike,
        text: str,
        language: str,
        again: InlineKeyboardButton,
        dates: list[InlineKeyboardButton],
    ) -> None:
        """The hike under its map, or after it if the text is too long for that. If the map doesn't get through, such as
        in a group that forbids pictures, the text comes alone."""
        buttons = _hike_buttons(hike, language, again, dates)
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
        (message, language), day = await self._asked(update), _day(update)
        if random.random() >= trip.CLIMBS or not await self._climb(message, language, day):
            stations = draw.order(self.places.worth, self.store.recent(message.chat.id))
            if (found := await trip.trip(stations, datetime.now(TAIPEI), self.google, day)) is None:
                await _no_trip(message, language, "t", day)
            else:
                await self._send_drawn_trip(message, found, language, day)
        await _answered(update)

    async def _this_trip(self, update: Update, context: Context) -> None:
        """The half day with the same places on the day that somebody chose for it, or why not."""
        message, language = await self._asked(update)
        (key, ids), day = _tapped(update), _day(update) or _today()
        if (station := self.places.stations.get(key)) is None:
            return
        here = trip.only(station, ids.split("+"))
        if (found := await trip.trip([here], datetime.now(TAIPEI), self.google, day)) is None:
            another = _button(SAYS[language]["again_trip"], plan.on("t", day))
            await self._not_that_day(update, message, f"s:{key}:{ids}", day, "now", language, another)
            return
        self._chosen(update, message, f"s:{key}:{_sights(found)}", found.start.date())
        await self._send_drawn_trip(message, found, language, day)
        await _answered(update)

    async def _send_drawn_trip(self, message: Message, found: Trip, language: str, day: date | None) -> None:
        day = day and found.start.date()  # it can be too late for the chosen one
        again = _button(SAYS[language]["again_trip"], plan.on("t", day))
        dates = self._dates(message.chat.id, f"s:{found.station.key}:{_sights(found)}", day, language)
        await self._send_trip(message, found, texts.trip(found, language), language, again, dates)

    async def _nearest_trip(self, update: Update, context: Context) -> None:
        """Half a day at the station that somebody chose or at the nearest that has one, or from a number on at the next
        nearest. After the farthest it begins again. For another day, the first one keeps its places."""
        message, language = await self._asked(update)
        (key, number, *ids), day = _tapped(update), _day(update)
        if (station := self.places.stations.get(key)) is None:
            return
        near = _from(int(number), self.metro.nearest(station, filter(trip.has_one, self.places.stations.values())))
        stations = [one for one, _ in near]
        if ids:
            stations[0] = trip.only(stations[0], ids[0].split("+"))
        if (found := await trip.trip(stations, datetime.now(TAIPEI), self.google, day)) is None:
            await _no_trip(message, language, f"t:{key}:{(int(number) + 1) % len(near)}", day)
        else:
            place, day = stations.index(found.station), day and found.start.date()
            text = texts.trip(found, language, near[place][1], near[0][0] if place else None)
            this, next_ = (f"t:{key}:{(int(number) + place + more) % len(near)}" for more in (0, 1))
            further = _button(SAYS[language]["further_trip"], plan.on(next_, day))
            idea = f"s:{found.station.key}:{_sights(found)}"
            if not place:  # as for a hike
                self._chosen(update, message, idea, day)
            dates = self._dates(message.chat.id, idea, day, language, f"{this}:{_sights(found)}")
            await self._send_trip(message, found, text, language, further, dates)
        await _answered(update)

    async def _send_trip(
        self,
        message: Message,
        found: Trip,
        text: str,
        language: str,
        again: InlineKeyboardButton,
        dates: list[InlineKeyboardButton],
    ) -> None:
        eat = InlineKeyboardButton(SAYS[language]["food"], url=texts.food(found.station, language))
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup([[again, eat], dates]))
        self.store.drew(message.chat.id, found.station.key)

    async def _climb(self, message: Message, language: str, day: date | None) -> bool:
        """A half day with a hike, if one will do. Gives whether it did."""
        news, recent = await self.outside.news(), self.store.recent_hikes(message.chat.id)
        found = await trip.climb(self.hikes.hikes.values(), recent, datetime.now(TAIPEI), news, self.google, day)
        if found is not None:
            await self._send_climb(message, found, language, day)
        return found is not None

    async def _this_climb(self, update: Update, context: Context) -> None:
        """The half day with the same hike on the day that somebody chose for it, or why not."""
        message, language = await self._asked(update)
        [id], day = _tapped(update), _day(update) or _today()
        if (hike := self.hikes.hikes.get(id)) is None:
            return
        news, now = await self.outside.news(), datetime.now(TAIPEI)
        if (found := await trip.climb([hike], (), now, news, self.google, day)) is None:
            why, another = draw.why_not(hike, now, news, day, dry=True), plan.on("t", day)
            again = _button(SAYS[language]["again_trip"], another)
            await self._not_that_day(update, message, f"j:{id}", day, why, language, again)
            return
        self._chosen(update, message, f"j:{id}", found.outing.window.day)
        await self._send_climb(message, found, language, day)
        await _answered(update)

    async def _send_climb(self, message: Message, found: Climb, language: str, day: date | None) -> None:
        day, hike = day and found.outing.window.day, found.outing.hike
        again = _button(SAYS[language]["again_trip"], plan.on("t", day))
        dates = self._dates(message.chat.id, f"j:{hike.id}", day, language)
        await self._send_hike(message, hike, texts.climb(found, language), language, again, dates)

    async def _which_day(self, update: Update, context: Context) -> None:
        """Asks whether an idea is for today, or tomorrow if it's too late, or for another day."""
        message, language = await self._asked(update)
        idea = ":".join(_tapped(update))
        if (about := self._about(idea)) is None:
            return
        what, first = about
        choice = [
            [_button(texts.first_up(texts.the_day(first, _today(), language)), plan.on(f"w:{idea}", first))],
            [_button(SAYS[language]["other_day"], f"c:0:{idea}")],
        ]
        await message.reply_text(texts.which_day(what, language), reply_markup=InlineKeyboardMarkup(choice))

    async def _calendar(self, update: Update, context: Context) -> None:
        """The same question, with a page of the calendar."""
        message, language = await self._asked(update)
        page, *rest = _tapped(update)
        if (about := self._about(idea := ":".join(rest))) is not None:
            what, first = about
            days = InlineKeyboardMarkup(_days(idea, first, int(page), language))
            await _edit(message, texts.which_day(what, language), days)

    async def _not_that_day(
        self,
        update: Update,
        message: Message,
        idea: str,
        day: date,
        why: str,
        language: str,
        another: InlineKeyboardButton,
    ) -> None:
        """Why the idea won't do on the day that somebody chose, and the calendar again, or another idea for the day."""
        if (about := self._about(idea)) is not None and (what := about[0]) is not None:
            days = _days(idea, about[1], plan.page_of(day, about[1]), language)
            text = texts.not_that_day(what, day, _today(), why, language)
            await _in_place(update, message, text, InlineKeyboardMarkup([*days, [another]]))

    def _chosen(self, update: Update, message: Message, idea: str, day: date | None) -> None:
        """Puts the idea into the chat's plans, if somebody has just chosen the day for it."""
        if day is not None and _carried(update)[0].startswith("w:"):
            self.store.plan(message.chat.id, idea, day)

    def _dates(
        self, chat: int, idea: str, day: date | None, language: str, ask: str = ""
    ) -> list[InlineKeyboardButton]:
        """The buttons for the day of an idea: 📅 asks for one, and carries `ask` if that's not the idea itself. Once it
        has a day, 📌 puts it into the chat's plans, or shows them if it's there."""
        says, ask = SAYS[language], ask or idea
        if day is None:
            return [_plan(ask, language)]
        planned = any(plan.same(idea, one) and then == day for one, then in self.store.plans(chat, _today()))
        keep = _button(says["planned"], "q") if planned else _button(says["keep"], plan.on(f"k:{idea}", day))
        return [keep, _button(says["move"], f"p:{ask}")]

    async def _plans(self, update: Update, context: Context) -> None:
        """What the chat plans, with a button to look at each again, and one to cancel it."""
        message, language = await self._asked(update)
        text, buttons = self._list(message.chat.id, language)
        await message.reply_text(text, reply_markup=buttons)

    async def _keep(self, update: Update, context: Context) -> None:
        """Puts an idea that chance found for a day into the chat's plans."""
        message, language = self._heard(update)
        says, day, query = SAYS[language], _day(update), update.callback_query
        assert query is not None
        if day is None:
            await query.answer(says["over"])
            return
        self.store.plan(message.chat.id, ":".join(_tapped(update)), day)
        await query.answer(says["kept"])
        if message.reply_markup is not None:  # on an old message Telegram doesn't say what there is
            rows = [
                [_button(says["planned"], "q") if one.callback_data == query.data else one for one in row]
                for row in message.reply_markup.inline_keyboard
            ]
            with _twice():
                await message.edit_reply_markup(InlineKeyboardMarkup(rows))

    async def _cancel(self, update: Update, context: Context) -> None:
        """Takes a plan out of the list, in the same message, with a button to undo it."""
        message, language = await self._asked(update)
        idea, day = ":".join(_tapped(update)), _carried(update)[1]
        assert day is not None  # each plan has one
        gone = self.store.cancel(message.chat.id, idea, day)
        await _edit(message, *self._list(message.chat.id, language, (idea, day) if gone else None))

    async def _undo(self, update: Update, context: Context) -> None:
        message, language = await self._asked(update)
        if (day := _day(update)) is not None:
            self.store.plan(message.chat.id, ":".join(_tapped(update)), day)
        await _edit(message, *self._list(message.chat.id, language))

    def _list(
        self, chat: int, language: str, cancelled: tuple[str, date] | None = None
    ) -> tuple[str, InlineKeyboardMarkup]:
        """The chat's plans, after somebody `cancelled` one or not. Without any, it offers to find an idea."""
        says, today = SAYS[language], _today()
        plans = [(idea, day, self._what(*idea.split(":"))) for idea, day in self.store.plans(chat, today)]
        shown, rows = plans[: plan.SHOWN], []
        for idea, day, what in shown:
            row = [_button(says["cancel"], plan.on(f"z:{idea}", day))]
            if what is not None:
                row.insert(0, _button(texts.on_a_plan(idea, what, language), plan.on(f"v:{idea}", day)))
            rows.append(row)
        without = None
        if cancelled is not None:
            idea, day = cancelled
            without = (idea, day, self._what(*idea.split(":")))
            rows.append([_button(says["undo"], plan.on(f"r:{idea}", day))])
        if not plans:
            rows += [
                [_button(says[name], data)] for name, data in (("first", "d"), ("first_hike", "h"), ("first_trip", "t"))
            ]
        return texts.plans(shown, len(plans) - len(shown), without, today, language), InlineKeyboardMarkup(rows)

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
        says = SAYS[language]
        first = [
            [_button(says["first"], "d"), _button(says["first_hike"], "h")],
            [_button(says["first_trip"], "t"), _button(says["choose"], "m")],
            [_button(says["see_plans"], "q")],
        ]
        text = texts.about(self.places, self.hikes, language)
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(first))

    def _card(
        self, chat: int, station: Station, seed: int, number: int, language: str, day: date | None = None
    ) -> tuple[str, InlineKeyboardMarkup]:
        """A page of the station's places, and its buttons, which hold all that the next tap needs, and the day."""
        says, key, pages = SAYS[language], station.key, draw.pages(station)
        here = [
            _button(says["trip_here" if trip.has_one(station) else "nearest_trip"], plan.on(f"t:{key}:0", day)),
            _button(says["hike_here" if key in self.hikes.stations else "nearest_hike"], plan.on(f"h:{key}:0", day)),
        ]
        see = [InlineKeyboardButton(says["food"], url=texts.food(station, language))]
        if pages > 1:
            see.insert(0, _button(says["others"], plan.on(f"o:{key}:{seed}:{(number + 1) % pages}", day)))
        another = [_button(says["again"], plan.on("d", day)), _button(says["choose"], plan.on("m", day))]
        when = texts.the_day(day, _today(), language) if day else ""
        text = texts.station(station, draw.page(station, seed, number), language, when)
        dates = self._dates(chat, f"o:{key}:{seed}:{number}", day, language)
        return text, InlineKeyboardMarkup([here, see, another, dates])

    def _stations(self, line: str, language: str, day: date | None) -> tuple[str, InlineKeyboardMarkup]:
        """Those of a line, in their order."""
        back = _button(SAYS[language]["other_lines"], plan.on("l", day))
        return texts.stations(line, language), self._to_choose(self.metro.lines[line], back, language, day)

    def _to_choose(
        self, stations: list[Station], other: InlineKeyboardButton, language: str, day: date | None = None
    ) -> InlineKeyboardMarkup:
        """A button for each, which also says whether there is a hike, and another one below."""
        seed, hikes = _seed(), self.hikes.stations
        buttons = [
            _button(texts.on_a_button(one, one.key in hikes, language), plan.on(f"o:{one.key}:{seed}:0", day))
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
        return message, self.store.language(person.id) or texts.language(person.language_code)

    async def _close(self, app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        await self.outside.close()
        if self.google is not None:
            await self.google.close()


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _rows(buttons: list[InlineKeyboardButton], wide: int) -> list[tuple[InlineKeyboardButton, ...]]:
    return list(batched(buttons, wide, strict=False))


def _plan(idea: str, language: str) -> InlineKeyboardButton:
    """Asks for the day of an idea, which is what a button for it carries."""
    return _button(SAYS[language]["plan"], f"p:{idea}")


def _days(idea: str, first: date, page: int, language: str) -> list[list[InlineKeyboardButton]]:
    """A page of the calendar, from the first day on that will do, with the year and the month above its days."""
    says, page = SAYS[language], min(page, plan.PAGES - 1)
    rows: list[list[InlineKeyboardButton]] = []
    for month, weeks in plan.months(first, page).items():
        rows.append([_button(texts.month(month, language), "x")])
        if len(rows) == 1:
            rows.append([_button(name, "x") for name in texts.weekdays(language)])
        for week in weeks:
            rows.append(
                [_button(f"{day.day}", plan.on(f"w:{idea}", day)) if day else _button("·", "x") for day in week]
            )
    turn = [("earlier", page - 1), ("later_days", page + 1)]
    rows.append([_button(says[where], f"c:{to}:{idea}") for where, to in turn if 0 <= to < plan.PAGES])
    return rows


def _sights(found: Trip) -> str:
    """The places of a half day, as a button carries them. The message has them by when they close, which is another
    order on another day; here the same places are always the same."""
    return "+".join(sorted(place.id for place, _, _ in found.sights))


def _carried(update: Update) -> tuple[str, date | None]:
    """What the button carries, and its day. A command carries nothing."""
    query = update.callback_query
    return plan.split(query.data) if query is not None and query.data is not None else ("", None)


def _tapped(update: Update) -> list[str]:
    """What the button carries after its first letter."""
    return re.sub("^[wv]:", "", _carried(update)[0]).split(":")[1:]


def _day(update: Update) -> date | None:
    """The day that somebody chose. Once it's over, the button is as good as one without a day."""
    day = _carried(update)[1]
    return day if day is not None and day >= _today() else None


def _today() -> date:
    return datetime.now(TAIPEI).date()


async def _answered(update: Update) -> None:
    """Takes the question for the day away, if that is what was tapped: the idea for that day is there now."""
    if _carried(update)[0].startswith("w:") and update.effective_message is not None:
        with contextlib.suppress(BadRequest):  # it was tapped twice
            await update.effective_message.delete()


def _seed() -> int:
    """For the order of a station's places."""
    return random.randrange(10**6)


def _from[T](number: int, near: list[T]) -> list[T]:
    """The same, beginning at that number."""
    number %= len(near)
    return near[number:] + near[:number]


async def _edit(message: Message, text: str, buttons: InlineKeyboardMarkup) -> None:
    with _twice():
        await message.edit_text(text, reply_markup=buttons)


async def _in_place(update: Update, message: Message, text: str, buttons: InlineKeyboardMarkup) -> None:
    """In the message that was tapped. But the list of plans stays, and gets an answer below it."""
    if _carried(update)[0].startswith("v:"):
        await message.reply_text(text, reply_markup=buttons)
    else:
        await _edit(message, text, buttons)


@contextlib.contextmanager
def _twice() -> Iterator[None]:
    """Whoever taps twice asks for the same change again, which Telegram refuses."""
    try:
        yield
    except BadRequest as error:
        if "not modified" not in str(error):
            raise


async def _no_trip(message: Message, language: str, retry: str, day: date | None) -> None:
    says = SAYS[language]
    instead = [
        [_button(says["retry_trip"], plan.on(retry, day)), _button(says["first_hike"], plan.on("h", day))],
        [_plan(retry, language)],
    ]
    await message.reply_text(says["no_trip"], reply_markup=InlineKeyboardMarkup(instead))


def _lines(language: str, day: date | None = None) -> tuple[str, InlineKeyboardMarkup]:
    """The lines of the metro."""
    buttons = [_button(texts.sign(line, language), plan.on(f"l:{line}", day)) for line in LINES]
    return SAYS[language]["lines"], InlineKeyboardMarkup(_rows(buttons, 2))


def _hike_buttons(
    hike: Hike, language: str, again: InlineKeyboardButton, dates: list[InlineKeyboardButton]
) -> InlineKeyboardMarkup:
    says = SAYS[language]
    route = InlineKeyboardButton(says["route"], url=texts.route(hike))
    there = InlineKeyboardButton(says["there"], url=texts.way_there(hike))
    return InlineKeyboardMarkup(
        [[again, route], [there, *dates]] if len(dates) == 1 else [[again, route], [there], dates]
    )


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
