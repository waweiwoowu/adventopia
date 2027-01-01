"""What the bot remembers, in one SQLite file: each chat's last stations and hikes, its plans, those of them that it has
done, the number of the message that last listed the plans, and each person's language; and the whitelist, with the ids
of the people and groups that may use the bot, and who of them may ask Google. Nothing else of anybody: no names, not
who planned or went, no messages, and not where anybody is. It also has Telegram's name for each hike's map that
Telegram got, and how many questions Google got on each day.

A file from before 27 December 2026 also has the table `excluded`, with what a chat had said isn't for it. Nothing reads
that any more."""

import sqlite3
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

from adventopia import backup
from adventopia.draw import HIKES_REMEMBERED, REMEMBERED
from adventopia.plan import WAITS, same_place

TABLES = """
CREATE TABLE IF NOT EXISTS drawn (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, station TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS drawn_chat ON drawn (chat, number);
CREATE TABLE IF NOT EXISTS hiked (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, hike TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS hiked_chat ON hiked (chat, number);
CREATE TABLE IF NOT EXISTS plans (number INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL, idea TEXT NOT NULL,
    day TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS plans_chat ON plans (chat, day);
CREATE TABLE IF NOT EXISTS done (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, idea TEXT NOT NULL,
    day TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS done_chat ON done (chat, day);
CREATE TABLE IF NOT EXISTS listed (chat INTEGER PRIMARY KEY, message INTEGER NOT NULL, language TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS person (id INTEGER PRIMARY KEY, language TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS whitelist (number INTEGER PRIMARY KEY, id INTEGER NOT NULL UNIQUE, google INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS picture (hash TEXT PRIMARY KEY, file TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS asked (day TEXT PRIMARY KEY, times INTEGER NOT NULL) WITHOUT ROWID;
"""
MONTH = timedelta(days=32)  # one more than the longest, since Google's begins at midnight in California


class Store:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._db = sqlite3.connect(path)
        self._db.executescript(TABLES)

    def close(self) -> None:
        self._db.close()

    def back_up(self, today: date) -> Path | None:
        """Makes the day's copy of it all: backup.py says how. None if there is one already."""
        return backup.back_up(self._path, today)

    def recent(self, chat: int) -> list[str]:
        """The keys of the chat's last stations, the newest first."""
        return self._last("drawn", "station", chat)

    def drew(self, chat: int, station: str) -> None:
        self._add("drawn", "station", chat, station, REMEMBERED)

    def recent_hikes(self, chat: int) -> list[str]:
        """The ids of the chat's last hikes, the newest first."""
        return self._last("hiked", "hike", chat)

    def drew_hike(self, chat: int, hike: str) -> None:
        self._add("hiked", "hike", chat, hike, HIKES_REMEMBERED)

    def _last(self, table: str, column: str, chat: int) -> list[str]:
        rows = self._db.execute(f"SELECT {column} FROM {table} WHERE chat = ? ORDER BY number DESC", (chat,))
        return [idea for (idea,) in rows]

    def _add(self, table: str, column: str, chat: int, idea: str, keep: int) -> None:
        """Remembers it, once, though it may come again for another day. Forgets the chat's older ones."""
        with self._db:
            self._db.execute(f"DELETE FROM {table} WHERE chat = ? AND {column} = ?", (chat, idea))
            self._db.execute(f"INSERT INTO {table} (chat, {column}) VALUES (?, ?)", (chat, idea))
            self._db.execute(
                f"DELETE FROM {table} WHERE chat = ?1 AND number NOT IN "
                f"(SELECT number FROM {table} WHERE chat = ?1 ORDER BY number DESC LIMIT ?2)",
                (chat, keep),
            )

    def plan(self, chat: int, idea: str, day: date, number: int | None = None) -> int:
        """Remembers what the chat plans for the day, as a button carries it: plan.py says how. Gives its number, which
        no other plan ever gets, so an old button can't mean another one. On one day, the same hike or station is
        planned only once: half a day there takes the place of the station."""
        if (there := self._twin(chat, idea, day)) is not None:
            return self.change(chat, there, idea, day)
        with self._db:
            row = (number, chat, idea, f"{day}")
            made = self._db.execute("INSERT INTO plans (number, chat, idea, day) VALUES (?, ?, ?, ?)", row).lastrowid
        assert made is not None  # it's a new row
        return made

    def change(self, chat: int, number: int, idea: str, day: date) -> int:
        """Puts another idea or day in the place of a plan. If the chat has that already, only one stays. If the plan is
        cancelled by now, it's a new one."""
        there = self._twin(chat, idea, day)
        if there is not None and there != number:
            self.cancel(chat, number)
            number = there
        with self._db:
            row = (idea, f"{day}", chat, number)
            changed = self._db.execute("UPDATE plans SET idea = ?, day = ? WHERE chat = ? AND number = ?", row).rowcount
        return number if changed else self.plan(chat, idea, day)

    def cancel(self, chat: int, number: int) -> None:
        with self._db:
            self._db.execute("DELETE FROM plans WHERE chat = ? AND number = ?", (chat, number))

    def plans(self, chat: int, today: date) -> dict[int, tuple[str, date]]:
        """The chat's by their numbers, the soonest first. Those whose day is over wait a while for somebody to say
        whether they went, and then they are forgotten."""
        with self._db:
            self._db.execute("DELETE FROM plans WHERE day < ?", (f"{today - timedelta(days=WAITS)}",))
        rows = self._db.execute("SELECT number, idea, day FROM plans WHERE chat = ? ORDER BY day, number", (chat,))
        return {number: (idea, date.fromisoformat(day)) for number, idea, day in rows}

    def went(self, chat: int, number: int) -> None:
        """The chat has done what it had planned. From then on it isn't a plan any more, and it's kept for good."""
        with self._db:
            its = (chat, number)
            self._db.execute(
                "INSERT OR REPLACE INTO done (number, chat, idea, day) "
                "SELECT number, chat, idea, day FROM plans WHERE chat = ? AND number = ?",
                its,
            )
            self._db.execute("DELETE FROM plans WHERE chat = ? AND number = ?", its)

    def done(self, chat: int) -> dict[int, tuple[str, date]]:
        """What the chat has done, by the numbers that the plans had, the newest first."""
        rows = self._db.execute(
            "SELECT number, idea, day FROM done WHERE chat = ? ORDER BY day DESC, number DESC", (chat,)
        )
        return {number: (idea, date.fromisoformat(day)) for number, idea, day in rows}

    def bring_back(self, chat: int, idea: str, day: date, number: int) -> None:
        """Makes it a plan again, whether it was cancelled or done."""
        with self._db:
            self._db.execute("DELETE FROM done WHERE chat = ? AND number = ?", (chat, number))
        self.plan(chat, idea, day, number)

    def _twin(self, chat: int, idea: str, day: date) -> int | None:
        """The number of the plan for the same hike or station on the same day."""
        rows = self._db.execute("SELECT number, idea FROM plans WHERE chat = ? AND day = ?", (chat, f"{day}"))
        return next((number for number, other in rows.fetchall() if same_place(idea, other)), None)

    def listed(self, chat: int, message: int, language: str) -> None:
        """Remembers the last message with the chat's plans, which then changes with them."""
        with self._db:
            row = (chat, message, language)
            self._db.execute("INSERT OR REPLACE INTO listed (chat, message, language) VALUES (?, ?, ?)", row)

    def last_list(self, chat: int) -> tuple[int, str] | None:
        """Its number, and its language."""
        row = self._db.execute("SELECT message, language FROM listed WHERE chat = ?", (chat,)).fetchone()
        return (row[0], row[1]) if row else None

    def language(self, person: int) -> str | None:
        """The one they chose."""
        row = self._db.execute("SELECT language FROM person WHERE id = ?", (person,)).fetchone()
        return row[0] if row else None

    def speaks(self, person: int, language: str) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO person (id, language) VALUES (?, ?)", (person, language))

    def whitelist(self) -> dict[int, bool]:
        """The people and groups that may use the bot besides its owner, by their ids, in the order in which they came.
        With whether they may ask Google, which only people can."""
        rows = self._db.execute("SELECT id, google FROM whitelist ORDER BY number")
        return {id: bool(google) for id, google in rows}

    def let_in(self, id: int) -> bool:
        """Puts them on the whitelist, at first without Google. Gives whether that is new."""
        with self._db:
            return self._db.execute("INSERT OR IGNORE INTO whitelist (id, google) VALUES (?, 0)", (id,)).rowcount > 0

    def take_off(self, id: int) -> bool:
        """The opposite. What they had planned and done stays, for when they come back."""
        with self._db:
            return self._db.execute("DELETE FROM whitelist WHERE id = ?", (id,)).rowcount > 0

    def lets_google(self, person: int, may: bool) -> None:
        with self._db:
            self._db.execute("UPDATE whitelist SET google = ? WHERE id = ?", (may, person))

    def file(self, picture: bytes) -> str | None:
        """Telegram's name for the picture, if it got it before. A map that is drawn again is another picture."""
        row = self._db.execute("SELECT file FROM picture WHERE hash = ?", (sha256(picture).hexdigest(),)).fetchone()
        return row[0] if row else None

    def sent(self, picture: bytes, file: str) -> None:
        with self._db:
            row = (sha256(picture).hexdigest(), file)
            self._db.execute("INSERT OR REPLACE INTO picture (hash, file) VALUES (?, ?)", row)

    def may_ask(self, today: date, free: int) -> bool:
        """Whether Google may get one more question, and counts it: at most `free` of them in any month."""
        with self._db:
            self._db.execute("DELETE FROM asked WHERE day <= ?", (f"{today - MONTH}",))
            (times,) = self._db.execute("SELECT COALESCE(SUM(times), 0) FROM asked").fetchone()
            if times >= free:
                return False
            self._db.execute(
                "INSERT INTO asked (day, times) VALUES (?, 1) ON CONFLICT (day) DO UPDATE SET times = times + 1",
                (f"{today}",),
            )
        return True
