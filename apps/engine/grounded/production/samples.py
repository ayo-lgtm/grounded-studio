"""Original sample material: a concept screen recording and a short kitchen clip, both made here and labelled."""
from __future__ import annotations

import subprocess
from pathlib import Path

import skia

from . import character as ch
from . import gfx as g
from . import scenes
from .store import Store

INK, PAPER, MUTED, RED, RACK = "#15191c", "#f6f7f8", "#545c62", "#c4261b", "#e6e9eb"


def _encode(dest: Path, w: int, h: int, seconds: float, draw, fps: int = 30) -> None:
    proc = subprocess.Popen(["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}", "-r", str(fps),
                             "-i", "-", "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", str(dest)], stdin=subprocess.PIPE)
    surface, pixels = g.canvas(w, h)
    for i in range(int(seconds * fps)):
        with surface as c:
            c.save()
            draw(c, i / fps)
            c.restore()
        proc.stdin.write(pixels.tobytes())
    proc.stdin.close()
    if proc.wait(60):
        raise RuntimeError("sample could not be made")


def _screen(c: skia.Canvas, t: float) -> None:
    """A concept of ticking equipment and getting a session. Drawn for this sample, not copied from the live app."""
    f = lambda s, w=600: g.font("archivo", s, w)  # noqa: E731
    c.clear(g.color(PAPER))
    g.text(c, "9:41", 52, 62, f(30, 700), g.fill(INK))
    slide = g.in_out(g.prog(t, 3.9, 0.5))
    c.save()
    c.translate(-780 * slide, 0)
    g.text(c, "What do you have?", 48, 190, f(64, 800), g.fill(INK))
    g.text(c, "We only plan lifts you can do with this.", 48, 242, f(30, 500), g.fill(MUTED))
    items = (("Full rack", 9), ("Dumbbells", 9), ("A chair", 0.9), ("A bag of rice", 1.7), ("Nothing today", 9))
    for i, (name, at) in enumerate(items):
        y = 300 + i * 134
        k = g.out_cubic(g.prog(t, at, 0.22))
        press = 1 - 0.03 * g.clamp(1 - abs(t - at) / 0.12)
        c.save()
        c.translate(390, y + 57)
        c.scale(press, press)
        c.drawRRect(g.rrect(-342, -57, 684, 114, 22), g.fill(g.mix(RACK, INK, k)))
        g.text(c, name, -304, 13, f(38, 700), g.fill(g.mix(INK, PAPER, k)))
        c.drawCircle(290, 0, 24, g.stroke(g.mix("#7d868c", PAPER, k), 4))
        if k > 0:
            tick = skia.Path()
            tick.moveTo(278, 0)
            tick.lineTo(287, 10)
            tick.lineTo(303, -10)
            c.drawPath(tick, g.stroke(PAPER, 6, k))
        c.restore()
    g.text(c, "How long today?", 48, 1050, f(40, 800), g.fill(INK))
    m = g.in_out(g.prog(t, 2.45, 0.75))
    mins = round(g.lerp(40, 15, m) / 5) * 5
    g.text(c, f"{mins} min", 732, 1050, f(40, 800), g.fill(INK), "right")
    x = g.lerp(560, 200, m)
    c.drawRRect(g.rrect(48, 1104, 684, 14, 7), g.fill("#dbdfe2"))
    c.drawRRect(g.rrect(48, 1104, x - 48, 14, 7), g.fill(INK))
    c.drawCircle(x, 1111, 27, g.fill(INK))
    press = 1 - 0.04 * g.clamp(1 - abs(t - 3.75) / 0.12)
    c.save()
    c.translate(390, 1290)
    c.scale(press, press)
    c.drawRRect(g.rrect(-342, -62, 684, 124, 30), g.fill(INK))
    g.text(c, "Build today", 0, 15, f(42, 700), g.fill(PAPER), "center")
    c.restore()
    c.restore()
    if slide > 0:
        c.save()
        c.translate(780 * (1 - slide), 0)
        g.text(c, "Today", 48, 190, f(64, 800), g.fill(INK))
        g.text(c, "15 min. A chair and a bag of rice.", 48, 242, f(30, 500), g.fill(MUTED))
        for i, (name, sets, why) in enumerate((("Goblet squat", "3 x 10", "Bag of rice"), ("Chair dip", "3 x 8", "Chair"), ("Bent-over row", "3 x 10", "Bag of rice"))):
            k = g.out_cubic(g.prog(t, 4.3 + i * 0.16, 0.4))
            y = 310 + i * 214 + (1 - k) * 70
            c.drawRRect(g.rrect(48, y, 684, 188, 24), g.fill("#ffffff", k))
            g.text(c, name, 82, y + 78, f(42, 800), g.fill(INK, k))
            g.text(c, why, 82, y + 132, f(30, 500), g.fill(MUTED, k))
            g.text(c, sets, 698, y + 105, f(40, 800), g.fill(INK, k), "right")
        k = g.out_cubic(g.prog(t, 5.0, 0.4))
        c.drawRRect(g.rrect(48, 980, 684, 150, 24), g.fill(RACK, k))
        g.text(c, "Why this?", 82, 1040, f(32, 800), g.fill(INK, k))
        g.text(c, "Your legs have had three days of rest.", 82, 1088, f(29, 500), g.fill(MUTED, k))
        pulse = 0.5 + 0.5 * __import__("math").sin(t * 5)
        c.drawRRect(g.rrect(48, 1228, 684, 124, 30), g.fill(g.mix(INK, "#3a444a", pulse * k), k))
        g.text(c, "Start", 390, 1305, f(42, 700), g.fill(PAPER, k), "center")
        c.restore()
    # the finger
    stops = [(0.3, 560, 1480), (0.9, 640, 626), (1.7, 620, 760), (2.45, 560, 1111), (3.2, 200, 1111), (3.75, 400, 1290), (4.6, 520, 1600)]
    px, py = stops[0][1:]
    for (t0, x0, y0), (t1, x1, y1) in zip(stops, stops[1:]):
        if t >= t0:
            e = g.in_out(g.prog(t, t0 + (0.06 if y0 != y1 else 0), t1 - t0 - (0.12 if y0 != y1 else 0)))
            px, py = g.lerp(x0, x1, e), g.lerp(y0, y1, e)
    for at in (0.9, 1.7, 3.75):
        r = g.prog(t, at, 0.35)
        if 0 < r < 1:
            c.drawCircle(px, py, 30 + 50 * r, g.stroke(RED, 6, 1 - r))
    c.drawCircle(px, py, 30, g.fill("#3a444a", 0.45))
    c.drawCircle(px, py, 30, g.stroke("#ffffff", 4, 0.9))


MEDIA = Path(__file__).resolve().parent / "media"
SAMPLES = {"screen": ("screen.mp4", "Sample screen recording (concept)", True), "clip": ("kitchen.mp4", "Sample kitchen clip", False)}


def install(store: Store) -> dict[str, str]:
    """Add the bundled samples to a studio once and return their asset ids."""
    out = {}
    for key, (file, name, concept) in SAMPLES.items():
        row = store.one("SELECT id FROM assets WHERE name=? AND rights='synthetic'", name)
        out[key] = (row or store.add_asset(MEDIA / file, name, "synthetic", "Drawn by Grounded Studio for the sample project.", concept=concept))["id"]
    return out


def make() -> None:
    """Redraw the bundled files:  python -m grounded.production.samples"""
    MEDIA.mkdir(exist_ok=True)
    _encode(MEDIA / "screen.mp4", 780, 1600, 7.0, _screen)
    _encode(MEDIA / "kitchen.mp4", 1080, 1920, 6.0, _clip)


def _clip(c: skia.Canvas, t: float) -> None:
    from .brands import get
    f = scenes.Frame(c, 1080, 1920, t, 6.0, get("popmiles"), [], None)
    scenes._kitchen(f, ch.Look(), g.lerp(1.0, 1.14, g.in_out(t / 6)), g.lerp(30, -40, g.in_out(t / 6)), 1.42)


if __name__ == "__main__":
    make()
