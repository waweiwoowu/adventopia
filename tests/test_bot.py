"""What depends on the hour of a plan's day. scripts/prove.py checks the rest of the bot, but can't turn the clock."""

import asyncio
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from adventopia import bot
from adventopia.hikes import load as load_hikes
from adventopia.outside import News
from adventopia.places import load
from adventopia.store import Store
from tests.weather import MONDAY, forecast  # 9:00 on 2 November 2026; the sun sets at 17:13

TODAY, CHAT = MONDAY.date(), 7
LINKS, THIS = ["🗺 看路線", "🚇 怎麼去"], ["✏️ 改計畫", "❌ 取消計畫", "📌 看所有計畫"]
WENT, WHETHER = "🏁 去過了", ["🏁 去過了", "❌ 沒去", "📅 改天再去", "📌 看所有計畫"]


def taps(
    path: Path, monkeypatch: pytest.MonkeyPatch, hour: int, idea: str, day: date, storm: range = range(0)
) -> tuple[str, list[str], bot.Bot]:
    """Somebody plans that, and opens it from the list at that hour of Monday. Gives the text, and what the buttons
    say."""

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Any:
            return MONDAY.replace(hour=hour)

    monkeypatch.setattr(bot, "datetime", Clock)
    news = News(forecast(storm=storm), (), (), (), (), ())
    outside: Any = SimpleNamespace(news=AsyncMock(return_value=news))
    ours = bot.Bot(load(), load_hikes(), outside, None, Store(path / "db"), frozenset({CHAT}))
    number = ours.store.plan(CHAT, idea, day)
    picture = SimpleNamespace(photo=[SimpleNamespace(file_id="file-1")])
    chat, photo = SimpleNamespace(id=CHAT), AsyncMock(return_value=picture)
    message = SimpleNamespace(chat=chat, reply_text=AsyncMock(), reply_photo=photo)
    query = SimpleNamespace(data=f"v~{number}", answer=AsyncMock())
    person = SimpleNamespace(id=CHAT, language_code="zh-hant")
    update: Any = SimpleNamespace(effective_message=message, effective_user=person, callback_query=query)
    context: Any = None  # it isn't needed
    asyncio.run(ours._open(update, context))
    calls: list[Any] = [*message.reply_text.await_args_list, *photo.await_args_list]
    [sent] = calls
    said = [button.text for row in sent.kwargs["reply_markup"].inline_keyboard for button in row]
    return sent.kwargs.get("caption") or sent.args[0], said, ours


@pytest.mark.parametrize("idea", ["i:hushan", "j:hushan", "s:R28:none"])
def test_in_the_evening_it_asks_whether_they_went_today(
    idea: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if idea[0] == "s":  # with places that the station really has
        station = load().stations["R28"]
        idea = f"s:R28:{'+'.join(place.id for place, _ in station.walks[:2])}"
    text, buttons, _ = taps(tmp_path, monkeypatch, 20, idea, TODAY)
    assert text.endswith("📅 <b>今天 11/2（一）</b>\n\n去了嗎？") and buttons == WHETHER


def test_in_the_morning_todays_hike_comes_with_its_forecast(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text, buttons, _ = taps(tmp_path, monkeypatch, 9, "i:hushan", TODAY)
    assert "降雨機率" in text and buttons == [*LINKS, WENT, *THIS]


def test_before_its_day_nobody_can_say_that_they_went(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text, buttons, _ = taps(tmp_path, monkeypatch, 9, "i:hushan", TODAY + timedelta(days=1))
    assert "虎山" in text and buttons == [*LINKS, *THIS]


def test_a_storm_after_the_hike_does_not_hide_the_button(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text, buttons, _ = taps(tmp_path, monkeypatch, 9, "i:hushan", TODAY, storm=range(0, 24, 3))
    assert "可能有雷雨或大雨" in text and buttons[-3:] == [WENT, "❌ 取消計畫", "📌 看所有計畫"]
    text, buttons, _ = taps(tmp_path, monkeypatch, 9, "i:hushan", TODAY + timedelta(days=1), storm=range(24, 48, 3))
    assert "可能有雷雨或大雨" in text and WENT not in buttons


def test_half_a_day_somewhere_counts_for_the_place_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text, _, ours = taps(tmp_path, monkeypatch, 9, "i:hushan", TODAY)
    assert "🏁" not in text
    for day in (3, 5, 4):
        ours.store.went(CHAT, ours.store.plan(CHAT, "j:hushan", TODAY - timedelta(days=day)))
    ours.store.went(8, ours.store.plan(8, "i:hushan", TODAY))  # which is another chat
    text, _, _ = taps(tmp_path, monkeypatch, 9, "i:hushan", TODAY)
    assert text.splitlines()[1] == "🏁 去過了，上次是 2026/10/30"
