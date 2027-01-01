"""A copy of the database for each day, so that a mistake or a broken file doesn't take the plans along. They are in the
folder `backups` beside it, such as adventopia-20270102.db, and the newest KEPT stay. That's the same disk: to bring
them to another one is up to the owner.

A copy is written under another name and checked, and only then gets its own. So what has a copy's name is whole."""

import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

KEPT = 14
NAME = re.compile(r"adventopia-\d{8}\.db")


def back_up(database: Path, day: date) -> Path | None:
    """Makes the day's copy and removes the oldest ones. None if the day has its copy already. Raises sqlite3.Error or
    OSError if it can't, and then leaves nothing behind."""
    folder = database.parent / "backups"
    copy = folder / f"adventopia-{day:%Y%m%d}.db"
    if copy.exists():
        return None
    folder.mkdir(exist_ok=True)
    part = folder / f".{copy.name}.part"
    part.unlink(missing_ok=True)  # of a run that was cut off
    try:
        with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.execute("VACUUM INTO ?", (f"{part}",))
        with closing(sqlite3.connect(part)) as db:
            (found,) = db.execute("PRAGMA integrity_check").fetchone()
        if found != "ok":
            raise sqlite3.DatabaseError(f"the copy isn't whole: {found}")
        part.replace(copy)
    finally:
        part.unlink(missing_ok=True)
    for old in sorted(file for file in folder.iterdir() if NAME.fullmatch(file.name))[:-KEPT]:
        old.unlink()
    return copy
