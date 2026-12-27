"""Which station somebody means by what they typed: its name in Chinese or English, its number, or a part of a name."""

import re
import unicodedata
from collections.abc import Iterable
from difflib import SequenceMatcher

from adventopia.places import Station

SHORTEST = 3  # letters in English that count as a part of a name, or else "hi" is a High School
MOST = 24  # stations to ask about: a part that is in more names than that says nothing
SIMILAR = 6  # stations to offer, at most, if none fits
ALIKE = 0.5  # how much of two names must be the same: one of two characters, as in 丁溪 for 頂溪
ALIKE_IN_ENGLISH = 0.6  # letters are the same more often by chance; this still finds Tamsui by its old name, Danshui
LONGEST = 40  # letters: what is longer than any name isn't similar to one
BEFORE, AFTER = re.compile("^(捷運|mrt)"), re.compile("((捷運)?站|(mrt)?station|mrt)$")  # what people add to a name


class Names:
    def __init__(self, stations: Iterable[Station]) -> None:
        self._stations = {station.key: station for station in stations}
        self._names: dict[str, Station] = {}
        self._numbers: dict[str, Station] = {}  # O04 is also O4
        self._rests: list[tuple[str, Station]] = []  # each name from each of its words on
        for station in self._stations.values():
            for name in (station.name, station.english):
                words = _words(name)
                self._rests += [("".join(words[first:]), station) for first in range(len(words))]
                self._names |= {"".join(_words(one)): station for one in (name, *name.split("/"))}
            for code in station.codes:
                self._numbers |= {number.casefold(): station for number in (code, re.sub(r"(?<=[A-Z])0", "", code))}
        self._most_words = max(len(_words(name)) for name in self._names)

    def exact(self, text: str) -> Station | None:
        """The one with that name or number, also with 捷運 before it or 站 after it."""
        return next(filter(None, map(self._called, _forms(text))), None)

    def find(self, text: str) -> tuple[list[Station], bool]:
        """The stations that it may be, and whether they fit. If not, they are only similar: it may be a slip."""
        if (station := self.exact(text)) is not None:
            return [station], True
        for said in _forms(text):
            found = {station.key: station for rest, station in self._rests if rest.startswith(said)}
            if 0 < len(found) <= MOST and (len(said) >= SHORTEST or not said.isascii()):
                return list(found.values()), True
        if named := self._inside(_words(text)):
            return named[:MOST], True
        return self._similar(_forms(text)), False

    def _called(self, name: str) -> Station | None:
        return self._names.get(name) or self._numbers.get(name)

    def _inside(self, words: list[str]) -> list[Station]:
        """Those that a sentence names, by the longest name each time: 新北投 isn't 北投."""
        found: dict[str, Station] = {}
        first = 0
        while first < len(words):
            for end in range(min(len(words), first + self._most_words), first, -1):
                if (station := self._called("".join(words[first:end]))) is not None:
                    found[station.key] = station
                    first = end
                    break
            else:
                first += 1
        return list(found.values())

    def _similar(self, forms: list[str]) -> list[Station]:
        """The most similar first, and of those that are equally so, one that begins with the same letter."""
        alike: dict[str, tuple[float, bool]] = {}
        for said in forms:
            least = ALIKE_IN_ENGLISH if said.isascii() else ALIKE
            for name, station in self._names.items() if len(said) <= LONGEST else ():
                same = SequenceMatcher(None, said, name, autojunk=False).ratio()
                if same >= least:
                    alike[station.key] = max(alike.get(station.key, (0, False)), (same, said[0] == name[0]))
        return [self._stations[key] for key in sorted(alike, key=lambda key: alike[key], reverse=True)[:SIMILAR]]


def _forms(text: str) -> list[str]:
    """What somebody typed, in one word: as it is, and without what they added before the name, after it, or both, since
    some names end with 站 themselves. None if there's nothing else in it."""
    said = "".join(_words(text))
    name = BEFORE.sub("", said)
    bare = AFTER.sub("", name)
    return list(dict.fromkeys((said, name, AFTER.sub("", said), bare))) if bare else []


def _words(text: str) -> list[str]:
    """English words, numbers, and single Chinese characters, without what doesn't matter: signs, capitals, wide
    letters, and which of the two 台 it is."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("臺", "台")
    return re.findall(r"[a-z0-9]+|[^\W\da-z_]", text)
