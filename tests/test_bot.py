"""What scripts/prove.py can't check: the hour of a plan's day, since it can't turn the clock, and a bot that has no
owner yet."""

import asyncio
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from telegram.ext import ApplicationHandlerStop

from adventopia import bot
from adventopia.hikes import load as load_hikes
from adventopia.outside import News
from adventopia.places import load
from adventopia.store import Store
from tests.weather import MONDAY, forecast  # 9:00 on 2 November 2026; the sun sets at 17:13

TODAY, CHAT = MONDAY.date(), 7
LINKS, THIS = ["🗺 看路線", "🚇 怎麼去"], ["✏️ 改計畫", "❌ 取消計畫", "💬 傳到 LINE", "📌 看所有計畫"]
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
    ours = bot.Bot(load(), load_hikes(), outside, None, Store(path / "db"), CHAT)
    number = ours.store.plan(CHAT, idea, day)
    picture = SimpleNamespace(photo=[SimpleNamespace(file_id="file-1")])
    chat, photo = SimpleNamespace(id=CHAT, type="private"), AsyncMock(return_value=picture)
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


def test_a_badge_is_new_only_when_it_is_earned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, ours = taps(tmp_path, monkeypatch, 20, "i:hushan", TODAY)
    [number] = ours.store.plans(CHAT, TODAY)
    again = ours.store.plan(CHAT, "j:hushan", TODAY - timedelta(days=1))

    def tap(does: str, idea: str, day: date, its: int) -> tuple[str, list[str]]:
        message = SimpleNamespace(chat=SimpleNamespace(id=CHAT, type="private"), edit_reply_markup=AsyncMock())
        query = SimpleNamespace(data=f"{does}:{idea}@{day:%Y%m%d}~{its}", answer=AsyncMock())
        person = SimpleNamespace(id=CHAT, language_code="zh-hant")
        update: Any = SimpleNamespace(effective_message=message, effective_user=person, callback_query=query)
        context: Any = None  # nobody has asked for the list
        asyncio.run((ours._went if does == "g" else ours._undo)(update, context))
        [(markup,)] = [call.args for call in message.edit_reply_markup.await_args_list]
        said = [button.text for row in markup.inline_keyboard for button in row]
        return query.answer.await_args.args[0], said

    new = "🏅 新徽章：⛰️ 第一座山"
    for _ in range(2):  # whoever taps twice gets the same answer
        said, buttons = tap("g", "i:hushan", TODAY, number)
        assert said.endswith(new) and buttons == ["↩️ 去過了 · 復原", new, "📌 看所有計畫"]
    said, buttons = tap("g", "j:hushan", TODAY - timedelta(days=1), again)  # the same hike once more
    assert "🏅" not in said and buttons[1] == "🏅 看成就"
    for its, idea, day in ((again, "j:hushan", TODAY - timedelta(days=1)), (number, "i:hushan", TODAY)):
        said, buttons = tap("r", idea, day, its)
        assert not any("🏅" in one for one in (said, *buttons))
    assert ours._tally(CHAT).badges == []


@pytest.mark.parametrize("text", ["/start", "/draw", "頂溪"])
def test_without_an_owner_it_tells_anybody_only_their_id(text: str, tmp_path: Path) -> None:
    nothing: Any = None  # it isn't needed
    ours = bot.Bot(load(), load_hikes(), nothing, None, Store(tmp_path / "db"), None)
    chat, person = SimpleNamespace(id=CHAT, type="private"), SimpleNamespace(id=CHAT, language_code="en")
    message = SimpleNamespace(chat=chat, text=text, reply_text=AsyncMock())
    update: Any = SimpleNamespace(
        effective_chat=chat, effective_user=person, effective_message=message, message=message, callback_query=None
    )
    with pytest.raises(ApplicationHandlerStop):
        asyncio.run(ours._only_the_allowed(update, nothing))
    said = [call.args[0] for call in message.reply_text.await_args_list]
    assert [f"<code>{CHAT}</code>" in one for one in said] == ([True] if text == "/start" else [])
