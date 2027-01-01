"""A private briefing from a made-up workbook and memo, made twice: as first written, and after one number changes.

    python -m grounded.briefing_demo --out some/folder

Everything runs on this computer. The sources are invented. The run fails if the changed number does not reach
every place that depends on it, if anything else changes, or if a claim the sources do not support gets in.
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

from .compile_deck import cell_index
from .dispatch import SourceBundle, SourceDoc, compile_bundle
from .grounding import check_rewrite
from .ingest_workbook import parse_workbook
from .qa import validate_script
from .render_deck import render_deck
from .render_video import render_narrated_video, spoken_text
from .sources import normalize

TITLE = "Northwind Fulfilment: Week 32 (sample data)"
MEMO = (b"# Week 32 operations memo (sample)\n\nThe Reno site cleared its returns backlog on Tuesday.\n\n"
        b"Risk: peak-season hiring is two weeks behind plan.\n\nApprove the overtime budget for week 33.")
ROWS = [("Net revenue", 4820000, 4510000, 4600000, '"$"#,##0'), ("Gross margin", 0.412, 0.405, 0.42, "0.0%"),
        ("Orders shipped", 15200, 14100, 15000, "#,##0"), ("On-time delivery", 0.951, 0.962, 0.95, "0.0%")]
CHANGED = {"Orders shipped": 14650}  # was above the target, is now below it
UNSUPPORTED = ("Net revenue is $5,100,000, $500,000 above the $4,600,000 target.",
               "Net revenue is $4,820,000, $220,000 above the $4,600,000 target because of the new pricing.")


def workbook(changes: dict[str, float] | None = None) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "KPI"
    sheet.append([TITLE])
    sheet.append(["Metric", "This week", "Last week", "Target"])
    for label, now, before, target, shape in ROWS:
        sheet.append([label, (changes or {}).get(label, now), before, target])
        for col in "BCD":
            sheet[f"{col}{sheet.max_row}"].number_format = shape
    for name, head, line in (("Risks", "Risk", "West-region carrier capacity is tight through week 34."),
                             ("Asks", "Ask", "Approve two weekend shifts at the Reno site.")):
        extra = book.create_sheet(name)
        extra.append([head, "Primary"])
        extra.append([line, "yes"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def compiled(data: bytes) -> dict[str, Any]:
    memo = normalize("memo.md", MEMO).document
    return compile_bundle(skill_id="weekly-ops-review", title=TITLE, bundle=SourceBundle(
        workbook=data, workbook_asset="finance-pack.xlsx", documents=[SourceDoc("ops-memo.md", "document", memo)]))


def changed_beats(a: dict[str, Any], b: dict[str, Any]) -> list[int]:
    if len(a["beats"]) != len(b["beats"]):
        raise ValueError("the two versions do not have the same slides")
    return [x["ord"] for x, y in zip(a["beats"], b["beats"]) if x != y]


def refused(script: dict[str, Any], data: bytes) -> list[dict[str, str]]:
    """Put each unsupported sentence on the revenue slide and collect why it is turned away."""
    cells, out = cell_index(parse_workbook(data)), []
    for line in UNSUPPORTED:
        tampered = copy.deepcopy(script)
        beat = next(b for b in tampered["beats"] if b["text"].startswith("Net revenue"))
        verdict = check_rewrite(beat["text"], line)
        beat["text"] = line
        reasons = ([] if verdict.ok else [verdict.reason]) + validate_script(tampered, cells=cells)
        if not reasons:
            raise ValueError(f"an unsupported claim was accepted: {line}")
        out.append({"sentence": line, "refused_because": reasons[0]})
    return out


def run(out: Path, *, video: bool = True, speak: Callable[[str, Path], Path] | None = None) -> dict[str, Any]:
    first, second = workbook(), workbook(CHANGED)
    scripts = {"before": compiled(first), "after": compiled(second)}
    report: dict[str, Any] = {"sources": "Invented for this demonstration", "change": CHANGED,
                              "changed_slides": changed_beats(scripts["before"], scripts["after"]), "refused": refused(scripts["after"], second)}
    old, new = "15,200", "14,650"
    for name, data in (("before", first), ("after", second)):
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "finance-pack.xlsx").write_bytes(data)
        (folder / "ops-memo.md").write_bytes(MEMO)
        (folder / "script.json").write_text(json.dumps(scripts[name], indent=2), encoding="utf-8")
        render_deck(scripts[name], folder / "deck.html")
        if video:
            report[name] = {"seconds": render_narrated_video(scripts[name], folder, speak)["duration_ms"] / 1000, "narrated": speak is not None}
        for made in ["deck.html"] + (["captions.vtt"] if video else []):
            words = (folder / made).read_text(encoding="utf-8")
            good, stale = (old, new) if name == "before" else (new, old)
            if good not in words or stale in words:
                raise ValueError(f"{name}/{made} does not match its workbook")
    report["said"] = {k: [spoken_text(s, b) for b in s["beats"] if b["ord"] in report["changed_slides"]] for k, s in scripts.items()}
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def local_speaker(cache: Path) -> Callable[[str, Path], Path]:
    """The studio's own on-device voice. It never falls back to an online one."""
    from .production import voice

    def speak(text: str, dest: Path) -> Path:
        take = voice.speak([text], None, 0, {}, cache)[0]
        return Path(shutil.copyfile(take["wav"], dest))
    return speak


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--out", type=Path, required=True)
    args.add_argument("--silent", action="store_true", help="captions only, no narration")
    opts = args.parse_args()
    made = run(opts.out, speak=None if opts.silent else local_speaker(opts.out / "voice"))
    json.dump(made, sys.stdout, indent=2)
