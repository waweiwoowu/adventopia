"""Weather for the tests."""

from collections.abc import Collection
from datetime import datetime, timedelta

from adventopia.when import TAIPEI, Forecast, Slot

DISTRICTS = (
    *("臺北市" + district for district in ("中山區", "信義區", "內湖區", "北投區", "南港區", "士林區", "文山區")),
    *(
        "新北市" + name
        for name in ("三峽區", "中和區", "五股區", "八里區", "土城區", "新店區", "樹林區", "泰山區", "鶯歌區")
    ),
)
MONDAY = datetime(2026, 11, 2, 9, tzinfo=TAIPEI)  # a morning; the sun sets at 17:13


def forecast(rain: Collection[int] = (), storm: Collection[int] = ()) -> Forecast:
    """Four days from Monday at midnight, in slots of three hours, and the same in each district: 10 % rain, but 80 % in
    the slots that begin at the hours in `rain`, and thunder in those in `storm`. Tuesday noon is hour 36."""
    midnight = MONDAY.replace(hour=0)
    slots = [
        Slot(
            midnight + timedelta(hours=hour),
            midnight + timedelta(hours=hour + 3),
            80 if hour in rain else 10,
            hour in storm,
        )
        for hour in range(0, 96, 3)
    ]
    return dict.fromkeys(DISTRICTS, slots)
