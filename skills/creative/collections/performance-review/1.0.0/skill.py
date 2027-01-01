"""Read the results: measured, missing and zero are three different things, and luck is checked before a winner is named."""
from __future__ import annotations

import csv
import io
import math
import re

from pydantic import Field
from skills.creative.common import Strict

NAMES = {"views": ("views", "impressions", "plays", "video views"), "reach": ("reach", "accounts reached"), "clicks": ("clicks", "link clicks"), "completions": ("completions", "completed views", "video completions"),
         "saves": ("saves",), "shares": ("shares",), "conversions": ("conversions", "results", "sign-ups", "signups", "purchases"), "spend": ("spend", "amount spent", "cost")}


class Input(Strict):
    csv: str = Field(min_length=3, max_length=5_000_000)
    decide_by: str = Field(default="clicks", pattern="^(clicks|conversions|completions|saves|shares)$")
    views_needed: int = Field(default=1000, ge=1)


class Row(Strict):
    name: str
    measured: dict[str, float]
    missing: list[str]
    zeros: list[str]
    rate: float | None
    cost_per_result: float | None


class Output(Strict):
    rows: list[Row]
    duplicates_dropped: int
    unreadable: list[str]
    verdict: str
    winner: str
    next_test: str


def run(inp: Input, ctx) -> dict:
    table = list(csv.reader(io.StringIO(inp.csv.lstrip("\ufeff"))))
    head = [re.sub(r"\s*\(.*\)", "", h).strip().lower() for h in table[0]]
    where = {k: next((i for i, h in enumerate(head) if h in names), None) for k, names in NAMES.items()}
    who = next((i for i, h in enumerate(head) if h in {"version", "variant", "name", "ad name", "ad", "video"}), None)
    when = next((i for i, h in enumerate(head) if h in {"date", "day", "reporting starts"}), None)
    if who is None or where["views"] is None:
        raise ValueError("The file needs a name column and a views or impressions column.")
    seen, dropped, bad = set(), 0, []
    sums: dict[str, dict[str, float]] = {}
    gaps: dict[str, set[str]] = {}
    for n, r in enumerate(table[1:], 2):
        if not any(c.strip() for c in r):
            continue
        r = r + [""] * (len(head) - len(r))
        if tuple(r) in seen and when is not None:
            dropped += 1
            continue
        seen.add(tuple(r))
        name = r[who].strip() or f"Row {n}"
        total = sums.setdefault(name, {})
        for k, i in where.items():
            if i is None:
                continue
            raw = re.sub(r"[,$£€\s]", "", r[i])
            if raw in {"", "-", "--", "n/a", "N/A"}:
                gaps.setdefault(name, set()).add(k)
            elif re.fullmatch(r"\d+(\.\d+)?", raw):
                total[k] = round(total.get(k, 0) + float(raw), 2)
            else:
                bad.append(f"Row {n}, {k}: {r[i]}")
                gaps.setdefault(name, set()).add(k)
    rows = []
    for name, got in sums.items():
        missing = sorted({k for k in NAMES if k not in got} | gaps.get(name, set()))
        whole = inp.decide_by not in missing and "views" not in missing and got["views"] > 0
        rate = got[inp.decide_by] / got["views"] if whole else None
        cost = round(got["spend"] / got[inp.decide_by], 2) if whole and "spend" not in missing and got[inp.decide_by] else None
        rows.append({"name": name, "measured": got, "missing": missing, "zeros": sorted(k for k, v in got.items() if v == 0), "rate": None if rate is None else round(rate, 5), "cost_per_result": cost})
    rows.sort(key=lambda r: (r["rate"] is None, -(r["rate"] or 0)))
    ready = [r for r in rows if r["rate"] is not None]
    winner = ""
    if len(ready) < 2:
        verdict, nxt = "There are not two versions with complete numbers, so there is nothing to compare.", "Export both versions again with the missing columns."
    elif any(r["measured"]["views"] < inp.views_needed for r in ready):
        least = min(ready, key=lambda r: r["measured"]["views"])
        verdict, nxt = f"Too early. {least['name']} has {least['measured']['views']:,.0f} views and the plan needs {inp.views_needed:,}.", "Keep the same test running. Do not change anything yet."
    else:
        a, b = ready[0], ready[1]
        na, nb, xa, xb = a["measured"]["views"], b["measured"]["views"], a["measured"][inp.decide_by], b["measured"][inp.decide_by]
        p = (xa + xb) / (na + nb)
        z = abs(xa / na - xb / nb) / math.sqrt(p * (1 - p) * (1 / na + 1 / nb)) if 0 < p < 1 else 0
        need = {2: 1.96, 3: 2.39, 4: 2.64}.get(len(ready), 2.81)  # stricter when more versions are compared
        if min(xa, xb) < 5:
            verdict, nxt = f"Fewer than five {inp.decide_by} on one version is too few to trust.", "Let it run longer, or judge by something that happens more often."
        elif z < need:
            verdict, nxt = f"{a['name']} is ahead of {b['name']}, but the gap could be luck.", "Try a bigger difference, such as another opening idea instead of new wording."
        else:
            winner = a["name"]
            verdict, nxt = f"{a['name']} gets more {inp.decide_by} for each view than {b['name']}, and the gap is unlikely to be luck.", f"Keep {a['name']} and test one new thing against it, such as the call to action."
    return {"rows": rows, "duplicates_dropped": dropped, "unreadable": bad, "verdict": verdict, "winner": winner, "next_test": nxt}
