import sqlite3
from pathlib import Path

from random_taiwalk.draw import HIKES_REMEMBERED, REMEMBERED
from random_taiwalk.store import Store


def test_each_chat_has_its_own_last_stations(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    for number in range(REMEMBERED + 5):
        store.drew(-100, f"R{number}")
    store.drew(7, "BL01")
    assert store.recent(-100) == [f"R{number}" for number in reversed(range(5, REMEMBERED + 5))]
    assert store.recent(7) == ["BL01"]
    assert store.recent(8) == []


def test_and_its_own_last_hikes(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    for number in range(HIKES_REMEMBERED + 5):
        store.drew_hike(-100, f"hike{number}")
    store.drew_hike(7, "maokong")
    assert store.recent_hikes(-100) == [f"hike{number}" for number in reversed(range(5, HIKES_REMEMBERED + 5))]
    assert (store.recent_hikes(7), store.recent_hikes(8), store.recent(-100)) == (["maokong"], [], [])


def test_a_database_from_before_the_hikes_still_works(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "db")
    db.executescript(
        "CREATE TABLE drawn (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, station TEXT NOT NULL);"
        "CREATE TABLE person (id INTEGER PRIMARY KEY, language TEXT NOT NULL);"
        "INSERT INTO drawn (chat, station) VALUES (7, 'BL01');"
    )
    db.close()
    store = Store(tmp_path / "db")
    store.drew_hike(7, "maokong")
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])


def test_it_remembers_after_a_restart(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.drew(7, "BL01")
    store.drew_hike(7, "maokong")
    store.speaks(7, "en")
    store.speaks(7, "zh")
    store.close()
    store = Store(tmp_path / "db")
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])
    assert (store.language(7), store.language(8)) == ("zh", None)


def test_it_keeps_nothing_else(tmp_path: Path) -> None:
    Store(tmp_path / "db").close()
    db = sqlite3.connect(tmp_path / "db")
    columns = {
        table: [column[1] for column in db.execute(f"PRAGMA table_info({table})")]
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    ideas = {"drawn": ["number", "chat", "station"], "hiked": ["number", "chat", "hike"]}
    assert columns == {**ideas, "person": ["id", "language"]}
