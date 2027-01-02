# AWS Migration Inventory & GPU Hardware Compatibility Matrix

**Date:** 2026-12-25  
**Primary Region:** `us-east-2` (US East — Ohio)  
**Branch:** `feat/creative-production-platform` (branched from PR #10 `integration/ai-motion-studio` at `f0e9c20`)  
**Environment Notice:** No AWS IAM credentials are mounted in this remote devbox (`~/.aws` absent). All CloudFormation templates and worker daemons are linted and unit-tested locally; live AWS deployment and GPU inference await operator execution with AWS credentials and GPU quota approval.

---

## 1. AWS GPU Service Quota Status (Verified via Gmail 2026-12-25)

| Field | Verified Value |
|---|---|
| Quota status | Granted: 4 on-demand G/VT vCPUs in `us-east-2`. Spot is 0. Read from AWS 2027-01-01 |
| Region | US East (Ohio) (`us-east-2`) |
| Service / Quota | EC2 Instances / **All G and VT instances** (On-Demand) |
| Requested New Limit | **4 vCPUs** |
| Latest AWS Reply | `Fri, 25 Dec 2026 04:36:04 -0800 (PST)` |
| Current Status | **GRANTED** 2026-12-26 for on-demand G/VT; the request is closed |
| Action Required | Approve a GPU budget, then follow `infra/aws/creative/README.md`. Optionally request Spot G/VT quota + `us-east-1` / `us-west-2` backup quota (where `g6.xlarge` Spot prices are lower, e.g. `$0.417–$0.422/hr` in `us-west-2`). |

---

## 2. Phase 1 Migration Inventory

| Component | Existing Implementation | Target Implementation | Status | Blocker | Verification |
|---|---|---|---|---|---|
| **Frontend (Briefings)** | `apps/api/app/room.html` (self-contained offline UI) | S3/CloudFront or ECS Fargate behind internal ALB | Ready locally | Live AWS creds | `apps/api/tests` 33/33 PASS |
| **Frontend (Creative Studio)** | PR #10 `infra/aws/creative/index.html` (1-export editor) + new `apps/creative_studio/web/{index,landing}.html` | Private S3 + signed session / ECS Fargate | Implemented locally; PR #10 staged | Live AWS creds for new app | Playwright + API integration tests (Step 6) |
| **Backend (Briefing API)** | `apps/api/` (FastAPI + Postgres + Redis + socket guard) | ECS Fargate (private subnet, no public IP) | Complete locally | Live RDS/ElastiCache deployment | 33/33 unit tests PASS |
| **Backend (Creative Director)** | PR #10 `infra/aws/creative/director.py` + `director.yaml` | Lambda + S3 event trigger (`requests/`) | Deployed in PR #10 staging | Inline video preview unverified in headless Chromium | `test_creative_director.py` PASS + `cfn-lint` clean |
| **Authentication** | OIDC / SSO-proxy / dev mode in `apps/api/app/auth.py` | Amazon Cognito or company OIDC + IAM operator role | Complete locally | Company IdP / Cognito wiring | `test_auth.py` PASS |
| **Database** | Postgres 16 + pgvector (`schema/schema.sql`) + SQLite for creative engine local state | Aurora Serverless v2 / RDS Postgres (briefings) + DynamoDB `PAY_PER_REQUEST` (`orchestration.yaml`) | IaC complete | Live AWS deploy | `cfn-lint` clean |
| **Storage** | MinIO (offline) / S3 VPC endpoint (`foundation.yaml`, `infra/aws/terraform/storage.tf`) | Amazon S3 (AES-256 / SSE-KMS, Block Public Access, lifecycle rules) | Deployed in PR #10 staging | None for staging | `cfn-lint` clean |
| **AI Reasoning** | `apps/engine/grounded/providers/bedrock.py` (Nova Lite/Pro/Micro/Premier) | Amazon Bedrock via private VPC endpoint | Complete locally | Live IAM role + VPC endpoint | `test_providers.py` PASS |
| **Video Generation (GPU)** | PR #9 `creative_video.py` (fixed to use `grounded.net`) + `gpu-worker.yaml` + `gpu_worker/run_job.py` (Wan 2.2 14B) | One g6e.xlarge per run, started by a person, deleted at the end | Written and tested without a GPU | **Never run on a GPU, no approved GPU budget** | `test_gpu_worker.py`, `test_creative_video.py`, `test_creative_reference.py`, `cfn-lint` |
| **Video Rendering (CPU)** | PR #10 `infra/aws/creative/handler.py` (Alpine Lambda, pilot5 ECR 0 findings) + `motion_studio.py` (`apad` fix) | AWS Lambda container (3008MB, 3072MB ephemeral, VPC S3 endpoint) | Deployed in PR #10 staging; deadlock fixed | Re-build ECR image with `apad` fix | `test_creative_aws.py` + `test_motion_studio.py` PASS |
| **Orchestration** | New `apps/engine/grounded/creative/orchestrator.py` (35 stages) + `infra/aws/creative/orchestration.yaml` | AWS Step Functions + SQS FIFO + DLQ + DynamoDB | Complete locally; IaC ready | Live AWS deploy | `cfn-lint` clean + local E2E Test 10 |
| **BYOK Gateway** | New isolated `services/byok_gateway/` (AES-256-GCM vault, tenant isolation, audit log) | Isolated ECS Fargate service + AWS KMS CMK | Complete locally | External provider API keys for live calls | Loopback E2E Test 08 + unit tests |
| **Monitoring & FinOps** | `logging.tf` + `orchestration.yaml` (AWS Budgets + EventBridge suspend) + `budget.py` | CloudWatch Logs (7-day retention), CloudTrail, AWS Budgets, app-level kill switch | Complete locally; IaC ready | Live AWS deploy | Test 09 + `cfn-lint` clean |

---

## 3. 4-vCPU AWS GPU Hardware Compatibility Matrix

Because the quota is **4 On-Demand G/VT vCPUs** in `us-east-2`, only single-GPU **`.xlarge` (4 vCPU)** instances can launch simultaneously under that quota (1 instance at a time).

| Instance | GPU & VRAM | System RAM | `us-east-2` On-Demand | Spot (ref.) | Fits 4 vCPU Quota? | Viable Models | NOT Viable / Notes |
|---|---|---|---|---|---|---|---|
| **`g4dn.xlarge`** | 1× NVIDIA T4 (**16 GB** GDDR6) | 16 GiB | ~$0.526/hr | ~$0.218/hr (us-east-1 ref) | **YES** (4 vCPUs) | FLUX.1-schnell (fp8), SDXL, LTX-Video-2B, CogVideoX-5B (int8), DWPose, Depth Anything V2 Small, SAM 2, MuseTalk 1.5, Kokoro-82M, faster-whisper, Real-ESRGAN, RIFE | No bf16 native acceleration; Wan 2.2 A14B will OOM |
| **`g5.xlarge`** | 1× NVIDIA A10G (**24 GB** GDDR6) | 16 GiB | ~$1.006/hr | ~$0.40–$0.55/hr | **YES** (4 vCPUs) | All above + **Wan 2.2 TI2V-5B**, LTX-2.3 (fp8), FLUX.1-schnell (bf16), LivePortrait, ACE-Step 1.5 | Wan 2.2 A14B needs heavy CPU offload & 16GB RAM is tight |
| **`g6.xlarge`** | 1× NVIDIA L4 (**24 GB** GDDR6, 22.35 GiB usable) | 16 GiB | **$0.8048/hr** | **$0.415–$0.607/hr** | **YES** (4 vCPUs) | **Recommended default**: best price/perf for **Wan 2.2 TI2V-5B**, **LTX-2.3 fp8**, **FLUX.1-schnell**, **DWPose**, **MuseTalk**, **Kokoro-82M** | Full bf16 HunyuanVideo 1.5 & Wan 2.2 A14B require larger VRAM |
| **`g6e.xlarge`** | 1× NVIDIA L40S (**48 GB** GDDR6, 44.7 GiB usable) | 32 GiB | **$1.8610/hr** (us-east-1 ref) | ~$1.577/hr (us-east-1 ref) | **YES** (4 vCPUs) | **Best quality under 4 vCPU quota**: **Wan 2.2 T2V/I2V-A14B (fp8)**, Mochi 1 (fp8), HunyuanVideo 1.5 (tight fp8), fast LTX-2.3 | Higher hourly rate; verify `us-east-2` AZ capacity before switching |
| `g6.2xlarge` / `g5.2xlarge` | 1× L4 / A10G (24 GB) | 32 GiB | ~$0.978/hr (`g6.2xlarge`) | ~$0.466/hr | **NO** (8 vCPUs > 4) | Requires follow-up quota increase to 8+ vCPUs | Recommended Phase 2 upgrade for RAM-heavy offloading |

*Pricing sources verified 2026-12-25 via web search (`instances.vantage.sh`, `doit.com`, `devzero.io`, `aws.amazon.com/ec2/pricing`). Verify exact regional quotes in AWS Pricing Calculator before committing.*

---

## 4. Service Boundaries & Cost-Control Architecture

1. **Control Plane vs GPU Plane:** Control plane (`API`, `Director`, `DynamoDB`, `SQS`, `Step Functions`, `S3`) runs with zero idle GPU expense. There is no GPU group or queue: a person starts one run, and `Enabled=false` removes the permission to start any.
2. **Hard Lifetimes:** the worker powers off when its job ends, a timer set as it starts powers it off after `MaxRunMinutes` (60 unless changed), and a state machine terminates it from outside about 3 minutes later.
3. **No NAT Gateway / No Idle ALB:** Staging uses S3 Gateway VPC Endpoint (free) + private Lambda; GPU worker pulls models via S3 VPC endpoint with no NAT Gateway hourly fee.
4. **Confidential Isolation:** `apps/` (briefing studio + creative engine) remains 100% air-gappable and passes `test_privacy_scan.py`. Optional external API keys live strictly in `services/byok_gateway/`.

---

## 5. Disaster Recovery & Rollback Plan

- **Lambda Renderer Rollback:** Restore previous **clean** ECR digest (`pilot5` had 0 ECR findings; earlier images MUST NOT be used per PR #10). Disable invocation or revert `WORKER` env var in `director.yaml`.
- **GPU Worker Rollback:** Redeploy `gpu-worker.yaml` with `Enabled=false` so nothing can start, and terminate a running instance in the EC2 console. Models are kept for 14 days and results for 30.
- **Database / State Recovery:** DynamoDB PITR enabled on production ledger/run tables; S3 versioning enabled on master media bucket; SQLite local orchestrator checkpoints every stage atomically.
- **Stack Removal Order:** Clear `Director` param in `foundation.yaml` before deleting `director.yaml`; retain `Media` S3 bucket (`DeletionPolicy: Retain`).
