"""An original rigged character: joints solved by IK, planted feet, face, and lagging hair.

Every pose is a pure function of time, so a shot renders identically each run
and any frame can be drawn on its own.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import skia

from . import gfx as g

THIGH, SHIN, UPPER, FORE, TORSO = 128.0, 126.0, 92.0, 88.0, 158.0


@dataclass(frozen=True)
class Look:
    """The character sheet. The same values drive every shot, which is what keeps identity stable."""
    name: str = "Tola"
    skin: str = "#8a5638"
    skin_shade: str = "#74452b"
    hair: str = "#1d1512"
    top: str = "#e9ecee"
    top_shade: str = "#cfd5d9"
    bottom: str = "#2b3338"
    shoe: str = "#f6f7f8"
    sole: str = "#9aa4aa"
    band: str = "#2f6f62"


@dataclass(frozen=True)
class Pose:
    hip: tuple[float, float] = (0.0, -250.0)
    lean: float = 0.0
    feet: tuple[tuple[float, float], tuple[float, float]] = ((-46.0, 0.0), (52.0, 0.0))
    foot_pitch: tuple[float, float] = (0.0, 0.0)
    hands: tuple[tuple[float, float], tuple[float, float]] = ((-10.0, -230.0), (60.0, -230.0))
    head: float = 0.0
    smile: float = 0.4
    effort: float = 0.0
    blink: float = 0.0
    look: float = 0.0
    hair: tuple[float, float] = field(default=(0.0, 0.0))


def shoulder(p: Pose) -> tuple[float, float]:
    return p.hip[0] + math.sin(p.lean) * TORSO, p.hip[1] - math.cos(p.lean) * TORSO


def head_at(p: Pose) -> tuple[float, float]:
    sx, sy = shoulder(p)
    return sx + math.sin(p.lean * 0.6 + p.head) * 78 + 6, sy - math.cos(p.lean * 0.6 + p.head) * 78


def with_follow_through(pose_at, t: float) -> Pose:
    """Hair trails the head: compare where the head is with where it was a moment ago."""
    now, before = pose_at(t), pose_at(max(0.0, t - 0.085))
    (x1, y1), (x0, y0) = head_at(now), head_at(before)
    return replace(now, hair=(g.clamp((x0 - x1) * 1.1, -26, 26), g.clamp((y0 - y1) * 0.9, -24, 24)))


def blink_at(t: float, seed: float = 0.0) -> float:
    for at in (0.9 + seed, 2.7 + seed, 4.1 + seed, 6.6 + seed):
        d = abs(t - at)
        if d < 0.085:
            return 1 - d / 0.085
    return 0.0


def _limb(c: skia.Canvas, pts: list[tuple[float, float]], w0: float, w1: float, hex_value: str) -> None:
    a, b, d = pts
    path = skia.Path()
    path.moveTo(*a)
    path.lineTo(*b)
    c.drawPath(path, g.stroke(hex_value, w0))
    path = skia.Path()
    path.moveTo(*b)
    path.lineTo(*d)
    c.drawPath(path, g.stroke(hex_value, w1))


def _shoe(c: skia.Canvas, x: float, y: float, pitch: float, look: Look, dim: float) -> None:
    c.save()
    c.translate(x, y)
    c.rotate(pitch)
    c.drawRRect(g.rrect(-30, -30, 82, 32, 16), g.fill(g.mix(look.shoe, "#000000", dim)))
    c.drawRRect(g.rrect(-32, -9, 88, 12, 6), g.fill(g.mix(look.sole, "#000000", dim)))
    c.restore()


def draw(c: skia.Canvas, p: Pose, look: Look, prop=None) -> None:
    """Draw with the origin on the floor between the feet, facing right."""
    sx, sy = shoulder(p)
    spread = abs(p.feet[1][0] - p.feet[0][0])
    cx = (p.feet[0][0] + p.feet[1][0]) / 2
    lift = min(0.0, max(p.feet[0][1], p.feet[1][1]))
    c.drawOval(skia.Rect.MakeXYWH(cx - spread / 2 - 70, -14, spread + 170, 34),
               skia.Paint(AntiAlias=True, Color=skia.Color(20, 16, 12, int(70 + lift * 0.2)),
                          MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 10)))

    def leg(i: int, dim: float, off: float) -> None:
        fx, fy = p.feet[i]
        ankle = (fx, fy - 26)
        hip = (p.hip[0] + off, p.hip[1])
        knee = g.ik(hip[0], hip[1], ankle[0], ankle[1], THIGH, SHIN, -1)
        _limb(c, [hip, knee, ankle], 50, 38, g.mix(look.skin, "#000000", dim))
        mid = (g.lerp(hip[0], knee[0], 0.74), g.lerp(hip[1], knee[1], 0.74))
        path = skia.Path()
        path.moveTo(*hip)
        path.lineTo(*mid)
        c.drawPath(path, g.stroke(g.mix(look.bottom, "#000000", dim), 66))
        c.drawRRect(g.rrect(ankle[0] - 19, ankle[1] - 26, 38, 30, 8), g.fill(g.mix("#dfe4e7", "#000000", dim)))
        _shoe(c, fx, fy, p.foot_pitch[i], look, dim)

    def arm(i: int, dim: float, off: float) -> None:
        s = (sx + off, sy + 22)
        elbow = g.ik(s[0], s[1], *p.hands[i], UPPER, FORE, 1)
        _limb(c, [s, elbow, p.hands[i]], 34, 29, g.mix(look.skin, "#000000", dim))
        cut = (g.lerp(s[0], elbow[0], 0.55), g.lerp(s[1], elbow[1], 0.55))
        path = skia.Path()
        path.moveTo(*s)
        path.lineTo(*cut)
        c.drawPath(path, g.stroke(g.mix(look.top, "#000000", dim), 46))
        c.drawCircle(*p.hands[i], 19, g.fill(g.mix(look.skin, "#000000", dim)))

    arm(0, 0.22, -10)
    leg(0, 0.20, -8)

    # torso
    hx, hy = p.hip
    nx, ny = math.cos(p.lean), math.sin(p.lean)
    body = skia.Path()
    body.moveTo(hx - 47 * nx, hy - 47 * ny)
    body.cubicTo(hx - 52 * nx, hy - 60, sx - 62 * nx, sy + 70, sx - 50 * nx, sy + 8 - 50 * ny)
    body.cubicTo(sx - 30 * nx, sy - 14, sx + 30 * nx, sy - 14, sx + 50 * nx, sy + 8 + 50 * ny)
    body.cubicTo(sx + 60 * nx, sy + 70, hx + 50 * nx, hy - 60, hx + 46 * nx, hy + 47 * ny)
    body.close()
    pelvis = skia.Path()
    pelvis.moveTo(hx - 12 * nx, hy - 4)
    pelvis.lineTo(hx + 12 * nx, hy - 4)
    c.drawPath(pelvis, g.stroke(look.bottom, 76))
    c.drawPath(body, g.fill(look.top))
    c.save()
    c.clipPath(body, True)
    c.drawOval(skia.Rect.MakeXYWH(sx - 150, sy + 6, 116, 220), g.fill(look.top_shade))
    c.restore()

    _head(c, p, look)
    leg(1, 0.0, 10)
    if prop:
        prop(c, p)
    arm(1, 0.0, 8)


def _head(c: skia.Canvas, p: Pose, look: Look) -> None:
    sx, sy = shoulder(p)
    x, y = head_at(p)
    neck = skia.Path()
    neck.moveTo(sx, sy + 4)
    neck.lineTo(x - 4, y + 22)
    c.drawPath(neck, g.stroke(look.skin_shade, 36))
    c.save()
    c.translate(x, y)
    c.rotate(math.degrees(p.lean * 0.35 + p.head))
    hx, hy = p.hair
    # a high puff that trails the head
    for dx, dy, r in ((-26, -66, 34), (-4, -80, 36), (-44, -44, 28), (18, -66, 26)):
        k = 1.0 if dy < -60 else 0.7
        c.drawCircle(dx + hx * k, dy + hy * k, r, g.fill(look.hair))
    c.drawOval(skia.Rect.MakeXYWH(-54, -58, 102, 84), g.fill(look.hair))
    c.drawRRect(g.rrect(-44, -48, 92, 104, 46), g.fill(look.skin))
    c.drawOval(skia.Rect.MakeXYWH(-52, -8, 24, 32), g.fill(look.skin_shade))
    cap = skia.Path()
    cap.moveTo(-50, -8)
    cap.cubicTo(-52, -62, 46, -74, 50, -20)
    cap.cubicTo(30, -40, -6, -44, -26, -22)
    cap.close()
    c.drawPath(cap, g.fill(look.hair))
    band = skia.Path()
    band.moveTo(-46, -20)
    band.cubicTo(-22, -50, 24, -50, 49, -24)
    c.drawPath(band, g.stroke(look.band, 11))

    e = p.look * 4
    open_ = max(0.08, 1 - p.blink) * (1 - 0.45 * p.effort)
    for ex in (8, 36):
        if open_ < 0.3:
            line = skia.Path()
            line.moveTo(ex - 6 + e, 3)
            line.quadTo(ex + e, 7, ex + 6 + e, 3)
            c.drawPath(line, g.stroke("#1a1210", 4))
        else:
            c.drawOval(skia.Rect.MakeXYWH(ex - 5.5 + e, 2 - 8 * open_, 11, 16 * open_), g.fill("#1a1210"))
            c.drawCircle(ex + 1.8 + e, -2, 2.1, g.fill("#ffffff", 0.9))
        brow = skia.Path()
        by = -17 + 6 * p.effort - 3 * p.smile
        tilt = 5 * p.effort
        sign = 1 if ex > 20 else -1
        brow.moveTo(ex - 9 + e, by - sign * tilt * 0.5)
        brow.lineTo(ex + 9 + e, by + sign * tilt * 0.5)
        c.drawPath(brow, g.stroke(look.hair, 5))
    nose = skia.Path()
    nose.moveTo(26 + e, 6)
    nose.quadTo(35 + e, 18, 25 + e, 20)
    c.drawPath(nose, g.stroke(look.skin_shade, 4))
    mouth = skia.Path()
    if p.effort > 0.5:
        mouth.moveTo(12, 36)
        mouth.lineTo(34, 35)
        c.drawPath(mouth, g.stroke("#4a2418", 5))
    elif p.smile > 0.65:
        mouth.moveTo(7, 30)
        mouth.quadTo(23, 34, 39, 28)
        mouth.quadTo(25, 52, 7, 30)
        c.drawPath(mouth, g.fill("#5b2a1e"))
        teeth = skia.Path()
        teeth.moveTo(10, 31)
        teeth.quadTo(24, 34, 37, 29)
        teeth.quadTo(24, 40, 10, 31)
        c.drawPath(teeth, g.fill("#ffffff"))
    else:
        mouth.moveTo(10, 33)
        mouth.quadTo(24, 35 + 11 * p.smile, 37, 31)
        c.drawPath(mouth, g.stroke("#4a2418", 5))
    c.restore()


# ---- actions ---------------------------------------------------------------

def squat(t: float, period: float = 2.3, offset: float = 0.35) -> Pose:
    """Anticipation (breath and rise), controlled descent, drive, overshoot, settle. Feet never move."""
    u = max(0.0, t - offset)
    x = (u % period) / period
    if t < offset:
        depth = 0.0
    elif x < 0.12:
        depth = -0.07 * math.sin(math.pi * x / 0.12)
    elif x < 0.48:
        depth = g.in_out((x - 0.12) / 0.36)
    elif x < 0.56:
        depth = 1.0 + 0.02 * math.sin((x - 0.48) / 0.08 * math.pi)
    elif x < 0.82:
        depth = 1 - g.out_cubic((x - 0.56) / 0.26)
    else:
        depth = -0.05 * math.sin(math.pi * (x - 0.82) / 0.18)
    d = max(0.0, depth)
    hip = (-4 - 62 * d, -262 + 128 * d + (10 * depth if depth < 0 else 0))
    lean = 0.03 + 0.42 * d
    base = Pose(hip=hip, lean=lean, feet=((-58, 0), (56, 0)))
    sx, sy = shoulder(base)
    hands = ((sx + 74, sy + 78), (sx + 84, sy + 96))
    drive = 1.0 if 0.5 < x < 0.74 and t >= offset else 0.0
    return replace(base, hands=hands, head=-0.25 * d, effort=max(0.75 * d, 0.9 * drive * d), smile=0.75 * (1 - d),
                   blink=blink_at(t), look=0.5)


def walk(t: float, step: float = 0.52, stride: float = 118.0) -> tuple[Pose, float]:
    """Walk cycle. Returns the pose and how far the ground has travelled, so planted feet do not slide."""
    speed = stride * 2 / (2 * step) * 1.0
    travel = speed * t

    def foot(phase: float) -> tuple[float, float, float]:
        u = (t / (2 * step) + phase) % 1.0
        if u < 0.5:  # planted: moves back at exactly ground speed
            return stride / 2 - stride * (u / 0.5), 0.0, 0.0
        v = (u - 0.5) / 0.5
        return -stride / 2 + stride * g.in_out(v), -46 * math.sin(math.pi * v), 24 * math.sin(math.pi * v) * (1 - 1.6 * v)

    a, b = foot(0.0), foot(0.5)
    bob = -7 * abs(math.sin(math.pi * t / step))
    swing = math.sin(math.pi * t / step)
    base = Pose(hip=(4, -258 + bob + 7), lean=0.05, feet=((a[0], a[1]), (b[0], b[1])), foot_pitch=(a[2], b[2]))
    sx, sy = shoulder(base)
    hands = ((sx + 58 * swing + 12, sy + 150 - 18 * abs(swing)), (sx - 58 * swing + 18, sy + 150 - 18 * abs(swing)))
    return replace(base, hands=hands, smile=0.7, blink=blink_at(t, 0.3), head=0.02 * swing), travel


def carry(t: float) -> tuple[Pose, float]:
    """The walk, hugging something heavy: arms stay closed, the back leans against the weight."""
    p, travel = walk(t)
    p = replace(p, lean=-0.04, effort=0.15, smile=0.8)
    sx, sy = shoulder(p)
    sway = 3 * math.sin(math.pi * t / 0.52)
    return replace(p, hands=((sx + 78, sy + 92 + sway), (sx + 88, sy + 112 + sway))), travel


def stir(t: float) -> Pose:
    """Standing at a stove: the near hand circles the pot, the body sways with it, then a pleased look."""
    a = t * 4.2
    base = Pose(hip=(-6 + 5 * math.sin(a), -258 + 2 * math.sin(a * 2)), lean=0.10 + 0.03 * math.sin(a),
                feet=((-50, 0), (44, 0)))
    hands = ((128, -292), (168 + 24 * math.cos(a), -366 + 9 * math.sin(a)))
    taste = g.in_out(g.prog(t, 1.7, 0.5)) * (1 - g.in_out(g.prog(t, 2.9, 0.4)))
    return replace(base, hands=hands, head=0.17 - 0.12 * taste, smile=0.45 + 0.5 * taste, blink=blink_at(t, 0.4),
                   look=0.9)
