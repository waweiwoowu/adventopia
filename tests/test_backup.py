import asyncio
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from adventopia import bot
from adventopia.backup import KEPT, back_up
from adventopia.hikes import load as load_hikes
from adventopia.places import load
from adventopia.store import Store

NEW_YEAR = date(2027, 1, 1)


def names(folder: Path) -> list[str]:
    return sorted(file.name for file in (folder / "backups").iterdir())


def test_a_copy_has_all_that_the_bot_remembers_while_it_goes_on(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    number = store.plan(7, "i:hushan", NEW_YEAR)
    store.let_in(8)
    copy = store.back_up(NEW_YEAR)
    assert copy == tmp_path / "backups" / "adventopia-20270101.db"
    store.cancel(7, number)  # after the copy
    store.take_off(8)
    store.close()
    copy.replace(tmp_path / "db")  # as one goes back to it
    store = Store(tmp_path / "db")
    assert store.plans(7, NEW_YEAR) == {number: ("i:hushan", NEW_YEAR)} and store.whitelist() == {8: False}


def test_a_day_has_one_copy_from_its_beginning(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    copy = store.back_up(NEW_YEAR)
    assert copy is not None
    before = copy.read_bytes()
    store.let_in(8)
    assert store.back_up(NEW_YEAR) is None and copy.read_bytes() == before  # also after a restart
    assert store.back_up(NEW_YEAR + timedelta(days=1)) is not None
    assert names(tmp_path) == ["adventopia-20270101.db", "adventopia-20270102.db"]


def test_the_oldest_copies_go_and_nothing_else(tmp_path: Path) -> None:
    store = Store(tmp_path / "db")
    store.back_up(NEW_YEAR)
    (tmp_path / "backups" / "before-the-move.db").write_text("the owner's own")
    days = [NEW_YEAR + timedelta(days=3 * ahead) for ahead in range(1, KEPT + 2)]  # with nights when the PC was off
    for day in days:
        store.back_up(day)
    assert names(tmp_path) == [*(f"adventopia-{day:%Y%m%d}.db" for day in days[-KEPT:]), "before-the-move.db"]


def test_a_failed_copy_leaves_nothing_that_looks_like_one(tmp_path: Path) -> None:
    Store(tmp_path / "db").close()
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / ".adventopia-20270101.db.part").write_text("half a copy")  # the PC went off meanwhile
    whole = (tmp_path / "db").read_bytes()
    (tmp_path / "db").write_bytes(whole[:5000] + b"?" * (len(whole) - 5000))
    with pytest.raises(sqlite3.Error):
        back_up(tmp_path / "db", NEW_YEAR)
    assert names(tmp_path) == []
    (tmp_path / "db").write_bytes(whole)
    copy = back_up(tmp_path / "db", NEW_YEAR)
    assert copy is not None and names(tmp_path) == [copy.name]
    with closing(sqlite3.connect(copy)) as db:
        assert db.execute("SELECT count(*) FROM plans").fetchone() == (0,)


def test_the_bot_tries_again_after_a_failed_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    nothing: Any = None  # it isn't needed
    ours = bot.Bot(load(), load_hikes(), nothing, None, Store(tmp_path / "db"), None)
    (tmp_path / "backups").write_text("a file where the folder goes")
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 1:
            (tmp_path / "backups").unlink()
        else:
            raise asyncio.CancelledError  # the bot stops

    monkeypatch.setattr(asyncio, "sleep", sleep)
    with caplog.at_level("INFO"), pytest.raises(asyncio.CancelledError):
        asyncio.run(ours._back_up())
    assert waits == [3600, 3600] and len(names(tmp_path)) == 1
    assert [record.levelname for record in caplog.records if "copy" in record.message] == ["ERROR", "INFO"]
