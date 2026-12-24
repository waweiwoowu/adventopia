import sqlite3
from pathlib import Path

from random_taiwalk.draw import REMEMBERED
from random_taiwalk.store import Store


def test_each_chat_has_its_own_last_stations(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    for number in range(REMEMBERED + 5):
        store.drew(-100, f"R{number}")
    store.drew(7, "BL01")
    assert store.recent(-100) == [f"R{number}" for number in reversed(range(5, REMEMBERED + 5))]
    assert store.recent(7) == ["BL01"]
    assert store.recent(8) == []


def test_it_remembers_after_a_restart(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.drew(7, "BL01")
    store.speaks(7, "en")
    store.speaks(7, "zh")
    store.close()
    store = Store(tmp_path / "db")
    assert (store.recent(7), store.language(7), store.language(8)) == (["BL01"], "zh", None)


def test_it_keeps_nothing_else(tmp_path: Path) -> None:
    Store(tmp_path / "db").close()
    db = sqlite3.connect(tmp_path / "db")
    columns = {
        table: [column[1] for column in db.execute(f"PRAGMA table_info({table})")]
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert columns == {"drawn": ["number", "chat", "station"], "person": ["id", "language"]}
