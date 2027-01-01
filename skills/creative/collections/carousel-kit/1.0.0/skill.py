"""Carousel: one idea per slide, drawn with the same type and logo as the video."""
from __future__ import annotations

from typing import Literal

import skia
from grounded.production import gfx as g
from grounded.production import scenes
from pydantic import Field
from skills.creative.common import PLATFORMS, Doc, Strict, opening

W, H = 1080, 1350


class Input(Strict):
    doc: Doc
    most: int = Field(default=7, ge=3, le=10)


class Slide(Strict):
    role: Literal["cover", "point", "close"]
    text: str
    small: str
    alt_text: str
    source: str
    file: str


class Output(Strict):
    slides: list[Slide]
    width: int
    height: int
    smallest_type: float
    contrast: float


def run(inp: Input, ctx) -> dict:
    doc, kit = inp.doc, inp.doc["brand"]
    pal, end = kit["palette"], doc["shots"][-1]["scene"]
    points = [s for s in doc["shots"][1:-1] if s["line"]][:min(inp.most, PLATFORMS["platforms"]["instagram_feed"]["carousel_max"]) - 2]
    plan = [("cover", opening(doc), kit["name"], "")]
    plan += [("point", s["line"], s["scene"].get("label", ""), s["source"]) for s in points]
    plan += [("close", end.get("headline") or kit["name"], end.get("cta") or kit.get("offer") or "See how it works", "")]
    contrast = round(g.contrast(pal["ink"], pal["paper"]), 1)
    if contrast < 4.5:
        raise ValueError("The brand's ink and paper colours are too close to read. Choose a darker ink or a lighter paper.")
    slides, smallest = [], 999.0
    for i, (role, text, small, source) in enumerate(plan):
        dark = role != "point"
        bg, fg = (pal["ink"], pal["paper"]) if dark else (pal["paper"], pal["ink"])
        surface, _ = g.canvas(W, H)
        with surface as c:
            c.clear(g.color(bg))
            arc = g.stroke(g.mix(bg, fg, 0.10), 150)
            arc.setStrokeCap(skia.Paint.kButt_Cap)
            c.drawArc(skia.Rect.MakeXYWH(W - 470, -360, 860, 860), 80, 130, False, arc)
            font, lines = g.fit(text, kit["font"], W - 176, 7, 132 if role == "cover" else 104, weight=800)
            smallest = min(smallest, font.getSize())
            if font.getSize() < 56:
                raise ValueError(f"This line is too long for a slide: {text[:60]}")
            lh = font.getSize() * 1.08
            y = H * 0.52 - lh * len(lines) / 2 + font.getSize() * 0.75
            for line in lines:
                g.text(c, line, 88, y, font, g.fill(fg))
                y += lh
            if role == "close":
                cta = g.font(kit["font"], 52, 800)
                wide = cta.measureText(small) + 88
                on = max((pal["paper"], pal["ink"]), key=lambda p: g.contrast(p, pal["accent"]))
                c.drawRRect(g.rrect(88, y - lh + 60, wide, 112, 56), g.fill(pal["accent"]))
                g.text(c, small, 132, y - lh + 60 + 74, cta, g.fill(on))
                if kit.get("disclaimer"):
                    df, dl = g.fit(kit["disclaimer"], kit["font"], W - 420, 3, 36, weight=600)
                    smallest = min(smallest, df.getSize())
                    for j, line in enumerate(dl):
                        g.text(c, line, 88, H - 250 + j * df.getSize() * 1.25, df, g.fill(fg))
            elif small:
                sf, sl = g.fit(small, kit["font"], W - 340, 1, 46, weight=700)
                smallest = min(smallest, sf.getSize())
                g.text(c, sl[0], 88, 150, sf, g.fill(fg))
            g.text(c, f"{i + 1}/{len(plan)}", 88, H - 84, g.font(kit["font"], 38, 700), g.fill(fg))
            if kit.get("logo"):
                # the mark is drawn on its own paper plate, because its approved colours are for light backgrounds
                c.drawRRect(g.rrect(W - 208, H - 208, 132, 132, 28), g.fill(pal["paper"]))
                scenes.draw_logo(scenes.Frame(c, W, H, 0, 1, kit, [], None), W - 142, H - 142, 100)
        png = surface.makeImageSnapshot().encodeToData(skia.kPNG, 100).bytes()
        slides.append({"role": role, "text": text, "small": small, "source": source, "alt_text": ". ".join(x.rstrip(".") for x in (small, text, kit.get("disclaimer", "") if role == "close" else "") if x) + ".",
                       "file": ctx.write(f"slide-{i + 1}.png", png)})
    return {"slides": slides, "width": W, "height": H, "smallest_type": round(smallest, 1), "contrast": contrast}
