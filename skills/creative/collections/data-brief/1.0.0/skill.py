"""Figures with citations: every number points at its cell, so a changed cell changes every place that uses it."""
from __future__ import annotations

import csv
import io
import re

from pydantic import Field
from skills.creative.common import Strict, numbers


class Input(Strict):
    name: str = Field(min_length=1, max_length=120)
    csv: str = Field(min_length=3, max_length=2_000_000)
    claims: list[str] = Field(default=[], max_length=100)


class Figure(Strict):
    label: str
    now: float
    before: float | None
    change: float | None
    percent: float | None
    say: str
    cite: str


class Slide(Strict):
    title: str
    big_number: str
    note: str
    cite: str


class Claim(Strict):
    text: str
    supported: bool
    cite: str
    why: str


class Bars(Strict):
    labels: list[str]
    values: list[float]
    unit_column: str


class Output(Strict):
    figures: list[Figure]
    slides: list[Slide]
    chart: Bars
    narration: list[str]
    claims: list[Claim]
    gaps: list[str]


def value(raw: str) -> float | None:
    s = raw.strip().replace(",", "").replace("$", "").replace("%", "")
    s = "-" + s[1:-1] if re.fullmatch(r"\(.+\)", s) else s
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else None


def show(n: float) -> str:
    return f"{n:,.0f}" if n == int(n) else f"{n:,.2f}".rstrip("0").rstrip(".")


def col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def run(inp: Input, ctx) -> dict:
    rows = [r for r in csv.reader(io.StringIO(inp.csv.lstrip("\ufeff")))]
    if len(rows) < 2 or len(rows[0]) < 2:
        raise ValueError("The data needs a header row, a label column and at least one number column.")
    if len(rows) > 5000:
        raise ValueError("Use 5,000 rows or fewer.")
    head, cells, gaps, figures = [h.strip() for h in rows[0]], {}, [], []
    numeric = [i for i in range(1, len(head)) if any(len(r) > i and value(r[i]) is not None for r in rows[1:])]
    if not numeric:
        raise ValueError("No column holds numbers.")
    last, prev = numeric[-1], numeric[-2] if len(numeric) > 1 else None
    for n, r in enumerate(rows[1:], 2):
        if not any(c.strip() for c in r):
            continue
        label = r[0].strip() or f"Row {n}"
        got = {i: value(r[i]) if len(r) > i else None for i in numeric}
        for i, v in got.items():
            if v is not None:
                cells[f"{col(i)}{n}"] = (v, label, head[i])
        if got[last] is None:
            gaps.append(f"{label} has no number for {head[last]} (cell {col(last)}{n}).")
            continue
        now, before = got[last], got[prev] if prev is not None else None
        change = round(now - before, 4) if before is not None else None
        pct = round(change / abs(before) * 100, 1) if change is not None and before else None
        cite = f"{inp.name} {col(last)}{n}" + (f" and {col(prev)}{n}" if before is not None else "")
        move = "" if change is None else f", unchanged from {head[prev]}" if change == 0 else f", {'up' if change > 0 else 'down'} from {show(before)} in {head[prev]}"
        figures.append({"label": label, "now": now, "before": before, "change": change, "percent": pct, "say": f"{label}: {show(now)} in {head[last]}{move}.", "cite": cite})
    order = sorted(figures, key=lambda f: -abs(f["percent"] or 0))[:5]
    slides = [{"title": f["say"].split(",")[0].split(":")[0] + (" went up" if (f["change"] or 0) > 0 else " went down" if (f["change"] or 0) < 0 else ""), "big_number": show(f["now"]),
               "note": "" if f["percent"] is None else f"No change from {head[prev]}" if not f["percent"] else f"{f['percent']:+g}% against {head[prev]}", "cite": f["cite"]} for f in order]
    claims = []
    for text in inp.claims:
        cites, why = [], ""
        found = [float(x) for x in numbers(text)]
        for x in found:
            hit = next((f"{inp.name} {k}" for k, (v, label, _) in cells.items() if abs(v) == x and label.lower() in text.lower()), "") or \
                next((f["cite"] + " (worked out)" for f in figures if f["label"].lower() in text.lower() and (x == abs(f["percent"] or 0) and "%" in text or x == abs(f["change"] or 0))), "")
            if not hit:
                why = f"{show(x)} is not in the data for anything this sentence names"
                break
            cites.append(hit)
        if not found:
            why = "It has no number to check"
        for f in figures:
            if not why and f["label"].lower() in text.lower() and f["change"] is not None:
                up, down = re.search(r"\b(up|rose|grew|increased|higher)\b", text, re.I), re.search(r"\b(down|fell|dropped|decreased|lower)\b", text, re.I)
                if up and not down and f["change"] <= 0 or down and not up and f["change"] >= 0:
                    why = f"{f['label']} did not move that way"
        claims.append({"text": text, "supported": not why, "cite": "; ".join(dict.fromkeys(cites)) if not why else "", "why": why})
    return {"figures": figures, "slides": slides, "chart": {"labels": [f["label"] for f in figures[:12]], "values": [f["now"] for f in figures[:12]], "unit_column": head[last]},
            "narration": [f["say"] for f in order], "claims": claims, "gaps": gaps}
