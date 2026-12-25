"""The downloads of places/build.py: a server that is away for a moment, and one that refuses."""

import io
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from places import build


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[int]:
    waited: list[int] = []
    monkeypatch.setattr(build, "CACHE", tmp_path)
    monkeypatch.setattr("time.sleep", waited.append)
    return waited


def answers(monkeypatch: pytest.MonkeyPatch, *all: Any) -> None:
    left = list(all)

    def urlopen(*_: Any, **__: Any) -> Any:
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    monkeypatch.setattr("urllib.request.urlopen", urlopen)


def refusal(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.org", code, "", Message(), None)


def test_it_tries_again(monkeypatch: pytest.MonkeyPatch, waits: list[int]) -> None:
    answers(monkeypatch, urllib.error.URLError("unreachable"), refusal(503), b"the map")
    assert build.download("https://example.org", "map", False).read_bytes() == b"the map"
    assert waits == [10, 60]


def test_it_gives_up(monkeypatch: pytest.MonkeyPatch, waits: list[int]) -> None:
    answers(monkeypatch, *[TimeoutError("too slow")] * 4)
    with pytest.raises(TimeoutError):
        build.download("https://example.org", "map", False)
    assert waits == [10, 60, 180] and not (build.CACHE / "map").exists()


def test_it_takes_no_for_an_answer(monkeypatch: pytest.MonkeyPatch, waits: list[int]) -> None:
    answers(monkeypatch, refusal(403))
    with pytest.raises(urllib.error.HTTPError):
        build.download("https://example.org", "map", False)
    assert waits == []
