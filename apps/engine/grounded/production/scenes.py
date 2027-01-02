"""Scene renderers. Each draws one frame as a pure function of time and its parameters."""
from __future__ import annotations

import base64
import functools
import math
import re
from typing import Any, Callable

import skia

from . import character as ch
from . import gfx as g
from . import props

# Changing how anything draws must change this, or stale segments would be reused.
RENDERER_VERSION = "1.9.2"


class Frame:
    def __init__(self, c: skia.Canvas, w: float, h: float, t: float, dur: float, brand: dict[str, Any],
                 words: list[dict[str, Any]], media: Any):
        self.c, self.w, self.h, self.t, self.dur, self.brand, self.words, self.media = c, w, h, t, dur, brand, words, media
        self.pal = brand["palette"]
        self.fam = brand.get("font", "archivo")
        self.wide = w > h * 1.2
        self.tall = h > w * 1.5
        self.notice = ""  # a label that stays on screen, such as "AI-generated person"

    @property
    def drop(self) -> float:
        """How far headlines move down to leave room for the label."""
        return (76 if self.tall else 66) if self.notice else 0

    @property
    def floor(self) -> float:
        return self.h * (0.665 if self.tall else 0.76)


@functools.lru_cache(maxsize=8)
def _plate(w: int, h: int, k: float, top: str, bottom: str, lift: tuple[float, ...] | None) -> skia.Image:
    """A still background, drawn once per shot and then copied. ``lift`` is an optional resting shadow."""
    surface, _ = g.canvas(round(w * k), round(h * k))
    with surface as c:
        c.scale(k, k)
        p = skia.Paint(AntiAlias=True)
        p.setShader(skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(0, h)], [g.color(top), g.color(bottom)]))
        c.drawRect(skia.Rect.MakeWH(w, h), p)
        if lift:
            g.shadow(c, g.rrect(*lift), 34, 40, 0.34)
    return g.opaque(surface)


def _vgrad(f: Frame, top: str, bottom: str, lift: tuple[float, ...] | None = None) -> None:
    k = f.media.scale
    f.c.save()
    f.c.scale(1 / k, 1 / k)
    f.c.drawImage(_plate(round(f.w), round(f.h), k, top, bottom, lift), 0, 0)
    f.c.restore()


def _logo_path(ops: list[list[Any]]) -> skia.Path:
    path = skia.Path()
    for op in ops:
        if op[0] == "M":
            path.moveTo(op[1], op[2])
        elif op[0] == "L":
            path.lineTo(op[1], op[2])
        elif op[0] == "A":
            cx, cy, r, start, sweep = op[1:]
            path.arcTo(skia.Rect.MakeXYWH(cx - r, cy - r, 2 * r, 2 * r), start, sweep, False)
    return path


@functools.lru_cache(maxsize=4)
def _logo_picture(png: str) -> skia.Image:
    im = skia.Image.MakeFromEncoded(skia.Data.MakeWithCopy(base64.b64decode(png)))
    if im is None:
        raise ValueError("The brand's logo could not be read.")
    return im


def draw_logo(f: Frame, cx: float, cy: float, size: float, progress: float = 1.0, alpha: float = 1.0) -> None:
    """Draw the approved mark, revealing each stroke along its own length."""
    logo = f.brand.get("logo")
    if not logo:
        return
    c = f.c
    if "png" in logo:
        k, im = g.out_cubic(g.clamp(progress)), _logo_picture(logo["png"])
        s = size * (0.9 + 0.1 * k) * 0.9 / max(im.width(), im.height())
        w, h = im.width() * s, im.height() * s
        c.drawImageRect(im, skia.Rect.MakeXYWH(cx - w / 2, cy - h / 2, w, h), skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear), skia.Paint(AntiAlias=True, Alphaf=k * alpha))
        return
    c.save()
    c.translate(cx - size / 2, cy - size / 2)
    c.scale(size / 100, size / 100)
    for i, item in enumerate(logo["strokes"]):
        k = g.in_out(g.clamp(progress * 1.35 - i * 0.35))
        if k <= 0:
            continue
        measure = skia.PathMeasure(_logo_path(item["ops"]), False)
        part = skia.Path()
        measure.getSegment(0, measure.getLength() * k, part, True)
        p = g.stroke(item["color"], logo["width"], alpha)
        p.setStrokeCap(skia.Paint.kButt_Cap)
        c.drawPath(part, p)
    c.restore()


# ---- scenes ----------------------------------------------------------------

def kinetic(f: Frame, p: dict[str, Any]) -> None:
    """The spoken line is the picture. Words land when they are said."""
    c, t = f.c, f.t
    dark = p.get("tone", "dark") == "dark"
    bg = f.pal["ink"] if dark else f.pal["paper"]
    fg = f.pal["paper"] if dark else f.pal["ink"]
    c.clear(g.color(bg))
    # two lanes sweep behind the type
    cx, cy, r = f.w * 0.80, f.h * 0.30, max(f.w, f.h) * 0.44
    turn = -70 + 46 * g.out_cubic(g.prog(t, 0, f.dur)) + t * 3
    for radius, col, a in ((r, g.mix(bg, fg, 0.10), 1.0), (r * 0.62, f.pal["accent"], 1.0)):
        sweep = 110 + 140 * g.in_out(g.prog(t, 0.0, 0.9))  # never an empty first frame
        pt = g.stroke(col, r * 0.15, a)
        pt.setStrokeCap(skia.Paint.kButt_Cap)
        c.drawArc(skia.Rect.MakeXYWH(cx - radius, cy - radius, 2 * radius, 2 * radius), turn + 150, sweep, False, pt)
    _say(f, p, fg, f.w * (0.62 if f.wide else 0.83), 6 if f.tall else 4, 176 if f.tall else 150, f.h * (0.50 if f.tall else 0.56))


def _say(f: Frame, p: dict[str, Any], fg: str, max_w: float, rows: int, size: float, middle: float) -> None:
    """Set the spoken line in large type, each word appearing as it is said."""
    c, t = f.c, f.t
    words = [w["word"] for w in f.words] or str(p.get("text", "")).split()
    margin = f.w * 0.085
    fnt, lines = g.fit(" ".join(words), f.fam, max_w, rows, size, weight=800, width=92)
    lh = fnt.getSize() * 1.02
    top = middle - lh * len(lines) / 2 + fnt.getSize() * 0.75
    emph = {e.lower().strip(".,?!") for e in p.get("emphasis", [])}
    i = 0
    space = fnt.measureText(" ")
    for row, line in enumerate(lines):
        x = margin
        y = top + row * lh
        for word in line.split():
            start = f.words[i]["start"] if i < len(f.words) else 0.15 * i
            k = 1.0 if i == 0 else g.prog(t, start - 0.07, 0.26)  # feeds show frame one as the cover
            w = fnt.measureText(word)
            if k > 0:
                e = g.out_back(k)
                c.save()
                c.translate(x, y + (1 - e) * fnt.getSize() * 0.55)
                hot = word.lower().strip(".,?!") in emph
                plate = f.pal["accent"]
                if hot:
                    grow = 1.0 if i == 0 else g.out_cubic(g.prog(t, start, 0.3))
                    c.drawRect(skia.Rect.MakeXYWH(-10, -fnt.getSize() * 0.80, (w + 20) * grow, fnt.getSize() * 1.0), g.fill(plate))
                c.drawString(word, 0, 0, fnt, g.fill("#ffffff" if hot else fg, min(1.0, k * 2)))
                c.restore()
            x += w + space
            i += 1


def objects(f: Frame, p: dict[str, Any]) -> None:
    """Things drop in as they are named, under the line in large type."""
    c, dark = f.c, p.get("tone", "dark") == "dark"
    bg, fg = (f.pal["ink"], f.pal["paper"]) if dark else (f.pal["paper"], f.pal["ink"])
    floor = f.h * (0.80 if f.tall else 0.87)
    c.clear(g.color(bg))
    c.drawRect(skia.Rect.MakeXYWH(0, floor - f.h * 0.035, f.w, f.h), g.fill(g.mix(bg, fg, 0.10 if dark else 0.08)))
    if f.wide:
        props.draw(f, p, (f.w * 0.52, f.h * 0.10, f.w * 0.43, floor), dark)
        _say(f, p, fg, f.w * 0.42, 5, 128, f.h * 0.46)
    else:
        props.draw(f, p, (f.w * 0.05, f.h * (0.41 if f.tall else 0.37), f.w * 0.90, floor), dark)
        _say(f, p, fg, f.w * 0.83, 4, 130 if f.tall else 104, f.h * (0.245 if f.tall else 0.20))


def _room(f: Frame, cam: float, pan: float) -> None:
    """A lived-in room in layers, so the camera move produces parallax."""
    c, w, h, fl = f.c, f.w, f.h, f.floor
    wall, floor_c = "#d9c9a8", "#9c7350"
    c.drawRect(skia.Rect.MakeWH(w, h), g.fill(wall))
    sh = skia.Paint(AntiAlias=True)
    sh.setShader(skia.GradientShader.MakeRadial(skia.Point(w * 0.25, fl * 0.35), max(w, h) * 0.75,
                                                [g.color("#f7ebcf", 0.95), g.color("#cdb88f", 0.55)]))
    c.drawRect(skia.Rect.MakeWH(w, fl), sh)

    def layer(depth: float) -> None:
        c.save()
        c.translate(w / 2 + pan * depth, fl)
        k = 1 + (cam - 1) * depth
        c.scale(k, k)

    layer(0.5)
    # window with moving daylight
    c.drawRRect(g.rrect(-430, -860, 340, 430, 10), g.fill("#f4efe2"))
    c.drawRect(skia.Rect.MakeXYWH(-408, -838, 296, 386), g.fill("#a9cfd6"))
    drift = (f.t * 9) % 420
    for bx, by, s in ((-380, -770, 1.0), (-230, -700, 0.7)):
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(-408, -838, 296, 386))
        for ox, oy, rr in ((0, 0, 34), (36, -14, 42), (78, 2, 32)):
            c.drawCircle(bx + drift * s * 0.35 + ox * s, by + oy * s, rr * s, g.fill("#ffffff", 0.85))
        c.restore()
    c.drawRect(skia.Rect.MakeXYWH(-266, -838, 12, 386), g.fill("#f4efe2"))
    c.drawRect(skia.Rect.MakeXYWH(-408, -652, 296, 12), g.fill("#f4efe2"))
    # shelf
    c.drawRect(skia.Rect.MakeXYWH(120, -700, 330, 14), g.fill("#7a5638"))
    for bx, bh, col in ((140, 92, "#2f6f62"), (176, 110, "#c98b3c"), (210, 84, "#3c4a54"), (244, 100, "#8f3f34")):
        c.drawRRect(g.rrect(bx, -700 - bh, 30, bh, 4), g.fill(col))
    c.restore()
    # floor
    c.drawRect(skia.Rect.MakeXYWH(0, fl, w, h - fl), g.fill(floor_c))
    for i in range(7):
        y = fl + (h - fl) * (i / 7) ** 1.5
        c.drawRect(skia.Rect.MakeXYWH(0, y, w, 3), g.fill("#835d3e", 0.7))
    c.drawRect(skia.Rect.MakeXYWH(0, fl - 16, w, 16), g.fill("#efe3c8"))
    # plant sways
    layer(0.8)
    c.translate(400 if not f.wide else 620, 20)
    for i in range(7):
        ang = -90 + (i - 3) * 19 + 2.2 * math.sin(f.t * 1.5 + i)
        c.save()
        c.rotate(ang)
        leaf = skia.Path()
        leaf.moveTo(60, 0)
        leaf.quadTo(170, -40, 300 - abs(i - 3) * 22, 0)
        leaf.quadTo(170, 40, 60, 0)
        c.drawPath(leaf, g.fill("#3f7a5c" if i % 2 else "#2f6449"))
        c.restore()
    pot = skia.Path()
    pot.addPoly([skia.Point(-62, -84), skia.Point(62, -84), skia.Point(46, 34), skia.Point(-46, 34)], True)
    c.drawPath(pot, g.fill("#c46a45"))
    c.restore()


def _rice_bag(c: skia.Canvas, p: ch.Pose) -> None:
    (x0, y0), (x1, y1) = p.hands
    x, y = (x0 + x1) / 2 - 12, (y0 + y1) / 2 - 24
    c.save()
    c.translate(x, y)
    c.rotate(math.degrees(p.lean) * 0.5)
    c.drawRRect(g.rrect(-60, -84, 120, 156, 30), g.fill("#e8d6ae"))
    c.drawRRect(g.rrect(-60, 40, 120, 32, 16), g.fill("#d5bf90"))
    c.drawRRect(g.rrect(-38, -94, 76, 20, 8), g.fill("#d5bf90"))
    c.drawRRect(g.rrect(-44, -42, 88, 52, 8), g.fill("#2f6f62"))
    g.text(c, "RICE", 0, -6, g.font("archivo", 32, 800, 100), g.fill("#ffffff"), "center")
    c.restore()


#: Height of a standing figure with hair, before scaling.
STANDING = 615


def character(f: Frame, p: dict[str, Any]) -> None:
    """A rigged original character performing an action under a moving camera."""
    c, t = f.c, f.t
    action = p.get("action", "squat")
    look = ch.Look(**(p.get("look") or {}))
    push = g.in_out(g.prog(t, 0, f.dur))
    # leave headroom for the headline at the top of the movement
    size = (1.62 if f.tall else 1.12) * (0.8 if p.get("label") else 1.0) * p.get("scale", 1.0)
    if p.get("label") and not f.tall and action != "squat":  # a standing figure must fit under the heading
        size = min(size, (f.floor + 60 - f.h * 0.08 - 130) / (STANDING * 1.16))
    if action in {"walk", "carry"}:
        step = ch.walk if action == "walk" else ch.carry
        travel = step(t)[1]
        pose = ch.with_follow_through(lambda u: step(u)[0], t)
        _street(f, travel * size)
        c.save()
        c.translate(f.w * 0.46, f.floor + 40)
        c.scale(size * g.lerp(1.0, 1.06, push), size * g.lerp(1.0, 1.06, push))
        ch.draw(c, pose, look, _rice_bag if action == "carry" else None)
        c.restore()
    else:
        cam = g.lerp(1.0, 1.16, push)
        pan = g.lerp(40, -30, push)
        if action == "stir":
            _kitchen(f, look, cam, pan, size)
        else:
            _room(f, cam, pan)
            pose = ch.with_follow_through(ch.squat, t)
            c.save()
            c.translate(f.w / 2 + pan * 1.1, f.floor + 74)
            c.scale(size * cam, size * cam)
            ch.draw(c, pose, look, _rice_bag)
            c.restore()
    if p.get("label"):
        _headline(f, str(p["label"]))


def _street(f: Frame, travel: float) -> None:
    c, w, h, fl = f.c, f.w, f.h, f.floor
    _vgrad(f, "#f3d9b1", "#e6b98a")
    c.drawCircle(w * 0.72, fl - h * 0.34, 110, g.fill("#fff3d6", 0.9))
    for depth, base, col, span in ((0.12, 430, "#c99a78", 260), (0.32, 300, "#8d6f63", 330)):
        off = (travel * depth) % (span * 4)
        for i in range(-1, int(w / span) + 5):
            x = i * span - off
            bh = base + ((i * 7919) % 5) * 46
            c.drawRect(skia.Rect.MakeXYWH(x, fl - bh, span * 0.86, bh), g.fill(col))
            for k in range(3):
                for m in range(3):
                    c.drawRect(skia.Rect.MakeXYWH(x + 34 + k * 66, fl - bh + 44 + m * 84, 30, 44), g.fill("#ffe7b5", 0.55))
    c.drawRect(skia.Rect.MakeXYWH(0, fl, w, h - fl), g.fill("#5d5650"))
    c.drawRect(skia.Rect.MakeXYWH(0, fl, w, 74), g.fill("#b7a999"))
    off = travel % 190
    for i in range(-1, int(w / 190) + 3):
        c.drawRect(skia.Rect.MakeXYWH(i * 190 - off, fl, 5, 74), g.fill("#94877a"))
    off = travel * 1.15 % 300
    for i in range(-1, int(w / 300) + 3):
        c.drawRRect(g.rrect(i * 300 - off, fl + (h - fl) * 0.52, 150, 14, 7), g.fill("#e8dfd2", 0.7))


def _kitchen(f: Frame, look: ch.Look, cam: float, pan: float, size: float) -> None:
    c, w, h, fl, t = f.c, f.w, f.h, f.floor, f.t
    c.drawRect(skia.Rect.MakeWH(w, h), g.fill("#e7dcc4"))
    c.save()
    c.translate(pan * 0.5, 0)
    for r in range(int(fl / 92) + 1):
        for k in range(-1, int(w / 92) + 2):
            shade = 0.04 + 0.05 * (((r * 31 + k * 17) % 5) / 5)
            c.drawRRect(g.rrect(k * 92 + 3, r * 92 + 3, 86, 86, 6), g.fill(g.mix("#8fb3a5", "#2f6f62", shade * 3)))
    c.restore()
    c.drawRect(skia.Rect.MakeXYWH(0, fl, w, h - fl), g.fill("#8a6a52"))
    c.save()
    c.translate(w * 0.36 + pan, fl + 70)
    c.scale(size * cam, size * cam)
    pose = ch.with_follow_through(ch.stir, t)
    # counter and stove sit in front of the legs
    hx, hy = pose.hands[1]

    def stove(cc: skia.Canvas, _p: ch.Pose) -> None:
        cc.drawRect(skia.Rect.MakeXYWH(62, -226, 620, 250), g.fill("#394248"))
        cc.drawRect(skia.Rect.MakeXYWH(54, -244, 640, 24), g.fill("#20272b"))
        cc.drawRRect(g.rrect(96, -180, 210, 150, 12), g.fill("#20272b"))
        glow = 0.55 + 0.15 * math.sin(t * 6)
        cc.drawRRect(g.rrect(112, -164, 178, 110, 8), g.fill("#d9772f", glow))
        for i in range(5):  # flames flicker under the pot
            fh = 15 + 7 * math.sin(t * 17 + i * 1.9)
            flame = skia.Path()
            flame.moveTo(112 + i * 26, -244)
            flame.quadTo(106 + i * 26, -244 - fh * 0.6, 121 + i * 26, -244 - fh)
            flame.quadTo(136 + i * 26, -244 - fh * 0.5, 130 + i * 26, -244)
            cc.drawPath(flame, g.fill("#4aa3d8", 0.85))
        # spoon behind the pot rim
        spoon = skia.Path()
        spoon.moveTo(hx, hy - 8)
        spoon.lineTo(hx + 4, hy + 76)
        cc.drawPath(spoon, g.stroke("#b98b56", 11))
        cc.drawOval(skia.Rect.MakeXYWH(92, -352, 176, 38), g.fill("#b8401f"))
        for i in range(6):
            a = t * 4.2 + i * 1.05
            cc.drawCircle(180 + 62 * math.cos(a) * (0.55 + 0.08 * i), -334 + 9 * math.sin(a), 8, g.fill("#e9a03b" if i % 2 else "#4f8a4a"))
        cc.drawRRect(g.rrect(86, -336, 188, 92, 20), g.fill("#56636b"))
        cc.drawRRect(g.rrect(86, -336, 188, 20, 8), g.fill("#7c8a92"))
        for i in range(9):  # steam rises, widens and fades
            life = (t * 0.5 + i / 9) % 1.0
            sx = 180 + 36 * math.sin(i * 2.1 + life * 4) * (0.5 + life)
            cc.drawCircle(sx, -360 - 270 * life, 17 + 44 * life,
                          skia.Paint(AntiAlias=True, Color=g.color("#ffffff", 0.24 * (1 - life)),
                                     MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14)))

    ch.draw(c, pose, look, stove)
    c.restore()


def _headline(f: Frame, s: str, drop: float = 0) -> None:
    c = f.c
    fnt, lines = g.fit(s, f.fam, f.w * (0.84 if not f.wide else 0.5), 2, 84 if f.tall else 66, weight=800, width=96)
    lh = fnt.getSize() * 1.08
    k = g.out_cubic(g.prog(f.t, 0.12, 0.45))
    top = f.h * (0.15 if f.tall else 0.08) + drop + f.drop
    wmax = max(fnt.measureText(x) for x in lines)
    x = f.w * 0.075
    c.save()
    c.clipRect(skia.Rect.MakeXYWH(x - 30, top - 30, (wmax + 90) * k, lh * len(lines) + 70))
    c.drawRRect(g.rrect(x - 24, top - 18, wmax + 48, lh * len(lines) + 34, 14), g.fill(f.pal["paper"], 0.96))
    for i, line in enumerate(lines):
        c.drawString(line, x, top + fnt.getSize() * 0.88 + i * lh, fnt, g.fill(f.pal["ink"]))
    c.restore()


def draw_notice(f: Frame, scene: str) -> None:
    """Large enough to read on a phone, and inside the part of the picture that apps leave clear."""
    if f.notice:
        fnt = g.font("atkinson", 40, 700)
        w = fnt.measureText(f.notice) + 48
        # The logo sits high on the brand cards, so the label goes above it there.
        y = f.h * (0.07 if scene in {"reveal", "endcard"} else 0.143) if f.tall else f.h * 0.025
        f.c.drawRRect(g.rrect(f.w / 2 - w / 2, y, w, 62, 31), g.fill("#101416", 0.86))
        g.text(f.c, f.notice, f.w / 2, y + 44, fnt, g.fill("#ffffff"), "center")


def _tag(f: Frame, s: str, x: float, y: float, align: str = "center") -> None:
    fnt = g.font("atkinson", 30, 600)
    w = fnt.measureText(s) + 36
    ox = x - w / 2 if align == "center" else x
    f.c.drawRRect(g.rrect(ox, y, w, 48, 24), g.fill("#101416", 0.82))
    f.c.drawString(s, ox + 18, y + 34, fnt, g.fill("#ffffff"))


def screen(f: Frame, p: dict[str, Any]) -> None:
    """A screen recording in a device, with a tap-following zoom."""
    c, t = f.c, f.t
    aspect = f.media.aspect(p["asset"])
    label = p.get("label")
    concept = f.media.is_concept(p["asset"])
    drop = (66 if f.tall else 34) if concept else 0  # the disclosure sits above the headline, clear of the app's own buttons
    avail_top = f.h * (0.15 if f.tall else 0.08) + drop + f.drop
    if label:
        avail_top += 190 if f.tall else 0 if f.wide and aspect < 1 else 124
    if aspect < 1:
        sh = (f.h * (0.90 if f.tall else 0.94)) - avail_top
        sh = min(sh, 1420)
        sw = sh * aspect
        cx = f.w * (0.5 if not f.wide else 0.74)
    else:
        sh = min(f.w * (0.88 if not f.wide else 0.72) / aspect, f.h * 0.94 - avail_top)
        sw = sh * aspect
        cx = f.w / 2
    img = f.media.frame(p["asset"], t * p.get("speed", 1.0) + p.get("trim_in", 0.0), sw, sh)
    bez = 18 if aspect < 1 else 10
    rad = 64 if aspect < 1 else 20
    zooming = any(z["at"] <= t <= z["at"] + z["hold"] + 0.45 for z in p.get("zooms", []))
    still = t >= 0.55 and not zooming
    edge = (round(cx - sw / 2 - bez), round(avail_top - bez), round(sw + 2 * bez), round(sh + 2 * bez), rad + bez)
    _vgrad(f, f.pal["paper"], g.mix(f.pal["paper"], f.pal["ink"], 0.14), edge if still else None)
    enter = g.out_cubic(g.prog(t, 0, 0.55))
    c.save()
    c.translate(cx, avail_top + sh / 2 + (1 - enter) * 320)
    c.rotate((1 - enter) * 5)
    zoom = 1.0
    fx = fy = 0.0
    for z in p.get("zooms", []):
        k = g.in_out(g.prog(t, z["at"], 0.45)) * (1 - g.in_out(g.prog(t, z["at"] + z["hold"], 0.45)))
        zoom += (z["scale"] - 1) * k
        fx += (0.5 - z["x"]) * sw * k * (z["scale"] - 1)
        fy += (0.5 - z["y"]) * sh * k * (z["scale"] - 1)
    c.translate(fx, fy)
    c.scale(zoom, zoom)
    outer = g.rrect(-sw / 2 - bez, -sh / 2 - bez, sw + 2 * bez, sh + 2 * bez, rad + bez)
    if not still:
        g.shadow(c, outer, 34, 40, 0.34)
    c.drawRRect(outer, g.fill("#14181b"))
    c.save()
    c.clipRRect(g.rrect(-sw / 2, -sh / 2, sw, sh, rad), True)
    c.drawImageRect(img, skia.Rect.MakeXYWH(-sw / 2, -sh / 2, sw, sh), skia.SamplingOptions(skia.FilterMode.kLinear))
    c.restore()
    c.restore()
    if label:  # last, so a zoom can never cover it
        _headline(f, str(label), drop)
    if concept:
        _tag(f, "Concept screen, made for this ad", f.w / 2 if not f.wide else f.w * 0.74, (f.h * 0.143 if f.tall else f.h * 0.03) + f.drop)


def footage(f: Frame, p: dict[str, Any]) -> None:
    """Uploaded footage filled to frame, cropped around a focus point."""
    img = f.media.frame(p["asset"], f.t * p.get("speed", 1.0) + p.get("trim_in", 0.0), f.w, f.h, p.get("focus", (0.5, 0.5)), p.get("closer", 1.0))
    f.c.save()
    f.c.scale(1 / f.media.scale, 1 / f.media.scale)
    f.c.drawImage(img, 0, 0)
    f.c.restore()
    if p.get("label"):
        _headline(f, str(p["label"]))


def chart(f: Frame, p: dict[str, Any]) -> None:
    """Bars from zero, each labelled with its own figure, and the source on screen the whole time."""
    c, t, pal = f.c, f.t, f.pal
    c.clear(g.color(pal["paper"]))
    left, width = f.w * 0.075, f.w * 0.85
    title, lines = g.fit(str(p.get("label") or ""), f.fam, width, 3 if f.tall else 2, 84 if f.tall else 68, weight=800, width=96)
    y = f.h * (0.15 if f.tall else 0.08) + f.drop
    for line in lines if p.get("label") else []:
        g.text(c, line, left, y + title.getSize() * 0.88, title, g.fill(pal["ink"]))
        y += title.getSize() * 1.08
    bars, unit = p["bars"], p.get("unit", "")
    bottom = f.h * (0.54 if f.tall else 0.70)
    top = y + 36
    row = min((bottom - top) / len(bars), 300)
    thick = min(row * 0.46, 138)
    top += (bottom - top - row * len(bars)) * 0.4
    peak = 100 if unit == "%" and max(b["value"] for b in bars) <= 100 else max(b["value"] for b in bars) or 1
    number = g.font(f.fam, min(thick * 0.9, 96), 800)
    figure = lambda v: f"{v:,.0f}{unit}" if float(v).is_integer() else f"{v:,.1f}{unit}"  # noqa: E731
    room = max(number.measureText(figure(b["value"])) for b in bars) + 28
    for i, b in enumerate(bars):
        k = g.out_cubic(g.prog(t, 0.25 + i * 0.3, 0.9))
        ry = top + i * row
        name, _ = g.fit(b["label"], "atkinson", width, 1, 46, weight=600, floor=26)
        g.text(c, b["label"], left, ry + 40, name, g.fill(pal["ink"]))
        track = width - room
        c.drawRRect(g.rrect(left, ry + 58, track, thick, 10), g.fill(g.mix(pal["paper"], pal["ink"], 0.10)))
        long = track * b["value"] / peak * k
        if long >= 1:
            c.drawRRect(g.rrect(left, ry + 58, long, thick, min(10, long / 2)), g.fill(pal["accent"] if i == 0 else pal["ink"]))
        if k > 0:  # the true figure from the start: a counting number would show values nobody reported
            g.text(c, figure(b["value"]), left + width, ry + 58 + thick / 2 + number.getSize() * 0.35, number, g.fill(pal["ink"], min(1.0, k * 3)), "right")
    small, rows = g.fit(f"Source: {p['text']}", "atkinson", width, 2, 32, weight=500, floor=26)
    for i, line in enumerate(rows):
        g.text(c, line, left, f.h * (0.84 if f.tall else 0.79) + (i - len(rows) + 1) * 40, small, g.fill(pal["muted"]))


def reveal(f: Frame, p: dict[str, Any]) -> None:
    """The mark draws itself, then the name and what the product is."""
    c, t = f.c, f.t
    bg = f.pal["paper"]
    c.clear(g.color(bg))
    size = 380 if f.tall else 330
    cx = f.w / 2 if not f.wide else f.w * 0.26
    cy = f.h * ((0.215 if f.tall else 0.32) if not f.wide else 0.46)
    breathe = 1 + 0.02 * math.sin(t * 2.2)
    marked = bool(f.brand.get("logo"))
    if marked:
        draw_logo(f, cx, cy, size * breathe, g.prog(t, 0.0, 1.0))
    nx = f.w / 2 if not f.wide else f.w * (0.45 if marked else 0.10)
    align = "center" if not f.wide else "left"
    name, _ = g.fit(f.brand["name"], f.fam, f.w * (0.84 if not f.wide else 0.5 if marked else 0.8), 1, 168, weight=800, width=112)
    k = g.out_cubic(g.prog(t, 0.45, 0.5))
    ny = f.h * 0.44 if f.wide or not marked else cy + size * 0.5 + 190
    c.save()
    c.translate(0, (1 - k) * 60)
    g.text(c, f.brand["name"], nx, ny, name, g.fill(f.pal["ink"], k), align)
    c.restore()
    sub = str(p.get("text") or f.brand.get("descriptor", ""))
    if sub:
        sf, lines = g.fit(sub, f.fam, f.w * (0.80 if not f.wide else 0.48), 2, 58, weight=500)
        for i, line in enumerate(lines):
            kk = g.out_cubic(g.prog(t, 0.8 + i * 0.12, 0.45))
            g.text(c, line, nx, ny + 96 + i * 72 + (1 - kk) * 30, sf, g.fill(f.pal["muted"], kk), align)


def endcard(f: Frame, p: dict[str, Any]) -> None:
    c, t = f.c, f.t
    bg = f.pal["ink"]
    c.clear(g.color(bg))
    r = max(f.w, f.h) * 0.52
    cx, cy = f.w * 0.5, f.h * 0.34
    for i, (rad, col) in enumerate(((r, g.mix(bg, "#ffffff", 0.07)), (r * 0.72, g.mix(bg, "#ffffff", 0.05)))):
        pt = g.stroke(col, r * 0.13)
        pt.setStrokeCap(skia.Paint.kButt_Cap)
        c.drawArc(skia.Rect.MakeXYWH(cx - rad, cy - rad, 2 * rad, 2 * rad), t * (14 - 6 * i) + 40 * i, 265, False, pt)
    # Captions sit at 58% of a tall frame, above the apps' own buttons, so everything else moves up to clear them.
    clear = f.tall and needs_captions(p, f.words, f.brand)
    size = 220 if clear else 300 if not f.wide else 250
    ly = f.h * (0.17 if clear else 0.24 if f.tall else 0.25)
    pop = g.out_back(g.prog(t, 0.0, 0.5))
    plate = size * 1.18 * pop
    marked = bool(f.brand.get("logo"))
    if marked:
        c.drawRRect(g.rrect(cx - plate / 2, ly - plate / 2, plate, plate, plate * 0.23), g.fill(f.pal["paper"]))
    if marked and pop > 0.3:
        draw_logo(f, cx, ly, size * 0.9 * pop, g.prog(t, 0.15, 0.7))
    head = str(p.get("headline") or f.brand.get("tagline") or f.brand["name"])
    hf, lines = g.fit(head, f.fam, f.w * 0.84, 3 if f.tall else 2, 96 if clear or not f.tall else 124, weight=800, width=100)
    parts = [s.strip() for s in re.findall(r"[^.!?]+[.!?]*", head) if s.strip()]
    if len(lines) == len(parts) == 2 and all(hf.measureText(s) <= f.w * 0.84 for s in parts):
        lines = parts  # two short sentences read as two lines, never as one and a half
    lh = hf.getSize() * 1.06
    y = ly + (size * 0.62 if marked else size * 0.25) + hf.getSize() * 1.15
    for i, line in enumerate(lines):
        k = g.out_cubic(g.prog(t, 0.35 + i * 0.14, 0.45))
        g.text(c, line, cx, y + i * lh + (1 - k) * 50, hf, g.fill("#ffffff", k), "center")
    cta = str(p.get("cta") or "")
    by = y + lh * len(lines) + (40 if f.tall else 6)
    if cta:
        cf, cl = g.fit(cta, f.fam, f.w * 0.72, 1, 62, weight=700)
        k = g.out_back(g.prog(t, 0.85, 0.45))
        pulse = 1 + 0.022 * math.sin(max(0.0, t - 1.3) * 5.0)
        bw = cf.measureText(cl[0]) + 110
        if k > 0:
            c.save()
            c.translate(cx, by + 62)
            c.scale(k * pulse, k * pulse)
            c.drawRRect(g.rrect(-bw / 2, -62, bw, 124, 62), g.fill(f.pal["accent"]))
            g.text(c, cl[0], 0, 22, cf, g.fill("#ffffff"), "center")
            c.restore()
    k = g.out_cubic(g.prog(t, 0.5, 0.4))
    g.text(c, f.brand["name"], cx, f.h * (0.90 if f.tall else 0.95), g.font(f.fam, 52 if f.tall else 40, 750), g.fill("#ffffff", k), "center")
    small = str(p.get("disclaimer") or "")
    if small:
        sf, sl = g.fit(small, "atkinson", f.w * 0.80, 2, 34, weight=500, floor=28)
        for i, line in enumerate(sl):
            g.text(c, line, cx, (f.h * 0.66 if clear else by + 190) + i * 42, sf, g.fill("#ffffff", 0.78 * g.prog(t, 1.0, 0.4)), "center")


SCENES: dict[str, Callable[[Frame, dict[str, Any]], None]] = {
    "kinetic": kinetic, "character": character, "screen": screen, "footage": footage, "reveal": reveal, "endcard": endcard, "chart": chart,
    "objects": objects,
}
#: In these the spoken words are already set large on screen, so burned captions would repeat them.
SELF_CAPTIONED = {"kinetic", "objects"}


def _plain(s: str) -> set[str]:
    return {w for w in "".join(ch if ch.isalnum() or ch == "'" else " " for ch in s.lower()).split()}


def needs_captions(scene: dict[str, Any], words: list[dict[str, Any]], brand: dict[str, Any]) -> bool:
    """False only when every spoken word is already set in type on this shot."""
    if scene["type"] in SELF_CAPTIONED:
        return False
    if scene["type"] != "endcard":
        return True
    shown = " ".join(str(x or "") for x in (scene.get("headline"), scene.get("cta"), brand["name"]))
    return not _plain(" ".join(w["word"] for w in words)) <= _plain(shown)


# ---- captions and transitions ----------------------------------------------

def caption_cues(words: list[dict[str, Any]], max_words: int = 4, max_chars: int = 22) -> list[list[dict[str, Any]]]:
    """Group words into short cues, breaking at punctuation and pauses."""
    cues: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        if cur:
            chars = sum(len(x["word"]) + 1 for x in cur) + len(w["word"])
            if len(cur) >= max_words or chars > max_chars or w["start"] - cur[-1]["end"] > 0.35 or cur[-1]["word"][-1:] in ".?!":
                cues.append(cur)
                cur = []
        cur.append(w)
    if cur:
        cues.append(cur)
    return cues


def draw_captions(f: Frame, style: dict[str, Any]) -> dict[str, float] | None:
    """Burn the active cue inside the platform-safe band. Returns its box for the overflow check."""
    cues = caption_cues(f.words)
    active = None
    for i, cue in enumerate(cues):
        end = min(cue[-1]["end"] + 0.25, cues[i + 1][0]["start"] if i + 1 < len(cues) else f.dur)
        if cue[0]["start"] - 0.05 <= f.t < end:
            active = cue
    if not active:
        return None
    c = f.c
    s = " ".join(w["word"] for w in active)
    max_w = f.w * (0.82 if not f.wide else 0.6)
    fnt, lines = g.fit(s, f.fam, max_w, 2, style.get("size", 78 if f.tall else 60), weight=800, width=98)
    lh = fnt.getSize() * 1.14
    cy = f.h * (style.get("y") or (0.585 if f.tall else 0.875))
    bw = max(fnt.measureText(x) for x in lines) + 60
    bh = lh * len(lines) + 34
    top = cy - bh / 2
    k = g.out_cubic(g.prog(f.t, active[0]["start"] - 0.05, 0.12))
    c.save()
    c.translate(f.w / 2, cy)
    c.scale(0.94 + 0.06 * k, 0.94 + 0.06 * k)
    c.translate(-f.w / 2, -cy)
    c.drawRRect(g.rrect(f.w / 2 - bw / 2, top, bw, bh, 20), g.fill("#101416", 0.88))
    i = 0
    space = fnt.measureText(" ")
    for row, line in enumerate(lines):
        x = f.w / 2 - fnt.measureText(line) / 2
        y = top + 17 + fnt.getSize() * 0.90 + row * lh
        for word in line.split():
            w = active[i]
            said = f.t >= w["start"] - 0.03
            c.drawString(word, x, y, fnt, g.fill("#ffffff" if said else "#9fabb2"))
            x += fnt.measureText(word) + space
            i += 1
    c.restore()
    return {"x": f.w / 2 - bw / 2, "y": top, "w": bw, "h": bh}


def draw_transition(f: Frame, kind_in: str, kind_out: str) -> None:
    """Edge wipes live inside each segment, so neighbours can be re-rendered independently."""
    span = 0.16
    c = f.c
    for kind, k, entering in ((kind_in, 1 - g.prog(f.t, 0, span), True), (kind_out, g.prog(f.t, f.dur - span, span), False)):
        if kind == "cut" or k <= 0:
            continue
        e = g.in_out(k)
        if kind == "fade":
            c.drawRect(skia.Rect.MakeWH(f.w, f.h), g.fill(f.pal["ink"], e))
            continue
        h = f.h * e
        y = 0 if entering else f.h - h
        c.drawRect(skia.Rect.MakeXYWH(0, y, f.w, h), g.fill(f.pal["accent"]))
