"""Draws src/adventopia/maps/<hike>.jpg: the way of each hike, for the message and for a hill without signal.

places/hikes.py calls it with what it measured. Everything on the picture is drawn here: the paths, streets, houses and
water of the map of places/build.py, and the shape of the hills by the Interior Ministry's terrain model. So it needs no
map server, whose rules mostly forbid to keep its pictures.

A picture says in its comment what it was drawn for. It's drawn again only when that changed, or DRAWN did, which you
raise after a change to how they look. Otherwise every new house on one would put all of it into Git again, each month.
A hike that is left out for now keeps its picture."""

import json
import math
import random
from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any, Protocol

import osmium
from osmium.filter import KeyFilter
from PIL import Image, ImageDraw, ImageFont

from places.build import CACHE, ROOT, Point, download

MAPS = ROOT / "src" / "adventopia" / "maps"
DRAWN = 1  # how they look

FONT = "https://github.com/notofonts/noto-cjk/raw/Sans2.004/Sans/SubsetOTF/TC/NotoSansTC-Bold.otf"  # its licence is OFL
FONT_FILE = "NotoSansTC-Bold.otf"
SIZE = 1280  # pixels of the longer side: Telegram makes larger ones smaller
FINE = 2  # it's drawn so many times larger, and made smaller at the end, which smooths the lines
MARGIN = 0.11  # of the picture, around the way
SMALLEST = 1300  # metres that the shorter side shows at least

PAPER, WATER, HOUSE, PARK = (242, 243, 232), (164, 205, 229), (214, 208, 200), (214, 232, 196)
CONTOUR, CONTOUR_100 = (205, 190, 158), (178, 156, 116)
INK, HALO, WAY, START, END = (38, 38, 38), (255, 255, 255), (214, 32, 60), (22, 128, 61), (30, 64, 175)
PATH, RAIL = (146, 96, 52), (120, 120, 128)
STREETS = {  # how wide, and which colour inside its edge
    **dict.fromkeys(("motorway", "trunk", "motorway_link", "trunk_link"), (7, (246, 196, 120))),
    **dict.fromkeys(("primary", "secondary", "primary_link", "secondary_link"), (6, (252, 226, 150))),
    **dict.fromkeys(("tertiary", "tertiary_link"), (5, (255, 255, 255))),
    **dict.fromkeys(("residential", "unclassified", "living_street", "road"), (4, (255, 255, 255))),
    **dict.fromkeys(("service", "pedestrian"), (2.5, (255, 255, 255))),
}
PATHS = {"footway", "path", "steps", "track", "bridleway"}

type Pixel = tuple[float, float]
type Box = tuple[float, float, float, float]  # left, top, right, bottom


class Heights(Protocol):
    def height(self, at: Point) -> float: ...


# ---- The map ----


@dataclass
class Shape:
    kind: str  # water, park, house, stream, path, rail, or a street's
    points: list[Point]
    box: Box  # west, south, east, north


def shapes(path: Path, around: Box) -> list[Shape]:
    """What the map has there and a picture shows."""
    west, south, east, north = around
    found = []
    keys = KeyFilter("highway", "waterway", "building", "railway", "natural", "leisure", "landuse")
    ways: Any = osmium.FileProcessor(str(path), osmium.osm.NODE | osmium.osm.WAY).with_locations().with_filter(keys)
    for one in ways:
        if not one.is_way() or not (kind := _kind(one.tags)):
            continue
        first = one.nodes[0].location
        if not (first.valid() and west < first.lon < east and south < first.lat < north):
            continue
        points = [(node.lat, node.lon) for node in one.nodes if node.location.valid()]
        found.append(Shape(kind, points, _around(points)))
    return found


def _kind(tags: Any) -> str:
    street = tags.get("highway")
    if tags.get("tunnel", "no") != "no" or tags.get("indoor") == "yes":
        return ""
    if street in STREETS:
        return str(street)
    if street in PATHS:
        return "" if tags.get("footway") in ("sidewalk", "crossing", "traffic_island") else "path"
    if tags.get("railway") in ("subway", "light_rail", "rail"):
        return "" if "service" in tags else "rail"  # a depot's
    if tags.get("natural") == "water":
        return "water"
    if tags.get("waterway") in ("stream", "river", "canal"):
        return "stream"
    if "building" in tags:
        return "house"
    return "park" if tags.get("leisure") == "park" else ""


def _around(points: Iterable[Point]) -> Box:
    lats, lons = zip(*points, strict=True)
    return min(lons), min(lats), max(lons), max(lats)


# ---- The picture's frame ----


class Frame:
    """Where a point is on the picture: north is up, and the way in the middle."""

    def __init__(self, line: Sequence[Point]) -> None:
        west, south, east, north = _around(line)
        self._lat, self._lon = (south + north) / 2, (west + east) / 2
        self._east, self._north = math.cos(math.radians(self._lat)) * 111_320, 110_540  # metres in a degree
        wide, high = (
            max(SMALLEST, length / (1 - 2 * MARGIN))
            for length in ((east - west) * self._east, (north - south) * self._north)
        )
        wide, high = max(wide, high * 0.8), max(high, wide * 0.8)  # neither side is much longer
        self.scale = SIZE * FINE / max(wide, high)  # pixels in a metre
        self.size = round(wide * self.scale), round(high * self.scale)

    def __call__(self, at: Point) -> Pixel:
        return (
            self.size[0] / 2 + (at[1] - self._lon) * self._east * self.scale,
            self.size[1] / 2 - (at[0] - self._lat) * self._north * self.scale,
        )

    def where(self, x: float, y: float) -> Point:
        """The point there."""
        return (
            self._lat - (y - self.size[1] / 2) / self.scale / self._north,
            self._lon + (x - self.size[0] / 2) / self.scale / self._east,
        )

    @property
    def box(self) -> Box:
        (north, west), (south, east) = self.where(0, 0), self.where(*self.size)
        return west, south, east, north


# ---- The hills ----

CELL = 20  # metres between two heights, as in the model


def _hills(picture: Image.Image, frame: Frame, terrain: Heights) -> None:
    """The light from the north-west, and a line every 20 metres up. The model ends at the city's border."""
    step = CELL * frame.scale
    columns, rows = (math.ceil(side / step) + 1 for side in frame.size)

    @cache
    def height(column: int, row: int) -> float | None:
        try:
            return terrain.height(frame.where(column * step, row * step))
        except KeyError:
            return None

    light = Image.new("L", (columns, rows), 128)
    for row in range(rows):
        for column in range(columns):
            left, right = height(column - 1, row), height(column + 1, row)
            above, below = height(column, row - 1), height(column, row + 1)
            if left is not None and right is not None and above is not None and below is not None:
                rise = ((right - left) + (below - above)) / (2 * CELL)  # towards the south-east
                light.putpixel((column, row), max(0, min(255, round(128 + 105 * math.atan(rise * 1.2)))))
    big = light.resize((round(columns * step), round(rows * step)), Image.Resampling.BICUBIC)
    big = big.crop(
        (round(step / 2), round(step / 2), round(step / 2) + picture.width, round(step / 2) + picture.height)
    )
    dark, bright = big.point(lambda v: max(0, 128 - v) * 0.75), big.point(lambda v: max(0, v - 128) * 0.9)
    picture.paste((96, 104, 84), mask=dark)
    picture.paste((255, 255, 250), mask=bright)

    pen = ImageDraw.Draw(picture)
    for row in range(rows):
        for column in range(columns):
            corners = [(column, row), (column + 1, row), (column + 1, row + 1), (column, row + 1)]
            heights = [h for corner in corners if (h := height(*corner)) is not None]
            if len(heights) < 4:
                continue
            for level in range(math.ceil(min(heights) / 20) * 20, math.ceil(max(heights)), 20):
                crossed: list[Pixel] = []
                for i in range(4):
                    a, b = heights[i], heights[(i + 1) % 4]
                    if (a < level) != (b < level):
                        part, (x, y), (to_x, to_y) = (level - a) / (b - a), corners[i], corners[(i + 1) % 4]
                        crossed.append(((x + (to_x - x) * part) * step, (y + (to_y - y) * part) * step))
                for a_, b_ in zip(crossed[::2], crossed[1::2], strict=True):
                    main = level % 100 == 0
                    pen.line([a_, b_], fill=CONTOUR_100 if main else CONTOUR, width=(3 if main else 2) * FINE // 2)


# ---- The names ----


@dataclass
class Label:
    """A stop's names, next to its sign on the way."""

    sign: str  # what is in the circle
    colour: tuple[int, int, int]
    at: Pixel
    names: tuple[str, str]  # Chinese, and English


BIG, SMALL, ROUND = 34 * FINE, 24 * FINE, 21 * FINE  # the names' heights, and the circles' radius


@cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(CACHE / FONT_FILE), size)


def _extent(label: Label) -> tuple[float, float]:
    wide = max(_font(size).getlength(name) for name, size in zip(label.names, (BIG, SMALL), strict=True))
    return wide, BIG * 1.15 + (SMALL * 1.2 if label.names[1] else 0)


def _places(labels: list[Label], line: list[Pixel], size: tuple[int, int], taken: list[Box]) -> list[Box]:
    """Where the names go: beside their circles, off each other, off the circles, and off the way if they can."""

    def around(label: Label) -> list[tuple[Box, float]]:
        """The places for its names, with what is against each: the farther, the worse."""
        (x, y), (wide, high) = label.at, _extent(label)
        found = []
        for far, away in enumerate((ROUND * 1.3, ROUND * 2.6, ROUND * 4.5)):
            aslant, shifts = away * 0.7, (0, 0.2, -0.2, 0.4, -0.4)
            corners = [(x + away, y - high / 2), (x - away - wide, y - high / 2)]
            corners += [(x - wide / 2 + shift * wide, y + away) for shift in shifts]
            corners += [(x - wide / 2 + shift * wide, y - away - high) for shift in shifts]
            corners += [(x + aslant, y + aslant), (x + aslant, y - aslant - high)]
            corners += [(x - aslant - wide, y + aslant), (x - aslant - wide, y - aslant - high)]
            for number, (left, top) in enumerate(corners):
                found.append(((left, top, left + wide, top + high), far * 0.8 + number * 0.01))
        edge = 8 * FINE
        frame = (edge, edge, size[0] - edge, size[1] - edge)
        inside = [one for one in found if _overlap(one[0], frame) >= wide * high * 0.999]
        return inside or found

    circles = [(x - ROUND, y - ROUND, x + ROUND, y + ROUND) for x, y in (label.at for label in labels)]
    choices = [around(label) for label in labels]
    fixed: list[list[float]] = []  # what is against each choice, wherever the other names go
    for places in choices:
        fixed.append([])
        for box, against in places:
            against += sum(_overlap(box, other) for other in taken) * 8 / BIG**2
            against += sum(_overlap(box, circle) for circle in circles) * 15 / BIG**2
            against += sum(box[0] < x < box[2] and box[1] < y < box[3] for x, y in line) * 0.4
            fixed[-1].append(against)

    def settle(chosen: list[int]) -> tuple[float, list[int]]:
        """Moves one name after the other to its best place, until none moves. Gives what is against them together."""
        while True:
            before, against = list(chosen), 0.0
            for i, places in enumerate(choices):
                others = [choices[j][number][0] for j, number in enumerate(chosen) if j != i]
                costs = [
                    alone + sum(_overlap(box, other) for other in others) * 8 / BIG**2
                    for (box, _), alone in zip(places, fixed[i], strict=True)
                ]
                chosen[i] = costs.index(min(costs))
                against += min(costs)
            if chosen == before:
                return against, chosen

    # Two names can be in each other's way for good, so it begins a few times. The same hike always gives the same.
    luck = random.Random(1)
    starts = [[luck.randrange(len(places)) for places in choices] for _ in range(20)]
    _, best = min(settle(start) for start in [[0] * len(choices), *starts])
    return [places[number][0] for places, number in zip(choices, best, strict=True)]


def _overlap(a: Box, b: Box) -> float:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


# ---- Together ----


def renew(
    found: Sequence[tuple[dict[str, Any], list[Point]]], known: set[str], map_path: Path, terrain: Heights
) -> None:
    """Draws the hikes, each with its line, that have no picture yet or another one. Removes the pictures of those that
    aren't `known` any more, by their ids."""
    MAPS.mkdir(exist_ok=True)
    for path in MAPS.glob("*.jpg"):
        if path.stem not in known:
            path.unlink()
    if not (new := [(hike, line) for hike, line in found if drawn_for(MAPS / f"{hike['id']}.jpg") != purpose(hike)]):
        return
    download(FONT, FONT_FILE, fresh=False)
    west, south, east, north = _around([at for _, line in new for at in line])
    around = shapes(map_path, (west - 0.03, south - 0.03, east + 0.03, north + 0.03))  # 3 km: more than any margin
    for hike, line in new:
        picture = draw(hike, line, around, terrain)
        picture.save(MAPS / f"{hike['id']}.jpg", quality=80, optimize=True, comment=purpose(hike))
    print(
        f"{MAPS.relative_to(ROOT)}: {len(new)} of {len(found)} pictures drawn, for {', '.join(h['id'] for h, _ in new)}"
    )


def purpose(hike: dict[str, Any]) -> str:
    """What a hike's picture depends on. The line is another one if it's longer, or climbs more."""
    ends = [[end["name"], end["english"], end["at"], bool(end["lines"])] for end in (hike["start"], hike["end"])]
    return json.dumps([DRAWN, hike["metres"], hike["up"], hike["down"], *ends, hike["via"]])


def drawn_for(path: Path) -> str:
    """The purpose of a picture. Empty if there is none."""
    if not path.exists():
        return ""
    with Image.open(path) as picture:
        return bytes(picture.info.get("comment", b"")).decode()


def draw(hike: dict[str, Any], line: list[Point], around: Sequence[Shape], terrain: Heights) -> Image.Image:
    """The picture of a hike, as places/hikes.py measured it, along the line that the planner found."""
    frame = Frame(line)
    picture = Image.new("RGB", frame.size, PAPER)
    _hills(picture, frame, terrain)
    pen = ImageDraw.Draw(picture)
    west, south, east, north = frame.box
    near = [s for s in around if s.box[0] < east and s.box[2] > west and s.box[1] < north and s.box[3] > south]
    lines = [(shape.kind, [frame(at) for at in shape.points]) for shape in near]

    for kind, colour in (("park", PARK), ("water", WATER), ("house", HOUSE)):
        for one, points in lines:
            if one == kind and len(points) > 3:
                pen.polygon(points, fill=colour)
    for one, points in lines:
        if one == "stream":
            pen.line(points, fill=WATER, width=3 * FINE, joint="curve")
    streets = sorted((STREETS[one] + (points,) for one, points in lines if one in STREETS), key=lambda s: s[0])
    for wide, _, points in streets:
        pen.line(points, fill=(176, 170, 160), width=round((wide + 1.6) * FINE), joint="curve")
    for wide, colour, points in streets:
        pen.line(points, fill=colour, width=round(wide * FINE), joint="curve")
    for one, points in lines:
        if one == "rail":
            pen.line(points, fill=RAIL, width=4 * FINE, joint="curve")
        elif one == "path":
            for a, b in _dashes(points, 7 * FINE, 4 * FINE):
                pen.line([a, b], fill=PATH, width=2 * FINE)

    way = [frame(at) for at in line]
    pen.line(way, fill=HALO, width=13 * FINE, joint="curve")
    pen.line(way, fill=WAY, width=7 * FINE, joint="curve")
    labels = _labels(hike, frame)
    _arrows(pen, way, [label.at for label in labels])
    _write(picture, pen, labels, way, frame)
    return picture.resize((frame.size[0] // FINE, frame.size[1] // FINE), Image.Resampling.LANCZOS)


def _labels(hike: dict[str, Any], frame: Frame) -> list[Label]:
    def end(key: str, sign: str, english: str, colour: tuple[int, int, int]) -> Label:
        stop = hike[key]
        if stop["lines"]:
            names = f"{stop['name']} 公車站", f"{english}: {stop['english']} (bus)"
        else:
            names = f"捷運{stop['name'].removesuffix('站')}站", f"{english}: {stop['english']} (metro)"
        return Label(sign, colour, frame(stop["at"]), names)

    named = [stop for stop in hike["via"] if stop[0]]
    between = [Label(f"{i}", WAY, frame(stop[2:]), (stop[0], stop[1])) for i, stop in enumerate(named, 1)]
    start, finish = end("start", "起", "Start", START), end("end", "終", "End", END)
    if hike["start"]["name"] == hike["end"]["name"] and math.dist(start.at, finish.at) < ROUND * 3:  # back again
        return [end("start", "起終", "Start and end", START), *between]
    return [start, *between, finish]


def _write(picture: Image.Image, pen: ImageDraw.ImageDraw, labels: list[Label], way: list[Pixel], frame: Frame) -> None:
    wide, high = frame.size
    credit = "© OpenStreetMap contributors · 內政部 20 公尺地形模型"
    small = _font(17 * FINE)
    credit_box = (wide - small.getlength(credit) - 20 * FINE, high - 32 * FINE, wide, high)
    metres = max(m for m in (100, 200, 500, 1000) if m * frame.scale < 230 * FINE)
    left, bottom, long = 18 * FINE, high - 20 * FINE, metres * frame.scale
    scale_box = (0, high - 62 * FINE, left + long + 10 * FINE, high)
    sampled = [way[i] for i in range(0, len(way), max(1, len(way) // 400))]
    boxes = _places(labels, sampled, frame.size, [credit_box, scale_box])
    for label, (west, top, east, _) in zip(labels, boxes, strict=True):
        x, y = label.at
        near = min(max(x, west), east), min(max(y, top), top + _extent(label)[1])
        if math.dist(label.at, near) > ROUND * 2:
            pen.line([label.at, near], fill=INK, width=2 * FINE)
    for label in labels:
        x, y = label.at
        pen.circle((x, y), ROUND + 3 * FINE, fill=HALO)
        pen.circle((x, y), ROUND, fill=label.colour)
        pen.text((x, y), label.sign, font=_font((26 if len(label.sign) == 1 else 18) * FINE), fill=HALO, anchor="mm")
    for label, (west, top, east, _) in zip(labels, boxes, strict=True):
        anchor, x = ("ra", east) if east < label.at[0] else ("la", west)
        pen.text(
            (x, top), label.names[0], font=_font(BIG), fill=INK, anchor=anchor, stroke_width=4 * FINE, stroke_fill=HALO
        )
        pen.text(
            (x, top + BIG * 1.15),
            label.names[1],
            font=_font(SMALL),
            fill=INK,
            anchor=anchor,
            stroke_width=3 * FINE,
            stroke_fill=HALO,
        )

    pen.rectangle(credit_box, fill=HALO)
    pen.text((wide - 10 * FINE, high - 16 * FINE), credit, font=small, fill=INK, anchor="rm")
    pen.line([(left, bottom), (left + long, bottom)], fill=HALO, width=12 * FINE)
    pen.line([(left, bottom), (left + long, bottom)], fill=INK, width=5 * FINE)
    says = f"{metres} m" if metres < 1000 else "1 km"
    pen.text(
        (left, bottom - 8 * FINE),
        says,
        font=_font(22 * FINE),
        fill=INK,
        anchor="ls",
        stroke_width=3 * FINE,
        stroke_fill=HALO,
    )


def _dashes(points: list[Pixel], on: float, off: float) -> Iterable[tuple[Pixel, Pixel]]:
    """Pieces of a line, each so long and so far from the next."""
    left, drawing, start = off / 2, False, points[0]
    for a, b in pairwise(points):
        length, at = math.dist(a, b), 0.0
        while length - at >= left:
            at += left
            here = a[0] + (b[0] - a[0]) * at / length, a[1] + (b[1] - a[1]) * at / length
            if drawing:
                yield start, here
            drawing, start = not drawing, here
            left = on if drawing else off
        left -= length - at
        if drawing:
            yield start, b
            start = b


def _arrows(pen: ImageDraw.ImageDraw, way: list[Pixel], signs: list[Pixel]) -> None:
    """Heads on the way, which show where it goes: not where a stop's sign is, or too near the last one."""
    ends = [0.0]  # how far along the way each of its points is
    for a, b in pairwise(way):
        ends.append(ends[-1] + math.dist(a, b))

    def at(far: float) -> Pixel:
        i = min(max(bisect_right(ends, far), 1), len(way) - 1)
        (a, b), long = (way[i - 1], way[i]), ends[i] - ends[i - 1]
        part = (far - ends[i - 1]) / long if long else 0
        return a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part

    far = 50.0 * FINE
    while far < ends[-1] - 30 * FINE:
        here, back, ahead = at(far), at(far - 12 * FINE), at(far + 12 * FINE)
        if all(math.dist(here, sign) > 42 * FINE for sign in signs) and back != ahead:
            _arrow(pen, here, math.atan2(ahead[1] - back[1], ahead[0] - back[0]))
            far += 100 * FINE
        far += 10 * FINE


def _arrow(pen: ImageDraw.ImageDraw, at: Pixel, turn: float) -> None:
    for long, colour in ((17 * FINE, HALO), (12.5 * FINE, WAY)):
        corners = [(long, 0.0), (-long * 0.75, long * 0.95), (-long * 0.75, -long * 0.95)]
        pen.polygon(
            [
                (at[0] + x * math.cos(turn) - y * math.sin(turn), at[1] + x * math.sin(turn) + y * math.cos(turn))
                for x, y in corners
            ],
            fill=colour,
        )
