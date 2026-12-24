"""What the bot remembers, in one SQLite file: each chat's last stations and each person's language. Nothing else: no
names, no messages, and not where anybody is."""

import sqlite3
from pathlib import Path

from random_taiwalk.draw import REMEMBERED

TABLES = """
CREATE TABLE IF NOT EXISTS drawn (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, station TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS drawn_chat ON drawn (chat, number);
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
        rows = self._db.execute("SELECT station FROM drawn WHERE chat = ? ORDER BY number DESC", (chat,))
        return [station for (station,) in rows]

    def drew(self, chat: int, station: str) -> None:
        """Remembers the station, and forgets the chat's older ones."""
        with self._db:
            self._db.execute("INSERT INTO drawn (chat, station) VALUES (?, ?)", (chat, station))
            self._db.execute(
                "DELETE FROM drawn WHERE chat = ?1 AND number NOT IN "
                "(SELECT number FROM drawn WHERE chat = ?1 ORDER BY number DESC LIMIT ?2)",
                (chat, REMEMBERED),
            )

    def language(self, person: int) -> str | None:
        """The one they chose."""
        row = self._db.execute("SELECT language FROM person WHERE id = ?", (person,)).fetchone()
        return row[0] if row else None

    def speaks(self, person: int, language: str) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO person (id, language) VALUES (?, ?)", (person, language))
