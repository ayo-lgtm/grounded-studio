# Grounded Studio — Unit Economics & Cost Model

**Date:** 2026-12-25. Corrected 2027-01-01.  

**Use [`economics/spend`](../spend) for estimates and limits.** It works out costs from dated AWS prices and refuses work that would pass a limit. Corrections to this page on 2027-01-01:

- The GPU quota request is no longer pending, so it is not the blocker. The GPU worker is written and tested without a GPU, and not deployed. Spot prices below cannot be used in Ohio today. No GPU has been launched and no GPU cost has been measured.
- `MaxInstanceLifetime=3600` was never a working limit. AWS accepts 0 or at least 86,400 seconds. `gpu-worker.yaml` now uses two timers instead, one inside the worker and one outside it.
- The old budget rule watched the whole AWS account, and the emergency rule only wrote a log line. Both were removed. `guardrails.yaml` replaces them.
- `budget.py` does not hold its cap when requests arrive together. In a test with a 5 dollar cap, up to eight 5 dollar jobs were accepted at once. `economics/spend/guard.py` fixes this.
- `orchestration.yaml` would add a 1 dollar a month key, so its idle cost is not zero. It is not deployed.
- Commercial API prices below were not rechecked and are not used by the estimator.

**Cost Formula (Implemented in `apps/engine/grounded/creative/router.py` & `budget.py`):**

$$\text{Total Cost} = \text{Compute} + \text{Inference} + \text{Storage} + \text{Rendering} + \text{Data Transfer} + \text{External APIs} + \text{Retries}$$

All idle GPU time, cold-start overhead, and failed generation attempts are attributed to the job ledger — never excluded to inflate savings claims.

## 1. Persistent Fixed Monthly Costs (When Idle)
| Layer | Staging / Minimal Config | Est. Monthly Cost | Notes |
|---|---|---|---|
| GPU Workers (`MinSize=0, DesiredCapacity=0`) | 0 running EC2 GPU instances | **$0.00** | Off by default; not deployed |
| S3 Gateway VPC Endpoint | Free AWS service | **$0.00** | Eliminates NAT Gateway ($32+/mo) |
| Lambda Creative Renderer | Pay-per-invocation | **$0.00** idle | Free tier covers early testing |
| DynamoDB `PAY_PER_REQUEST` | On-demand | **$0.00** idle | Zero provisioned capacity fees |
| SQS FIFO + EventBridge + Budgets | Pay-per-request | **$0.00–$1.00** | Minimal baseline |
| S3 Storage + ECR Container Images | ~5–20 GB staging | **~$0.50–$2.00** | Lifecycle rules expire `sessions/` & `requests/` (1d), `scratch/` (7d) |
| **Total Idle Monthly (without RDS/NAT/GPU)** | | **~$0.50–$3.00/mo** | Compared to **$384/mo** for one always-on `g4dn.xlarge`! |

## 2. Modeled vs Measured Per-Output Economics
*Important Honesty Rule:* Actual GPU inference costs remain **UNMEASURED** because no GPU has been launched. Local CPU procedural rendering + FFmpeg encoding costs are **measured** in `economics/benchmarks/BENCHMARK_MATRIX.md` after running Tests 01–10.

- **Commercial Reference Benchmarks (2026 verified):**
  - Runway Gen-4.5 (Standard $15 / 52s): **~$0.29/sec** ($1.44 per 5s clip).
  - Runway Gen-4 Turbo (Standard $15 / 104s): **~$0.14/sec** ($0.72 per 5s clip).
  - Kling 3.0 API reseller reference: **~$0.13/sec** ($0.65 per 5s clip).
- **Modeled Self-Hosted `g6.xlarge` ($0.8048/hr On-Demand / ~$0.42–$0.61/hr Spot):**
  - LTX-2.3 fp8 (45s runtime / 5s clip): **~$0.010 OD / $0.006 Spot** (excl. cold start & retries); **~$0.025–$0.045** amortized with startup/retries.
  - Wan 2.2 TI2V-5B (180s runtime / 5s clip): **~$0.040 OD / $0.025 Spot**; **~$0.06–$0.11** amortized.
- **Optimization Target:** 50–80% reduction vs commercial APIs **only claimed once measured on real GPU hardware** including failed takes, cold starts, and idle tail.

## 3. FinOps Controls
1. Pre-flight cost estimate & approval gate before any paid execution.
2. Atomic budget reservation in SQLite (`economics/spend/guard.py`). Not yet connected to the app.
3. Idempotency key enforcement — duplicate requests never double-charge.
4. Max retries per stage/scene (default 2) — prevents runaway retry loops.
5. GPU launches off by default, at most one, started by a person, with two time limits (`gpu-worker.yaml`, not deployed).
6. The GPU powers off when its batch ends, so there is no idle time to pay for.
7. Emergency stop (`economics/spend/guard.py`). Not yet connected to the app.
8. Draft-first pipeline: script -> storyboard -> low-res preview -> QA -> final high-res render.
