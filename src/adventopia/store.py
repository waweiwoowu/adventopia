"""What the bot remembers, in one SQLite file: each chat's last stations and hikes, what isn't for that chat, and each
person's language. Nothing else of anybody: no names, no messages, not where anybody is, and not who said that something
isn't for them. It also has Telegram's name for each hike's map that Telegram got, and how many questions Google got on
each day."""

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
CREATE TABLE IF NOT EXISTS excluded (chat INTEGER, kind TEXT, idea TEXT, PRIMARY KEY (chat, kind, idea)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS person (id INTEGER PRIMARY KEY, language TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS picture (hash TEXT PRIMARY KEY, file TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS asked (day TEXT PRIMARY KEY, times INTEGER NOT NULL) WITHOUT ROWID;
"""
MONTH = timedelta(days=32)  # one more than the longest, since Google's begins at midnight in California
STATION, PLACE, HIKE = "s", "p", "h"  # the kinds of ideas that a chat can exclude, as its buttons carry them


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

    def excluded(self, chat: int, kind: str) -> frozenset[str]:
        """The stations, places or hikes that aren't for this chat."""
        rows = self._db.execute("SELECT idea FROM excluded WHERE chat = ? AND kind = ?", (chat, kind))
        return frozenset(idea for (idea,) in rows)

    def exclude(self, chat: int, kind: str, idea: str) -> None:
        with self._db:
            self._db.execute("INSERT OR IGNORE INTO excluded (chat, kind, idea) VALUES (?, ?, ?)", (chat, kind, idea))

    def include(self, chat: int, kind: str, idea: str) -> None:
        """Takes that back."""
        with self._db:
            self._db.execute("DELETE FROM excluded WHERE chat = ? AND kind = ? AND idea = ?", (chat, kind, idea))

    def _last(self, table: str, column: str, chat: int) -> list[str]:
        rows = self._db.execute(f"SELECT {column} FROM {table} WHERE chat = ? ORDER BY number DESC", (chat,))
        return [idea for (idea,) in rows]

    def _add(self, table: str, column: str, chat: int, idea: str, keep: int) -> None:
        """Remembers it, and forgets the chat's older ones."""
        with self._db:
            self._db.execute(f"INSERT INTO {table} (chat, {column}) VALUES (?, ?)", (chat, idea))
            self._db.execute(
                f"DELETE FROM {table} WHERE chat = ?1 AND number NOT IN "
                f"(SELECT number FROM {table} WHERE chat = ?1 ORDER BY number DESC LIMIT ?2)",
                (chat, keep),
            )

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
