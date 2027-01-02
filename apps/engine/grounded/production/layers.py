"""Layers the editor puts on top of a shot: text, arrows, boxes, the logo and blur masks, with simple moves.

Positions and sizes are fractions of the picture, so a layer keeps its place when the shape changes.
"""
from __future__ import annotations

from typing import Any

import skia

from . import gfx as g

FIELDS = ("x", "y", "size", "rotate", "opacity")
DEFAULTS = {"x": 0.5, "y": 0.5, "size": 0.5, "height": 0.1, "rotate": 0.0, "opacity": 1.0}


def state(layer: dict[str, Any], t: float) -> dict[str, float]:
    """Where a layer is at ``t``. Each move eases from the previous position and arrives at its own time."""
    now = {k: float(layer.get(k, DEFAULTS[k])) for k in FIELDS}
    at = float(layer.get("start", 0))
    for key in layer.get("keys", []):
        arrive = float(key["at"])
        k = 1.0 if t >= arrive else g.in_out(g.prog(t, at, max(arrive - at, 1e-3)))
        if t > at:
            for name in FIELDS:
                if key.get(name) is not None:
                    now[name] += (float(key[name]) - now[name]) * k
        at = arrive
        if t < arrive:
            break
    return now


def outline(layer: dict[str, Any], w: float, h: float, radius: float) -> skia.Path:
    path, kind = skia.Path(), layer.get("shape", "rect")
    if kind == "oval":
        path.addOval(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h))
    elif kind == "free":
        path.addPoly([skia.Point(x * w, y * h) for x, y in layer["points"]], True)
    else:
        path.addRRect(g.rrect(-w / 2, -h / 2, w, h, radius))
    return path


def _blur(c: skia.Canvas, box: skia.Path, sigma: float) -> None:
    c.save()
    c.clipPath(box, True)
    # the record only points at these, so each must outlive the call
    bounds, paint, soften = box.getBounds(), skia.Paint(), skia.ImageFilters.Blur(sigma, sigma, skia.TileMode.kClamp)
    rec = skia.Canvas.SaveLayerRec(bounds, paint, soften, 0)
    c.saveLayer(rec)
    c.restore()
    c.restore()


def draw(f: Any, layers: list[dict[str, Any]], logo: Any) -> list[dict[str, Any]]:
    """Draw every active layer in order. Returns the box of each, in fractions, before rotation."""
    c, boxes = f.c, []
    for layer in layers:
        start, end = float(layer.get("start", 0)), min(float(layer.get("end", 1e9)), f.dur)
        if not start <= f.t < end:
            continue
        s, kind, enter = state(layer, f.t), layer["kind"], layer.get("enter", "fade")
        arrive = 1.0 if enter == "none" else g.out_cubic(g.prog(f.t, start, 0.28))
        ending = 1.0 if enter == "none" or end >= f.dur - 1e-6 else 1 - g.prog(f.t, end - 0.2, 0.2)
        alpha = s["opacity"] * min(1.0, ending) * (1.0 if kind == "blur" else arrive)
        width, tint = s["size"] * f.w, layer.get("color") or f.pal["accent"]
        c.save()
        c.translate(s["x"] * f.w, s["y"] * f.h + ((1 - arrive) * 60 if enter == "rise" else 0))
        c.rotate(s["rotate"])
        if enter == "pop":
            k = 0.6 + 0.4 * g.out_back(g.prog(f.t, start, 0.32))
            c.scale(k, k)
        height = float(layer.get("height", DEFAULTS["height"])) * f.h
        if kind == "text":
            plate = layer.get("style", "plate")
            pad = 0 if plate == "plain" else width * 0.045
            fnt, lines = g.fit(layer.get("text") or " ", f.fam, width - 2 * pad, 4, min(f.w, width) * 0.17, weight=800, width=96)
            size = fnt.getSize()
            lh, height = size * 1.08, size * 1.08 * len(lines) + 2 * pad * 0.7
            wide = max(fnt.measureText(x) for x in lines) + 2 * pad
            back = {"plate": f.pal["paper"], "accent": tint}.get(plate)
            fore = layer.get("color") if plate == "plain" and layer.get("color") else f.pal["paper"] if plate == "plain" else max(("#ffffff", f.pal["ink"]), key=lambda x: g.contrast(x, back))
            if back:
                c.drawRRect(g.rrect(-wide / 2, -height / 2, wide, height, size * 0.18), g.fill(back, alpha))
            for i, line in enumerate(lines):
                y = -height / 2 + pad * 0.7 + size * 0.87 + i * lh
                c.drawString(line, -fnt.measureText(line) / 2, y, fnt, g.fill(fore, alpha))
            width = wide
        elif kind == "arrow":
            thick, tip = max(8.0, width * 0.07), max(26.0, width * 0.2)
            reach = -width / 2 + width * (arrive if enter != "none" else 1)
            c.drawLine(-width / 2, 0, max(-width / 2, reach - tip * 0.8), 0, g.stroke(tint, thick, s["opacity"] * ending))
            head = skia.Path()
            head.moveTo(reach, 0)
            head.lineTo(reach - tip, -tip * 0.62)
            head.lineTo(reach - tip, tip * 0.62)
            head.close()
            c.drawPath(head, g.fill(tint, alpha))
            height = tip * 1.24
        elif kind == "box":
            c.drawPath(outline(layer, width, height, min(22.0, height / 4)), g.fill(tint, alpha) if layer.get("style") == "accent" else g.stroke(tint, max(7.0, f.w * 0.009), alpha))
        elif kind == "logo":
            logo(f, 0, 0, width, 1.0, alpha)
            height = width
        elif kind == "screen":  # a phone beside whoever is talking
            full = f.w * max([layer.get("size", DEFAULTS["size"])] + [k["size"] for k in layer.get("keys", []) if k.get("size")])
            aspect = f.media.aspect(layer["asset"])
            img = f.media.frame(layer["asset"], f.t - start + layer.get("trim_in", 0.0), full, full / aspect)
            height, bez, rad = width / aspect, width * 0.022, width * 0.085
            outer = g.rrect(-width / 2 - bez, -height / 2 - bez, width + 2 * bez, height + 2 * bez, rad + bez)
            if alpha > 0.99:
                g.shadow(c, outer, 22, 26, 0.34)
            c.drawRRect(outer, g.fill("#14181b", alpha))
            c.save()
            c.clipRRect(g.rrect(-width / 2, -height / 2, width, height, rad), True)
            c.drawImageRect(img, skia.Rect.MakeXYWH(-width / 2, -height / 2, width, height), skia.SamplingOptions(skia.FilterMode.kLinear), skia.Paint(Alphaf=alpha))
            c.restore()
            if f.media.is_concept(layer["asset"]):
                fnt = g.font("atkinson", 30, 600)
                wide = fnt.measureText("Concept screen") + 36
                c.drawRRect(g.rrect(-wide / 2, height / 2 - 64, wide, 48, 24), g.fill("#101416"))
                g.text(c, "Concept screen", 0, height / 2 - 30, fnt, g.fill("#ffffff"), "center")
        elif kind == "blur":  # never fades: hidden things stay hidden from the first frame
            _blur(c, outline(layer, width, height, 14), max(18.0, min(width, height) * 0.3))
        c.restore()
        boxes.append({"id": layer["id"], "kind": kind, "x": s["x"] - width / f.w / 2, "y": s["y"] - height / f.h / 2, "w": width / f.w, "h": height / f.h})
    return boxes
