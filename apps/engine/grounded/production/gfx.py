"""Small drawing toolkit over skia. Scenes are authored at a 1080-unit short side."""
from __future__ import annotations

import functools
import math
from pathlib import Path
from typing import Any

import numpy as np
import skia

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FONT_FILES = {"archivo": "Archivo.ttf", "atkinson": "AtkinsonNext.ttf"}


class FontMissing(RuntimeError):
    pass


def canvas(w: int, h: int) -> tuple[skia.Surface, np.ndarray]:
    """A surface that draws straight into a BGRA buffer (Skia's fast path), so a frame reaches the encoder without conversion."""
    pixels = np.zeros((h, w, 4), np.uint8)
    return skia.Surface(pixels, colorType=skia.kBGRA_8888_ColorType), pixels


def opaque(surface: skia.Surface) -> skia.Image:
    """A finished background as an image with no transparency, which copies without blending."""
    return skia.Image.fromarray(surface.toarray(colorType=skia.kBGRA_8888_ColorType), colorType=skia.kBGRA_8888_ColorType,
                                alphaType=skia.kOpaque_AlphaType)


def color(hex_value: str, alpha: float = 1.0) -> int:
    c = hex_value.lstrip("#")
    return skia.Color(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), max(0, min(255, int(alpha * 255))))


def mix(a: str, b: str, t: float) -> str:
    a, b = a.lstrip("#"), b.lstrip("#")
    t = clamp(t)
    return "#" + "".join(f"{round(int(a[i:i+2], 16) * (1 - t) + int(b[i:i+2], 16) * t):02x}" for i in (0, 2, 4))


def luminance(hex_value: str) -> float:
    c = hex_value.lstrip("#")
    def lin(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(c[i:i+2], 16) / 255) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


def prog(t: float, start: float, length: float) -> float:
    return clamp((t - start) / max(1e-6, length))


def out_cubic(x: float) -> float:
    return 1 - (1 - clamp(x)) ** 3


def in_out(x: float) -> float:
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def out_back(x: float, s: float = 1.4) -> float:
    x = clamp(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


@functools.lru_cache(maxsize=64)
def typeface(family: str, weight: int, width: int = 100) -> skia.Typeface:
    name = FONT_FILES.get(family)
    if not name or not (FONT_DIR / name).is_file():
        raise FontMissing(f"font {family!r} is not bundled")
    base = skia.Typeface.MakeFromFile(str(FONT_DIR / name))
    if base is None:
        raise FontMissing(f"font {family!r} could not be read")
    tags = {"wght": weight, "wdth": width}
    axes = base.getVariationDesignParameters()
    coords = []
    for axis in axes:
        raw = int(axis.tag)
        tag = "".join(chr((raw >> s) & 255) for s in (24, 16, 8, 0))
        want = clamp(tags.get(tag, axis.def_ if hasattr(axis, "def_") else axis.min), axis.min, axis.max)
        coords.append(skia.FontArguments.VariationPosition.Coordinate(raw, want))
    if not coords:
        return base
    args = skia.FontArguments()
    args.setVariationDesignPosition(
        skia.FontArguments.VariationPosition(skia.FontArguments.VariationPosition.Coordinates(coords))
    )
    return base.makeClone(args) or base


@functools.lru_cache(maxsize=256)
def font(family: str, size: float, weight: int = 700, width: int = 100) -> skia.Font:
    f = skia.Font(typeface(family, weight, width), size)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    f.setSubpixel(True)
    return f


def fill(hex_value: str, alpha: float = 1.0, **kw: Any) -> skia.Paint:
    return skia.Paint(AntiAlias=True, Color=color(hex_value, alpha), **kw)


def stroke(hex_value: str, width: float, alpha: float = 1.0) -> skia.Paint:
    return skia.Paint(
        AntiAlias=True, Color=color(hex_value, alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=width,
        StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join,
    )


def text(c: skia.Canvas, s: str, x: float, y: float, f: skia.Font, paint: skia.Paint, align: str = "left") -> float:
    w = f.measureText(s)
    ox = x - (w / 2 if align == "center" else w if align == "right" else 0)
    c.drawString(s, ox, y, f, paint)
    return w


def wrap(s: str, f: skia.Font, max_w: float) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if cur and f.measureText(trial) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def fit(s: str, family: str, max_w: float, max_lines: int, size: float, *, weight: int, width: int = 100,
        floor: float = 34) -> tuple[skia.Font, list[str]]:
    """Largest size, up to ``size``, at which the text fits. Never clips a word."""
    while True:
        f = font(family, round(size, 1), weight, width)
        lines = wrap(s, f, max_w)
        if (len(lines) <= max_lines and all(f.measureText(x) <= max_w for x in lines)) or size <= floor:
            return f, lines
        size *= 0.94


def rrect(x: float, y: float, w: float, h: float, r: float) -> skia.RRect:
    return skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)


@functools.lru_cache(maxsize=32)
def _shadow_image(w: int, h: int, r: int, blur: int, alpha: int) -> skia.Image:
    """Blurred once at quarter size: a soft shadow has no detail to lose, and blurring every frame is very slow."""
    pad = blur * 3
    surface, _ = canvas((w + 2 * pad) // 4 + 1, (h + 2 * pad) // 4 + 1)
    with surface as c:
        c.scale(0.25, 0.25)
        c.drawRRect(rrect(pad, pad, w, h, r), skia.Paint(AntiAlias=True, Color=skia.Color(8, 12, 16, alpha),
                                                       MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur)))
    return surface.makeImageSnapshot()


def shadow(c: skia.Canvas, rr: skia.RRect, dy: float = 24, blur: float = 36, alpha: float = 0.28) -> None:
    b = rr.rect()
    pad = int(blur) * 3
    img = _shadow_image(round(b.width()), round(b.height()), round(rr.getSimpleRadii().x()), int(blur), int(255 * alpha))
    c.drawImageRect(img, skia.Rect.MakeXYWH(b.x() - pad, b.y() + dy - pad, img.width() * 4, img.height() * 4),
                    skia.SamplingOptions(skia.FilterMode.kLinear))


def ik(ax: float, ay: float, bx: float, by: float, l1: float, l2: float, bend: float) -> tuple[float, float]:
    """Two-bone IK: the joint between a and b. ``bend`` is +1 or -1 for the side it bends to."""
    dx, dy = bx - ax, by - ay
    d = max(1e-3, min(math.hypot(dx, dy), l1 + l2 - 0.01))
    a = math.acos(clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1))
    base = math.atan2(dy, dx)
    return ax + math.cos(base + bend * a) * l1, ay + math.sin(base + bend * a) * l1
