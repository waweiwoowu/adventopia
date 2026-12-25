"""What the bot remembers, in one SQLite file: each chat's last stations and hikes, and each person's language. Nothing
else: no names, no messages, and not where anybody is."""

import sqlite3
from pathlib import Path

from random_taiwalk.draw import HIKES_REMEMBERED, REMEMBERED

TABLES = """
CREATE TABLE IF NOT EXISTS drawn (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, station TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS drawn_chat ON drawn (chat, number);
CREATE TABLE IF NOT EXISTS hiked (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, hike TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS hiked_chat ON hiked (chat, number);
CREATE TABLE IF NOT EXISTS person (id INTEGER PRIMARY KEY, language TEXT NOT NULL);
"""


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
