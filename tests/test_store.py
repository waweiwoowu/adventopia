import sqlite3
from datetime import date, timedelta
from pathlib import Path

from adventopia.draw import HIKES_REMEMBERED, REMEMBERED
from adventopia.plan import WAITS
from adventopia.store import Store

NEW_YEAR, LATER = date(2027, 1, 1), date(2027, 1, 10)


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
    later, station = store.plan(7, "i:hushan", LATER), store.plan(7, "o:R28:7:0", NEW_YEAR)
    other = store.plan(-100, "j:hushan", NEW_YEAR)
    assert list(store.plans(7, NEW_YEAR).items()) == [
        (station, ("o:R28:7:0", NEW_YEAR)),
        (later, ("i:hushan", LATER)),
    ]
    assert (store.plans(-100, NEW_YEAR), store.plans(8, NEW_YEAR)) == ({other: ("j:hushan", NEW_YEAR)}, {})
    store.close()
    assert len(Store(tmp_path / "db").plans(7, NEW_YEAR)) == 2  # also after a restart


def test_a_station_can_be_planned_for_two_days_but_only_once_a_day(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    one, other = store.plan(7, "s:R28:Q1", NEW_YEAR), store.plan(7, "s:R28:Q2", LATER)
    assert store.plan(7, "o:R28:7:0", NEW_YEAR) == one != other
    assert store.plans(7, NEW_YEAR) == {one: ("o:R28:7:0", NEW_YEAR), other: ("s:R28:Q2", LATER)}


def test_another_idea_takes_the_place_of_a_plan(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    one, other = store.plan(7, "o:R28:7:0", NEW_YEAR), store.plan(7, "i:hushan", LATER)
    assert store.change(7, one, "o:R28:7:1", NEW_YEAR) == one  # other places of the same station
    assert store.change(7, one, "i:maokong", NEW_YEAR) == one
    assert store.plans(7, NEW_YEAR) == {one: ("i:maokong", NEW_YEAR), other: ("i:hushan", LATER)}
    assert store.change(7, one, "i:hushan", LATER) == other  # which is planned already
    assert store.plans(7, NEW_YEAR) == {other: ("i:hushan", LATER)}
    new = store.change(7, one, "i:maokong", NEW_YEAR)  # somebody has cancelled it by now
    assert new not in (one, other) and store.plans(7, NEW_YEAR)[new] == ("i:maokong", NEW_YEAR)


def test_a_plan_can_be_cancelled_and_come_back_and_its_number_never_means_another(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    one = store.plan(7, "i:hushan", NEW_YEAR)
    store.cancel(8, one)  # which is another chat
    assert store.change(8, one, "i:maokong", NEW_YEAR) != one
    assert store.plans(7, NEW_YEAR) == {one: ("i:hushan", NEW_YEAR)}
    for _ in range(2):  # tapped twice
        store.cancel(7, one)
    other = store.plan(7, "i:maokong", NEW_YEAR)
    assert other != one and store.plans(7, NEW_YEAR) == {other: ("i:maokong", NEW_YEAR)}
    assert [store.plan(7, "i:hushan", NEW_YEAR, one) for _ in range(2)] == [one, one]
    store.close()
    store = Store(tmp_path / "db")
    for number in store.plans(7, NEW_YEAR):
        store.cancel(7, number)
    assert store.plan(7, "i:hushan", NEW_YEAR) > other  # also when none is left, and after a restart


def test_a_plan_waits_for_an_answer_once_its_day_is_over_and_then_its_forgotten(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.plan(7, "i:hushan", NEW_YEAR)
    store.plan(8, "i:hushan", NEW_YEAR)
    assert len(store.plans(7, NEW_YEAR + timedelta(days=WAITS))) == 1
    assert store.plans(7, NEW_YEAR + timedelta(days=WAITS + 1)) == {}
    assert store.plans(8, NEW_YEAR) == {}  # also those of a chat that didn't ask


def test_what_a_chat_has_done_is_kept_for_good(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    one, other = store.plan(7, "i:hushan", NEW_YEAR), store.plan(7, "o:R28:7:0", LATER)
    store.went(8, one)  # which is another chat
    assert store.done(8) == store.done(7) == {} and len(store.plans(7, NEW_YEAR)) == 2
    for _ in range(2):  # tapped twice
        store.went(7, one)
    assert store.plans(7, NEW_YEAR) == {other: ("o:R28:7:0", LATER)}
    store.went(7, other)
    store.plans(7, NEW_YEAR + timedelta(days=9999))
    store.close()
    store = Store(tmp_path / "db")
    assert list(store.done(7).items()) == [(other, ("o:R28:7:0", LATER)), (one, ("i:hushan", NEW_YEAR))]
    assert store.plan(7, "i:hushan", LATER) > other  # its number still never means another


def test_what_a_chat_has_done_can_be_a_plan_again(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    one, other = store.plan(7, "i:hushan", NEW_YEAR), store.plan(7, "o:R28:7:0", LATER)
    store.went(7, one)
    store.cancel(7, other)
    for _ in range(2):  # tapped twice
        store.bring_back(7, "i:hushan", NEW_YEAR, one)
        store.bring_back(7, "o:R28:7:0", LATER, other)
    assert store.plans(7, NEW_YEAR) == {one: ("i:hushan", NEW_YEAR), other: ("o:R28:7:0", LATER)}
    assert store.done(7) == {}


def test_the_last_list_of_each_chat(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.listed(7, 100, "zh")
    store.listed(7, 200, "en")
    assert (store.last_list(7), store.last_list(8)) == ((200, "en"), None)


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
    number = store.plan(7, "i:hushan", NEW_YEAR)
    assert (store.recent(7), store.recent_hikes(7)) == (["BL01"], ["maokong"])
    assert store.plans(7, NEW_YEAR) == {number: ("i:hushan", NEW_YEAR)}
    assert store.whitelist() == {} and store.let_in(7)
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


def test_the_whitelist_keeps_its_order_and_who_may_ask_google(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    assert store.whitelist() == {}
    assert [store.let_in(one) for one in (1003, -2002, 1002, 1003)] == [True, True, True, False]
    store.lets_google(1002, True)
    store.lets_google(9, True)  # who isn't on it
    store.close()
    store = Store(tmp_path / "db")
    assert list(store.whitelist().items()) == [(1003, False), (-2002, False), (1002, True)]
    assert not store.let_in(1002) and store.whitelist()[1002]  # which changes nothing
    store.lets_google(1002, False)
    assert not store.whitelist()[1002]


def test_whoever_comes_back_has_their_plans_but_not_google(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.let_in(7)
    store.lets_google(7, True)
    number = store.plan(7, "i:hushan", NEW_YEAR)
    assert [store.take_off(7) for _ in range(2)] == [True, False]
    assert store.whitelist() == {}
    assert store.let_in(7) and store.whitelist() == {7: False}
    assert store.plans(7, NEW_YEAR) == {number: ("i:hushan", NEW_YEAR)}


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
    ideas |= {table: ["number", "chat", "idea", "day"] for table in ("plans", "done")}
    ideas["listed"] = ["chat", "message", "language"]
    ideas["sqlite_sequence"] = ["name", "seq"]  # SQLite's own, so that no number comes twice
    others = {"picture": ["hash", "file"], "asked": ["day", "times"]}
    people = {"person": ["id", "language"], "whitelist": ["number", "id", "google"]}
    assert columns == {**ideas, **others, **people}
