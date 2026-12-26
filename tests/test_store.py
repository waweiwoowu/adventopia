import sqlite3
from datetime import date, timedelta
from pathlib import Path

from adventopia.draw import HIKES_REMEMBERED, REMEMBERED
from adventopia.store import HIKE, PLACE, STATION, Store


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
    store.exclude(7, STATION, "BL01")
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])
    assert store.excluded(7, STATION) == {"BL01"}


def test_what_a_chat_excludes_is_only_its_own_until_it_takes_it_back(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    for _ in range(2):  # two people tap at once
        store.exclude(-100, PLACE, "Q1")
    store.exclude(-100, PLACE, "Q2")
    store.exclude(-100, STATION, "Q1")
    assert store.excluded(-100, PLACE) == {"Q1", "Q2"} and store.excluded(-100, STATION) == {"Q1"}
    assert store.excluded(-100, HIKE) == store.excluded(7, PLACE) == frozenset()
    store.include(-100, PLACE, "Q1")
    store.include(-100, PLACE, "Q1")
    assert store.excluded(-100, PLACE) == {"Q2"} and store.excluded(-100, STATION) == {"Q1"}


def test_it_remembers_after_a_restart(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.drew(7, "BL01")
    store.drew_hike(7, "maokong")
    store.exclude(7, HIKE, "hushan")
    store.speaks(7, "en")
    store.speaks(7, "zh")
    store.sent(b"a map", "file-1")
    store.sent(b"a map", "file-2")  # Telegram had lost the first
    store.close()
    store = Store(tmp_path / "db")
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])
    assert store.excluded(7, HIKE) == {"hushan"}
    assert (store.language(7), store.language(8)) == ("zh", None)
    assert (store.file(b"a map"), store.file(b"the map, drawn again")) == ("file-2", None)


def test_google_gets_no_more_questions_in_a_month_than_are_free(tmp_path: Path) -> None:
    store, day = Store(tmp_path / "db"), date(2027, 1, 1)
    assert [store.may_ask(day, 3) for _ in range(2)] == [True, True]
    store.close()
    store = Store(tmp_path / "db")  # a restart doesn't make it forget
    assert [store.may_ask(day + timedelta(days=9), 3) for _ in range(3)] == [True, False, False]
    assert not store.may_ask(date(2027, 2, 1), 3)  # which is still January in California
    assert [store.may_ask(date(2027, 2, 2), 3) for _ in range(3)] == [True, True, False]


def test_it_keeps_nothing_else(tmp_path: Path) -> None:
    Store(tmp_path / "db").close()
    db = sqlite3.connect(tmp_path / "db")
    columns = {
        table: [column[1] for column in db.execute(f"PRAGMA table_info({table})")]
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    ideas = {"drawn": ["number", "chat", "station"], "hiked": ["number", "chat", "hike"]}
    others = {"picture": ["hash", "file"], "asked": ["day", "times"]}
    assert columns == {**ideas, **others, "excluded": ["chat", "kind", "idea"], "person": ["id", "language"]}
