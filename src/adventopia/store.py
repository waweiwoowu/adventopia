"""What the bot remembers, in one SQLite file: each chat's last stations and hikes, its plans until their day is over,
and each person's language. Nothing else of anybody: no names, no messages, and not where anybody is. It also has
Telegram's name for each hike's map that Telegram got, and how many questions Google got on each day.

A file from before 27 December 2026 also has the table `excluded`, with what a chat had said isn't for it. Nothing reads
that any more."""

import sqlite3
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

from adventopia.draw import HIKES_REMEMBERED, REMEMBERED

TABLES = """
CREATE TABLE IF NOT EXISTS drawn (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, station TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS drawn_chat ON drawn (chat, number);
CREATE TABLE IF NOT EXISTS hiked (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, hike TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS hiked_chat ON hiked (chat, number);
CREATE TABLE IF NOT EXISTS planned (chat INTEGER NOT NULL, thing TEXT NOT NULL, idea TEXT NOT NULL, day TEXT NOT NULL,
    PRIMARY KEY (chat, thing)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS person (id INTEGER PRIMARY KEY, language TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS picture (hash TEXT PRIMARY KEY, file TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS asked (day TEXT PRIMARY KEY, times INTEGER NOT NULL) WITHOUT ROWID;
"""
MONTH = timedelta(days=32)  # one more than the longest, since Google's begins at midnight in California


class Store:
    def __init__(self, path: Path) -> None:
        self._db = sqlite3.connect(path)
        self._db.executescript(TABLES)

    def close(self) -> None:
        self._db.close()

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

    def plan(self, chat: int, idea: str, day: date) -> None:
        """Remembers what the chat plans for the day, as a button carries it: plan.py says how. The same hike or station
        is planned only once, so another day moves it."""
        with self._db:
            row = (chat, _thing(idea), idea, f"{day}")
            self._db.execute("INSERT OR REPLACE INTO planned (chat, thing, idea, day) VALUES (?, ?, ?, ?)", row)

    def cancel(self, chat: int, idea: str, day: date) -> bool:
        """Forgets the plan, unless it's for another day by now. Gives whether the chat has no plan for that hike or
        station any more."""
        with self._db:
            this = (chat, _thing(idea))
            self._db.execute("DELETE FROM planned WHERE chat = ? AND thing = ? AND day = ?", (*this, f"{day}"))
            return self._db.execute("SELECT 1 FROM planned WHERE chat = ? AND thing = ?", this).fetchone() is None

    def plans(self, chat: int, today: date) -> list[tuple[str, date]]:
        """The chat's, the soonest first. Those whose day is over are forgotten."""
        with self._db:
            self._db.execute("DELETE FROM planned WHERE day < ?", (f"{today}",))
        rows = self._db.execute("SELECT idea, day FROM planned WHERE chat = ? ORDER BY day, thing", (chat,))
        return [(idea, date.fromisoformat(day)) for idea, day in rows]

    def language(self, person: int) -> str | None:
        """The one they chose."""
        row = self._db.execute("SELECT language FROM person WHERE id = ?", (person,)).fetchone()
        return row[0] if row else None

    def speaks(self, person: int, language: str) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO person (id, language) VALUES (?, ?)", (person, language))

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


def _thing(idea: str) -> str:
    """The hike or the station in it."""
    return idea.split(":")[1]
