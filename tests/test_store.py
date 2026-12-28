import sqlite3
from datetime import date, timedelta
from pathlib import Path

from adventopia.draw import HIKES_REMEMBERED, REMEMBERED
from adventopia.store import Store

NEW_YEAR = date(2027, 1, 1)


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


def test_what_comes_again_for_another_day_counts_once(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    for hike in ("hushan", "maokong", "hushan", "hushan"):
        store.drew_hike(7, hike)
    store.drew_hike(8, "maokong")
    assert (store.recent_hikes(7), store.recent_hikes(8)) == (["hushan", "maokong"], ["maokong"])


def test_each_chat_has_its_own_plans_by_day(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.plan(7, "i:hushan", NEW_YEAR + timedelta(days=9))
    store.plan(7, "o:R28:7:0", NEW_YEAR)
    store.plan(-100, "j:hushan", NEW_YEAR)
    assert store.plans(7, NEW_YEAR) == [("o:R28:7:0", NEW_YEAR), ("i:hushan", NEW_YEAR + timedelta(days=9))]
    assert (store.plans(-100, NEW_YEAR), store.plans(8, NEW_YEAR)) == ([("j:hushan", NEW_YEAR)], [])
    store.close()
    assert len(Store(tmp_path / "db").plans(7, NEW_YEAR)) == 2  # also after a restart


def test_another_day_moves_a_plan_and_the_same_hike_or_station_has_only_one(tmp_path: Path) -> None:
    store, later = Store(tmp_path / "db"), NEW_YEAR + timedelta(days=9)
    for idea, day in (("i:hushan", NEW_YEAR), ("i:hushan", later), ("o:R28:7:0", NEW_YEAR), ("s:R28:Q1+Q2", NEW_YEAR)):
        store.plan(7, idea, day)
    assert store.plans(7, NEW_YEAR) == [("s:R28:Q1+Q2", NEW_YEAR), ("i:hushan", later)]


def test_a_plan_can_be_cancelled_but_not_by_a_list_that_is_older_than_its_day(tmp_path: Path) -> None:
    store, later = Store(tmp_path / "db"), NEW_YEAR + timedelta(days=9)
    for chat in (7, 8):
        store.plan(chat, "i:hushan", later)
    assert not store.cancel(7, "i:hushan", NEW_YEAR)
    assert store.plans(7, NEW_YEAR) == [("i:hushan", later)]
    assert [store.cancel(7, "i:hushan", later) for _ in range(2)] == [True, True]  # tapped twice
    assert (store.plans(7, NEW_YEAR), store.plans(8, NEW_YEAR)) == ([], [("i:hushan", later)])


def test_a_plan_is_forgotten_once_its_day_is_over(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.plan(7, "i:hushan", NEW_YEAR)
    store.plan(8, "i:hushan", NEW_YEAR)
    assert len(store.plans(7, NEW_YEAR)) == 1  # it's still that day
    assert store.plans(7, NEW_YEAR + timedelta(days=1)) == []
    assert store.plans(8, NEW_YEAR) == []  # also those of a chat that didn't ask


def test_an_older_database_still_works_and_keeps_what_nothing_reads_any_more(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "db")
    db.executescript(  # one from before the hikes, and one from when a chat could say what isn't for it
        "CREATE TABLE drawn (number INTEGER PRIMARY KEY, chat INTEGER NOT NULL, station TEXT NOT NULL);"
        "CREATE TABLE person (id INTEGER PRIMARY KEY, language TEXT NOT NULL);"
        "CREATE TABLE excluded (chat INTEGER, kind TEXT, idea TEXT, PRIMARY KEY (chat, kind, idea)) WITHOUT ROWID;"
        "INSERT INTO drawn (chat, station) VALUES (7, 'BL01');"
        "INSERT INTO excluded (chat, kind, idea) VALUES (7, 's', 'BL02');"
    )
    db.close()
    store = Store(tmp_path / "db")
    store.drew_hike(7, "maokong")
    store.plan(7, "i:hushan", NEW_YEAR)
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])
    assert store.plans(7, NEW_YEAR) == [("i:hushan", NEW_YEAR)]
    store.close()
    db = sqlite3.connect(tmp_path / "db")
    assert db.execute("SELECT * FROM excluded").fetchall() == [(7, "s", "BL02")]
    db.close()


def test_it_remembers_after_a_restart(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.drew(7, "BL01")
    store.drew_hike(7, "maokong")
    store.speaks(7, "en")
    store.speaks(7, "zh")
    store.sent(b"a map", "file-1")
    store.sent(b"a map", "file-2")  # Telegram had lost the first
    store.close()
    store = Store(tmp_path / "db")
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])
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
    ideas["planned"] = ["chat", "thing", "idea", "day"]
    others = {"picture": ["hash", "file"], "asked": ["day", "times"]}
    assert columns == {**ideas, **others, "person": ["id", "language"]}
