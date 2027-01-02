"""Everyday objects that drop in when their name is spoken. The line sits above them in large type.

Every object is drawn around its own base: x is the middle, y = 0 is where it touches down, up is negative.
"""
from __future__ import annotations

import math
from typing import Any, Callable

import skia

from . import gfx as g

WOOD, WOOD_DARK, WOOD_LIGHT = "#c08850", "#8d5c33", "#d9a86f"
STEEL, STEEL_DARK, RUBBER = "#a9b4bc", "#6d7880", "#2a3036"
SACK, SACK_DARK, SACK_LIGHT = "#e9d8b3", "#cdb688", "#f6ebd0"
SEAT = 300  # how high the chair's seat is

#: name: (words that call it, width, height, weight)
OBJECTS: dict[str, tuple[set[str], int, int, float]] = {
    "rack": ({"rack", "gym"}, 980, 800, 1.0),
    "chair": ({"chair"}, 380, 660, 0.5),
    "rice": ({"rice"}, 260, 330, 0.8),
    "more": ({"up", "more", "heavier"}, 260, 300, 1.0),  # a second bag, on top of the first
    "clock": ({"minute", "minutes", "timer", "clock"}, 420, 470, 0.4),
    "barbell": ({"weight", "barbell"}, 900, 360, 1.0),
    "bowl": ({"meal", "dinner", "lunch", "bowl"}, 520, 430, 0.4),
    "pot": ({"pot", "cook", "cooking"}, 520, 420, 0.6),
}


def _box(c: skia.Canvas, x: float, y: float, w: float, h: float, r: float, colour: str, edge: str | None = None) -> None:
    c.drawRRect(g.rrect(x, y, w, h, r), g.fill(colour))
    if edge:  # a lit edge, so flat shapes still read as solid
        c.save()
        c.clipRRect(g.rrect(x, y, w, h, r), True)
        c.drawRect(skia.Rect.MakeXYWH(x, y, max(5, w * 0.16) if h > w else w, h if h > w else max(5, h * 0.22)), g.fill(edge))
        c.restore()


def _bar(c: skia.Canvas, y: float, half: float, plates: list[tuple[float, float, str]], bend: float) -> None:
    """A loaded bar seen from the front. ``bend`` lets the ends whip after a landing."""
    path = skia.Path()
    path.moveTo(-half, y + bend)
    path.quadTo(0, y - bend, half, y + bend)
    pt = g.stroke("#d5dde2", 17)
    pt.setStrokeCap(skia.Paint.kRound_Cap)
    c.drawPath(path, pt)
    for side in (-1, 1):
        x = half - 52
        for width, height, colour in plates:
            x -= width + 5
            left = x if side > 0 else -x - width
            _box(c, left, y - height / 2 + bend * 0.7, width, height, 10, colour, g.mix(colour, "#ffffff", 0.28))


def rack(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    for x in (-300, 300):  # back posts, further away
        _box(c, x * 0.84 - 15, -720, 30, 712, 4, "#4b555d")
    _box(c, -300, -770, 600, 34, 6, STEEL_DARK, STEEL)
    for x in (-320, 320):
        _box(c, x - 26, -800, 52, 800, 6, STEEL, "#d4dce1")
        for i in range(15):
            c.drawCircle(x + 4, -760 + i * 48, 8, g.fill("#3b444b"))
        _box(c, x - 96, -26, 192, 26, 8, STEEL_DARK, STEEL)
        _box(c, x - 38, -478, 76, 24, 6, RUBBER)
        _box(c, x - 38 if x > 0 else x + 22, -510, 16, 50, 5, RUBBER)
    _bar(c, -500, 478, [(36, 300, accent), (32, 300, RUBBER), (24, 210, "#4d575f")],
         26 * math.exp(-4 * hit) * math.sin(20 * hit) if hit > 0 else 0)


def chair(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    for x in (-128, 128):  # back legs
        _box(c, x - 14, -SEAT, 28, SEAT - 16, 5, WOOD_DARK)
    for x in (-150, 150):
        _box(c, x - 17, -655, 34, 380, 12, WOOD, WOOD_LIGHT)
    _box(c, -150, -640, 300, 66, 16, WOOD, WOOD_LIGHT)
    for x in (-84, -28, 28, 84):
        _box(c, x - 11, -580, 22, 290, 6, WOOD, WOOD_LIGHT)
    _box(c, -150, -150, 300, 22, 6, WOOD_DARK)
    for x in (-160, 160):
        _box(c, x - 20, -SEAT + 10, 40, SEAT - 10, 8, WOOD, WOOD_LIGHT)
    _box(c, -192, -SEAT - 14, 384, 46, 14, WOOD, WOOD_LIGHT)
    c.drawRect(skia.Rect.MakeXYWH(-180, -SEAT + 32, 360, 12), g.fill("#000000", 0.16))


def rice(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    sack = skia.Path()
    sack.moveTo(-98, -268)
    sack.cubicTo(-136, -210, -146, -40, -118, -4)
    sack.quadTo(0, 10, 118, -4)
    sack.cubicTo(146, -40, 136, -210, 98, -268)
    sack.close()
    p = g.fill(SACK)
    p.setShader(skia.GradientShader.MakeLinear([skia.Point(-130, 0), skia.Point(130, 0)],
                                               [g.color(SACK_LIGHT), g.color(SACK), g.color(SACK_DARK)], [0, 0.45, 1]))
    c.drawPath(sack, p)
    neck = skia.Path()
    neck.addPoly([skia.Point(-98, -268), skia.Point(-116, -326), skia.Point(116, -326), skia.Point(98, -268)], True)
    c.drawPath(neck, g.fill(SACK_DARK))
    for i in range(-4, 5):
        c.drawLine(i * 24, -324, i * 20, -270, g.stroke(SACK, 6))
    _box(c, -104, -278, 208, 16, 8, accent)
    for side in (-1, 1):  # creases
        fold = skia.Path()
        fold.moveTo(side * 112, -70)
        fold.quadTo(side * 86, -40, side * 92, -12)
        c.drawPath(fold, g.stroke(SACK_DARK, 6))
    c.drawRRect(g.rrect(-84, -206, 168, 120, 12), g.fill("#fffaf0"))
    g.text(c, "RICE", 0, -126, g.font("archivo", 62, 900, 92), g.fill(accent), "center")


def clock(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    """A kitchen timer winding round to fifteen minutes."""
    cy, r = -215, 205
    c.drawCircle(0, cy, r, g.fill("#dfe4e7"))
    c.drawCircle(0, cy, r - 16, g.fill("#ffffff"))
    wind = g.in_out(g.prog(hit, 0.05, 0.6))
    wedge = skia.Path()
    wedge.moveTo(0, cy)
    wedge.arcTo(skia.Rect.MakeXYWH(-r + 34, cy - r + 34, 2 * r - 68, 2 * r - 68), -90, max(0.5, 90 * wind), False)
    wedge.close()
    c.drawPath(wedge, g.fill(accent))
    for i in range(12):
        a = math.radians(i * 30)
        inner = r - (52 if i % 3 == 0 else 40)
        c.drawLine(inner * math.sin(a), cy - inner * math.cos(a), (r - 26) * math.sin(a), cy - (r - 26) * math.cos(a),
                   g.stroke(RUBBER, 11 if i % 3 == 0 else 6))
    a = math.radians(90 * wind)
    hand = g.stroke(RUBBER, 14)
    hand.setStrokeCap(skia.Paint.kRound_Cap)
    c.drawLine(0, cy, 132 * math.sin(a), cy - 132 * math.cos(a), hand)
    c.drawCircle(0, cy, 20, g.fill(RUBBER))


def barbell(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    bend = 18 * math.exp(-4 * hit) * math.sin(20 * hit) if hit > 0 else 0
    _bar(c, -170, 440, [(44, 340, RUBBER), (38, 270, "#4d575f")], bend)
    k = g.prog(hit, 0.35, 0.3)  # one more plate slides on
    if k > 0:
        for side in (-1, 1):
            x = side * (372 + (1 - g.out_cubic(k)) * 420)
            _box(c, x - 17, -170 - 110 + bend * 0.7, 34, 220, 9, accent, g.mix(accent, "#ffffff", 0.28))


def _steam(c: skia.Canvas, t: float, y: float, pale: str) -> None:
    for i, x in enumerate((-90, 0, 90)):
        life = (t * 0.42 + i * 0.37) % 1
        path = skia.Path()
        path.moveTo(x, y - 190 * life)
        path.cubicTo(x + 34, y - 40 - 190 * life, x - 34, y - 80 - 190 * life, x + 10, y - 125 - 190 * life)
        pt = g.stroke(pale, 16, 0.5 * math.sin(math.pi * life))
        pt.setStrokeCap(skia.Paint.kRound_Cap)
        pt.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 7))
        c.drawPath(path, pt)


def bowl(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    _steam(c, t, -290, "#8f9aa1")
    c.save()
    c.clipRect(skia.Rect.MakeXYWH(-300, -430, 600, 232))
    c.drawOval(skia.Rect.MakeXYWH(-205, -318, 410, 230), g.fill("#fbf6e8"))  # rice
    for x, y, w, h, turn, col in ((-120, -246, 110, 58, -24, "#4f8a4b"), (-50, -288, 96, 52, 12, "#3f7440"),
                                  (118, -250, 128, 46, 20, "#e08a3c"), (72, -292, 110, 42, -8, "#eda256"), (4, -236, 92, 62, 0, accent)):
        c.save()
        c.translate(x, y)
        c.rotate(turn)
        c.drawOval(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), g.fill(col))
        c.drawOval(skia.Rect.MakeXYWH(-w / 2 + 10, -h / 2 + 6, w * 0.5, h * 0.3), g.fill("#ffffff", 0.25))
        c.restore()
    c.restore()
    body = skia.Path()
    body.moveTo(-260, -205)
    body.cubicTo(-246, -70, -150, -18, -86, -18)
    body.lineTo(86, -18)
    body.cubicTo(150, -18, 246, -70, 260, -205)
    body.close()
    p = g.fill("#2f6f73")
    p.setShader(skia.GradientShader.MakeLinear([skia.Point(-260, 0), skia.Point(260, 0)], [g.color("#4a9094"), g.color("#245a5e")]))
    c.drawPath(body, p)
    _box(c, -270, -218, 540, 26, 13, "#5ba4a8")
    _box(c, -92, -22, 184, 22, 8, "#1d4a4d")


def pot(c: skia.Canvas, t: float, hit: float, accent: str) -> None:
    _steam(c, t, -270, "#8f9aa1")
    for side in (-1, 1):
        c.drawRRect(g.rrect(side * 228 - 46, -190, 92, 44, 20), g.stroke(RUBBER, 18))
    body = skia.Path()
    body.addRRect(g.rrect(-210, -250, 420, 250, 30))
    p = g.fill(STEEL)
    p.setShader(skia.GradientShader.MakeLinear([skia.Point(-210, 0), skia.Point(210, 0)],
                                               [g.color("#8b979f"), g.color("#dfe6ea"), g.color("#9aa6ae"), g.color("#77828a")], [0, 0.28, 0.6, 1]))
    c.drawPath(body, p)
    _box(c, -224, -268, 448, 30, 14, "#c9d2d8", "#eef2f4")


DRAW: dict[str, Callable[[skia.Canvas, float, float, str], None]] = {
    "rack": rack, "chair": chair, "rice": rice, "more": rice, "clock": clock, "barbell": barbell, "bowl": bowl, "pot": pot}


def _plain(word: str) -> str:
    return "".join(ch for ch in word.lower() if ch.isalnum())


def landings(scene: dict[str, Any], words: list[dict[str, Any]]) -> dict[str, float | None]:
    """When each object touches down: as its name is said. None means it is there from the first frame."""
    out: dict[str, float | None] = {}
    for name in scene.get("objects", []):
        said = [float(w["start"]) for w in words if _plain(w["word"]) in OBJECTS[name][0]]
        if name == "pot" or (name == "rice" and {"pot", "more"} & set(scene["objects"])):
            out[name] = None
        elif scene.get("early"):
            out[name] = 0.10  # already falling on the first frame, which feeds show as the cover
        else:
            out[name] = max(0.12, min(said) + 0.10) if said else None
    return out


def sounds(scene: dict[str, Any], words: list[dict[str, Any]]) -> list[tuple[float, str]]:
    cues = [(at, "thud" if OBJECTS[name][3] >= 0.8 else "knock") for name, at in landings(scene, words).items() if at is not None]
    if scene.get("away"):
        cues.append((0.05, "sweep"))
    for name, at in landings(scene, words).items():
        if name == "barbell" and at is not None:
            cues.append((at + 0.6, "knock"))
    return cues


def draw(f: Any, scene: dict[str, Any], box: tuple[float, float, float, float], dark: bool) -> None:
    """Draw inside ``box`` (left, top, width, floor)."""
    left, top, width, floor = box
    names = [n for n in OBJECTS if n in scene.get("objects", [])]
    when, accent, c, t = landings(scene, f.words), f.pal["accent"], f.c, f.t
    stacked = "rice" in names and "chair" in names
    pouring = "rice" in names and "pot" in names
    piled = "rice" in names and "more" in names
    columns = [n for n in names if not (n == "rice" and (stacked or pouring)) and not (n == "more" and piled)]
    if not columns and not scene.get("away"):
        return

    def room(group: list[str]) -> float:
        tall = max((OBJECTS[n][2] + (80 if n == "chair" and stacked else 420 if pouring else 300 if piled else 0) for n in group), default=1)
        wide = sum(OBJECTS[n][1] for n in group) + 60 * (len(group) - 1)
        return min((floor - top) / tall, width / max(1, wide), 1.5)

    shake = sum(OBJECTS[n][3] * 15 * math.exp(-9 * (t - at)) * math.sin(62 * (t - at)) for n, at in when.items() if at is not None and t > at)
    c.save()
    c.translate(0, shake)

    def put(name: str, x: float, k: float, base: float = 0, at: float | None = None, turn: float = 0, paint: bool = True) -> None:
        """Fall under gravity, squash on landing, settle."""
        y, since, squash = 0.0, 99.0, 0.0
        if at is not None:
            fall = 0.30
            if t < at - fall:
                return
            since = t - at
            if since < 0:
                y = -(1 - ((t - at + fall) / fall) ** 2) * (floor + 100) / k
            else:
                soft = 0.16 if name in ("rice", "more") else 0.05
                squash = soft * math.exp(-8 * since) * math.cos(24 * since)
        w = OBJECTS[name][1]
        near = max(0.0, 1 + y / 900)
        if base == 0 and turn == 0:
            pt = g.fill("#000000", (0.42 if dark else 0.22) * near)
            pt.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 12))
            c.drawOval(skia.Rect.MakeXYWH(x - w * k * 0.54 * near, floor - 16 * k, w * k * 1.08 * near, 34 * k), pt)
        if 0 <= since < 0.6 and at is not None and base == 0:
            for side in (-1, 1):
                for i in range(3):
                    life = since / 0.6
                    c.drawCircle(x + side * (w * 0.48 + (70 + 46 * i) * g.out_cubic(life)) * k, floor - (12 + 30 * i * life) * k,
                                 (14 + 22 * life) * k, g.fill("#ffffff" if dark else "#8c8171", 0.14 * (1 - life) ** 2))
        c.save()
        c.translate(x, floor + (y + base) * k)
        c.rotate(turn)
        c.scale(k * (1 + squash), k * (1 - squash))
        DRAW[name](c, t, since if at is not None else t + 1, accent)
        c.restore()

    away = scene.get("away")
    if away and t < 0.45:
        up = (t / 0.4) ** 2
        k = room([away])
        c.save()
        c.translate(0, -up * (floor + 200))
        c.save()
        c.translate(left + width / 2, floor)
        c.scale(k, k)
        DRAW[away](c, t, 9, accent)
        c.restore()
        c.restore()
    if columns:
        k = room(columns)
        gap = 60 * k
        x = left + width / 2 - (sum(OBJECTS[n][1] for n in columns) * k + gap * (len(columns) - 1)) / 2
        for name in columns:
            w = OBJECTS[name][1] * k
            cx = x + w / 2
            x += w + gap
            if name == "pot" and pouring:
                said = [float(v["start"]) for v in f.words if _plain(v["word"]) == "cook"]
                go = min(said) if said else 0.6
                tip = g.in_out(g.prog(t, go - 0.1, 0.5))
                turn = -118 * tip
                mouth = (cx + 20 * k, floor - 560 * k)
                if tip > 0.75:
                    _pour(c, t, go + 0.28, mouth[0] - 30 * k, mouth[1] + 30 * k, floor - 262 * k, k)
                put("pot", cx, k)
                c.save()
                c.translate(mouth[0] + 200 * k * (1 - tip * 0.1), mouth[1] + (1 - tip) * 20 * k + 4 * math.sin(t * 3) * k)
                c.rotate(turn)
                c.translate(0, 160 * k)
                c.scale(k, k)
                rice(c, t, 9, accent)
                c.restore()
            else:
                press = 0.0
                if name == "rice" and piled and when["more"] is not None and t > when["more"]:  # the bag below gives a little
                    since = t - when["more"]
                    press = 0.06 + 0.10 * math.exp(-7 * since) * math.cos(22 * since)
                c.save()
                c.translate(cx, floor)
                c.scale(1 + press * 0.7, 1 - press)
                c.translate(-cx, -floor)
                put(name, cx, k, at=when[name])
                c.restore()
                if name == "rice" and piled:
                    put("more", cx, k, base=-316 * (1 - press), at=when["more"])
                if name == "chair" and stacked:
                    put("rice", cx, k, base=-SEAT - 12, at=when["rice"])
    c.restore()


def _pour(c: skia.Canvas, t: float, start: float, x: float, y0: float, y1: float, k: float) -> None:
    """Grains falling in a stream. Each one is placed from the time alone, so any frame can be drawn on its own."""
    for i in range(150):
        born = start + i * 0.014
        age = (t - born) % 2.1 if t > born else -1
        fall = 0.5 * 2600 * age * age * k
        if age < 0 or y0 + fall > y1:
            continue
        seed = math.sin(i * 12.9898) * 43758.5453
        spread = (seed - math.floor(seed) - 0.5) * 62 * k
        c.save()
        c.translate(x + spread * (0.5 + age), y0 + fall)
        c.rotate(70 + spread)
        c.drawOval(skia.Rect.MakeXYWH(-10 * k, -4.5 * k, 20 * k, 9 * k), g.fill("#fffaf0" if i % 3 else "#e6d6ae"))
        c.restore()
