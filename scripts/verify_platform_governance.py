"""Automated governance, registry, CloudFormation, privacy, FounderLoop & evidence checker."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "engine"))


def check(name: str, ok: bool, detail: str = "") -> bool:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    ok_all = True
    # 1. Model registry consistency
    from grounded.creative.model_registry import ModelRegistry
    reg = ModelRegistry()
    s = reg.summary()
    ok_all &= check("Model Registry Valid", s["total"] >= 20, f"{s['total']} models, {s['commercial_ok']} commercial-ok, {s['blocked_commercial']} blocked")

    # 2. Internet-Well register
    iw = json.loads((ROOT / "architecture" / "integrations" / "internet_well_register.json").read_text(encoding="utf-8"))
    ok_all &= check("Internet-Well Register", len(iw["entries"]) >= 20 and len(iw["pinned_commit"]) == 40, f"{len(iw['entries'])} entries pinned @ {iw['pinned_commit'][:7]}")

    # 3. Founder docs present
    founder_files = [
        "CURRENT_STATUS.md", "HOW_IT_WORKS.md", "WHAT_CHANGED.md", "MONTHLY_COSTS.md",
        "VERIFIED_OUTCOMES.md", "REMAINING_BLOCKERS.md", "NEXT_STEPS.md", "AUDIT_TRAIL.md",
    ]
    missing = [f for f in founder_files if not (ROOT / "founder" / f).is_file()]
    ok_all &= check("Founder Documentation Suite", not missing, f"missing={missing}" if missing else "8/8 present")

    # 4. Pinned ComfyUI workflow JSONs valid
    wfs = list((ROOT / "infra" / "aws" / "creative" / "workflows").glob("*.json"))
    valid_wfs = all(json.loads(p.read_text(encoding="utf-8")).get("_meta", {}).get("license") for p in wfs)
    ok_all &= check("Pinned ComfyUI Workflows", len(wfs) >= 5 and valid_wfs, f"{len(wfs)} workflow templates")

    # 5. CloudFormation lint
    cfn_files = sorted(str(p) for p in (ROOT / "infra" / "aws" / "creative").glob("*.yaml"))
    cfn = subprocess.run(["cfn-lint", *cfn_files], capture_output=True, text=True)
    ok_all &= check("CloudFormation Lint", cfn.returncode == 0, f"{len(cfn_files)} stacks clean" if cfn.returncode == 0 else cfn.stdout[:200])

    # 6. FounderLoop check
    fl = subprocess.run([sys.executable, "-I", ".product-framework/loop.py", "check"], cwd=ROOT, capture_output=True, text=True)
    ok_all &= check("FounderLoop Check", fl.returncode == 0, fl.stdout.strip())

    # 7. Benchmark evidence exists
    ev = ROOT / "quality" / "evidence" / "production_benchmarks_2026-12-25.json"
    ok_all &= check("Production Benchmark Evidence", ev.is_file(), str(ev.relative_to(ROOT)))

    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
