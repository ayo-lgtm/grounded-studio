"""Results from CSV files. Keeps measured numbers, estimates, missing values and real zeros apart."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from datetime import date
from typing import Any

from . import builder, presets
from .service import Campaigns

SCHEMA = """
CREATE TABLE IF NOT EXISTS cmp_imports(sha TEXT NOT NULL, campaign_id TEXT NOT NULL, name TEXT NOT NULL, at TEXT NOT NULL, report TEXT NOT NULL,
  PRIMARY KEY(sha, campaign_id));
CREATE TABLE IF NOT EXISTS cmp_results(campaign_id TEXT NOT NULL, platform TEXT NOT NULL, item TEXT NOT NULL, starts TEXT NOT NULL, ends TEXT NOT NULL,
  origin TEXT NOT NULL, post_id TEXT, currency TEXT NOT NULL, metrics TEXT NOT NULL, evidence TEXT NOT NULL, source TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY(campaign_id, platform, item, starts, ends, origin));
"""
ALIASES = {
    "item": ["post id", "media id", "video id", "ad id", "permalink", "post url", "video link", "utm content", "utm_content", "content", "id"],
    "starts": ["date", "day", "start date", "reporting starts", "date start", "from"],
    "ends": ["end date", "reporting ends", "date stop", "to"],
    "impressions": ["impressions"], "views": ["views", "video views", "plays"], "reach": ["reach", "accounts reached", "unique viewers"],
    "watch_seconds": ["watch time seconds", "total watch time seconds"], "average_watch_seconds": ["average watch time", "average watch time seconds", "avg watch time"],
    "completions": ["completions", "video plays at 100", "watched full video", "completed views"], "retention_3s": ["3 second views", "3 second video plays"],
    "likes": ["likes"], "comments": ["comments"], "saves": ["saves", "saved"], "shares": ["shares"],
    "clicks": ["clicks", "link clicks", "website clicks"], "conversions": ["conversions", "results", "purchases", "sign ups", "leads"],
    "spend": ["spend", "amount spent", "cost"], "revenue": ["revenue", "purchase value", "conversion value"],
}
METRICS = [k for k in ALIASES if k not in {"item", "starts", "ends"}]
AVERAGES = {"average_watch_seconds"}
UNIQUE = {"reach"}
GOALS = {"traffic": ("clicks", ("impressions", "views")), "leads": ("conversions", ("clicks",)), "sales": ("conversions", ("clicks",)),
         "awareness": ("completions", ("views", "impressions")), "engagement": ("saves+shares", ("reach", "views", "impressions"))}
ORDER = ["opening", "length", "cover", "call to action"]
MAX_BYTES, MAX_ROWS = 10 * 1024 * 1024, 50_000


def header(text: str) -> tuple[str, str, bool]:
    """Normalise a column name, and pull out a currency and an 'estimated' mark."""
    raw = text.strip().lower()
    cur = re.search(r"\b(usd|gbp|eur|cad|aud|nzd|zar|ngn)\b", raw)
    est = bool(re.search(r"\best(?:imated|\.)?(?!\w)", raw))
    norm = re.sub(r"\best(?:imated|\.)?(?!\w)|\((?:usd|gbp|eur|cad|aud|nzd|zar|ngn)\)", " ", raw)
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", norm)).strip()
    return norm, cur.group(1).upper() if cur else "", est


def number(text: str, estimated: bool = False) -> dict[str, Any]:
    """A value with its kind. Blank is missing, never zero. Rounded figures such as 1.2K are estimates."""
    s = text.strip()
    if s.lower() in {"", "-", "–", "—", "n/a", "na", "null", "none", "--", "not available"}:
        return {"kind": "missing", "value": None}
    est = estimated or s[0] in "~≈<>"
    body = re.sub(r"^[~≈<>]\s*|^[$£€₦]\s*", "", s)
    scale = 1
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kKmM])", body):
        body, scale, est = m.group(1), {"k": 1000, "m": 1_000_000}[m.group(2).lower()], True
    if not re.fullmatch(r"\d+(\.\d+)?|\d{1,3}(,\d{3})+(\.\d+)?", body):
        raise ValueError(f"“{s}” is not a number this can read safely")
    return {"kind": "estimated" if est else "measured", "value": round(float(body.replace(",", "")) * scale, 6)}


def day(text: str) -> str:
    s = text.strip()[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        raise ValueError(f"“{text.strip()}” is not a clear date. Use year-month-day, like 2027-01-05") from None


class Results:
    def __init__(self, svc: Campaigns):
        self.svc, self.store = svc, svc.store
        with self.store.lock:
            self.store.db.executescript(SCHEMA)
            self.store.db.commit()

    def _owner(self, cid: str, item: str) -> str | None:
        for r in self.store.all("SELECT id,doc FROM cmp_posts WHERE campaign_id=?", cid):
            if item == r["id"] or item.endswith(r["id"][4:10]) and item.startswith(json.loads(r["doc"])["variant_id"]):
                return r["id"]
            if self.store.one("SELECT 1 FROM cmp_log WHERE post_id=? AND what='Posted by hand' AND instr(detail,?)>0", r["id"], item) and len(item) > 7:
                return r["id"]
        return None

    def import_csv(self, cid: str, data: bytes, *, name: str, platform: str, currency: str = "", revenue_evidence: str = "", match: dict[str, str] | None = None,
                   origin: str = "file") -> dict[str, Any]:
        """Add a file of results. The same file is ignored; a corrected row replaces the old one and is reported."""
        self.svc.campaign(cid)
        if platform not in {p["platform"] for p in presets.DATA["presets"].values()}:
            raise ValueError("Say which platform this file came from.")
        if len(data) > MAX_BYTES:
            raise ValueError("The file is larger than 10 MB.")
        sha = hashlib.sha256(data + platform.encode()).hexdigest()
        if self.store.one("SELECT 1 FROM cmp_imports WHERE sha=? AND campaign_id=?", sha, cid) and not match:
            return {"added": 0, "same": 0, "corrected": 0, "errors": [], "ignored_columns": [], "unmatched": [], "already_imported": True}
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Save the file as CSV UTF-8 and try again.") from None
        rows = csv.reader(io.StringIO(text))
        try:
            heads = [header(h) for h in next(rows)]
        except StopIteration:
            raise ValueError("The file is empty.") from None
        cols: dict[str, int] = {}
        for field, names in ALIASES.items():
            for n in names:
                hit = next((i for i, h in enumerate(heads) if h[0] == n), None)
                if hit is not None:
                    cols[field] = hit
                    break
        if "item" not in cols or "starts" not in cols:
            raise ValueError("The file needs a column that identifies the post, such as Post ID, and a Date column.")
        metrics = [m for m in METRICS if m in cols]
        if not metrics:
            raise ValueError("No results columns were recognised in this file.")
        money = next((heads[cols[m]][1] for m in ("spend", "revenue") if m in cols and heads[cols[m]][1]), "") or currency.upper()
        if ("spend" in cols or "revenue" in cols) and not money:
            raise ValueError("Say which currency the money columns use.")
        report: dict[str, Any] = {"added": 0, "same": 0, "corrected": 0, "errors": [], "ignored_columns": [h[0] for i, h in enumerate(heads) if i not in cols.values() and h[0]],
                                  "unmatched": [], "already_imported": False}
        seen: dict[tuple[str, str, str], str] = {}
        at = self.svc.stamp()
        with self.store.tx() as db:
            for n, row in enumerate(rows, 2):
                if n > MAX_ROWS:
                    raise ValueError(f"The file has more than {MAX_ROWS} rows.")
                if not any(x.strip() for x in row):
                    continue
                try:
                    if len(row) != len(heads):
                        raise ValueError("this row has a different number of columns")
                    item = row[cols["item"]].strip().rstrip("/")
                    if not item:
                        raise ValueError("no post is named")
                    starts = day(row[cols["starts"]])
                    ends = day(row[cols["ends"]]) if "ends" in cols and row[cols["ends"]].strip() else starts
                    if ends < starts:
                        raise ValueError("it ends before it starts")
                    values = {m: number(row[cols[m]], heads[cols[m]][2]) for m in metrics}
                except ValueError as exc:
                    report["errors"].append({"row": n, "text": str(exc)})
                    continue
                body = json.dumps(values, sort_keys=True)
                if (prev := seen.setdefault((item, starts, ends), body)) != body:
                    report["errors"].append({"row": n, "text": "the same post and dates appear twice in this file with different numbers"})
                    continue
                owner = (match or {}).get(item) or self._owner(cid, item)
                if owner and not db.execute("SELECT 1 FROM cmp_posts WHERE id=? AND campaign_id=?", (owner, cid)).fetchone():
                    raise KeyError("That post is not in this campaign.")
                if not owner and item not in report["unmatched"]:
                    report["unmatched"].append(item)
                key = (cid, platform, item, starts, ends, origin)
                old = db.execute("SELECT metrics,post_id,currency,evidence FROM cmp_results WHERE campaign_id=? AND platform=? AND item=? AND starts=? AND ends=? AND origin=?", key).fetchone()
                if old and (old["metrics"], old["post_id"], old["currency"], old["evidence"]) == (prev, owner, money, revenue_evidence):
                    report["same"] += 1
                    continue
                report["corrected" if old else "added"] += 1
                db.execute("INSERT OR REPLACE INTO cmp_results VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (*key, owner, money, body, revenue_evidence.strip()[:500], name[:200], at))
            if not report["errors"]:
                db.execute("INSERT OR REPLACE INTO cmp_imports VALUES(?,?,?,?,?)", (sha, cid, name[:200], at, json.dumps(report)))
        return report

    def summary(self, cid: str, origin: str = "file") -> dict[str, Any]:
        """Totals per variant and platform. A total is only as good as its weakest part, and says so."""
        rows = self.store.all("SELECT * FROM cmp_results WHERE campaign_id=? AND origin=? ORDER BY starts", cid, origin)
        groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        notes, unmatched = [], set()
        by_item: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in rows:
            by_item.setdefault((r["platform"], r["item"]), []).append({**r, "metrics": json.loads(r["metrics"])})
        for (platform, item), rs in by_item.items():
            kept: list[dict[str, Any]] = []
            for r in sorted(rs, key=lambda x: (date.fromisoformat(x["starts"]) - date.fromisoformat(x["ends"])).days):
                if any(r["starts"] <= k["ends"] and k["starts"] <= r["ends"] for k in kept):
                    notes.append(f"{item}: {r['starts']} to {r['ends']} overlaps a longer period, so it was not counted twice.")
                else:
                    kept.append(r)
            if not kept[0]["post_id"]:
                unmatched.add(item)
                continue
            variant = json.loads(self.store.one("SELECT doc FROM cmp_posts WHERE id=?", kept[0]["post_id"])["doc"])["variant_id"]
            for r in kept:
                groups.setdefault((variant, platform, r["currency"]), []).append(r)
        out = [{"variant": v, "platform": p, "currency": cur, "posts": len({r["post_id"] for r in rs}), **self._total(rs)} for (v, p, cur), rs in sorted(groups.items())]
        return {"origin": origin, "groups": out, "notes": notes, "unmatched": sorted(unmatched), "label": "Simulated. Not real results." if origin == "simulator" else "Imported from files"}

    def _total(self, rs: list[dict[str, Any]]) -> dict[str, Any]:
        t: dict[str, Any] = {}
        for m in METRICS:
            got = [r["metrics"][m] for r in rs if m in r["metrics"]]
            have = [g for g in got if g["kind"] != "missing"]
            if not have:
                t[m] = {"kind": "missing", "value": None}
            elif m in UNIQUE | AVERAGES and len(rs) > 1:
                t[m] = {"kind": "missing", "value": None, "note": "This cannot be added up across posts or periods."}
            elif len(have) < len(rs):
                t[m] = {"kind": "partial", "value": sum(g["value"] for g in have), "note": f"{len(rs) - len(have)} of {len(rs)} rows had no figure."}
            else:
                t[m] = {"kind": "estimated" if any(g["kind"] == "estimated" for g in have) else "measured", "value": sum(g["value"] for g in have)}
        if t["revenue"]["value"] is not None and not all(r["evidence"] for r in rs):
            t["revenue"] = {"kind": "unevidenced", "value": t["revenue"]["value"], "note": "Say where the revenue figure came from before relying on it."}

        def rate(top: str, bottom: str) -> dict[str, Any]:
            a, b = t[top], t[bottom]
            if {a["kind"], b["kind"]} - {"measured", "estimated"} or not b["value"]:
                return {"kind": "missing", "value": None}
            return {"kind": "estimated" if "estimated" in (a["kind"], b["kind"]) else "measured", "value": round(a["value"] / b["value"], 6)}

        rates = {"click_rate": rate("clicks", "impressions"), "completion_rate": rate("completions", "views"), "conversion_rate": rate("conversions", "clicks"),
                 "cost_per_result": rate("spend", "conversions"), "cost_per_click": rate("spend", "clicks"), "return_on_spend": rate("revenue", "spend")}
        return {"metrics": t, "rates": rates}

    def recommend(self, cid: str) -> dict[str, Any]:
        """Suggest the next creative test. Says so plainly when the evidence is too thin."""
        c = self.svc.campaign(cid)["doc"]
        goal, bases = GOALS[c["goal"]]
        variants = {v["id"]: v for v in builder.variants(c)}
        control = next(v["id"] for v in variants.values() if v["control"])
        groups = self.summary(cid)["groups"]
        out, thin = [], []
        for g in groups:
            v = variants.get(g["variant"])
            if not v or v["control"] or len(v["changes"]) != 1:
                continue
            base = next((x for x in groups if x["variant"] == control and x["platform"] == g["platform"]), None)
            name = f"{v['changes'][0]['variable']} ({v['changes'][0]['to']}) on {g['platform']}"
            if not base:
                thin.append(f"{name}: there are no results for the control to compare with.")
                continue

            def pair(x: dict[str, Any], bottom: str) -> tuple[float, float] | None:
                parts = [x["metrics"][m] for m in goal.split("+")] + [x["metrics"][bottom]]
                return (sum(p["value"] for p in parts[:-1]), parts[-1]["value"]) if all(p["kind"] == "measured" for p in parts) else None

            picked = next(((b, pair(g, b), pair(base, b)) for b in bases if pair(g, b) and pair(base, b)), None)
            if not picked:
                thin.append(f"{name}: {goal.replace('+', ' and ')} was not fully measured for both versions.")
                continue
            bottom, (a, n), (b, m) = picked
            need = 100 if bottom == "clicks" else 1000
            if min(n, m) < need or a + b < 20 or a > n or b > m:
                thin.append(f"{name}: too few {bottom} or results so far. Each version needs at least {need} {bottom}.")
                continue
            p = (a + b) / (n + m)
            se = math.sqrt(p * (1 - p) * (1 / n + 1 / m))
            z = (a / n - b / m) / se if se else 0.0
            out.append({"variant": g["variant"], "variable": v["changes"][0]["variable"], "to": v["changes"][0]["to"], "platform": g["platform"], "measure": f"{goal} per {bottom}",
                        "version": round(a / n, 5), "control": round(b / m, 5), "samples": [n, m], "chance": round(math.erfc(abs(z) / math.sqrt(2)), 4)})
        # several versions are compared with one control, so each needs stronger evidence than a single test would
        bar = 0.05 / max(1, len(out))
        clear = [x for x in out if x["chance"] < bar]
        caution = "These posts were not shown to random halves of one audience, so timing and audience may explain part of the difference."
        if not clear:
            return {"enough": False, "next": "Keep the current versions running, or repeat them on similar days. Do not pick a winner yet.", "why": thin or ["No version is clearly different from the control."],
                    "comparisons": out, "caution": caution}
        best = max(clear, key=lambda x: x["version"] - x["control"])
        tried = {x["variable"] for x in clear}
        following = next((v for v in ORDER if v not in tried), "offer")
        if best["version"] > best["control"]:
            text = f"Use the {best['variable']} “{best['to']}” as the new control on {best['platform']}. Next, change only the {following}."
        else:
            text = f"Keep the original {best['variable']} on {best['platform']}. Next, change only the {following}."
        return {"enough": True, "next": text, "why": thin, "comparisons": out, "caution": caution}
