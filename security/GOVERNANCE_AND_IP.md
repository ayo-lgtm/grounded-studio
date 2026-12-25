# Security, Privacy, Rights & Intellectual Property Governance

**Date:** 2026-12-25

## 1. Two-Plane Security Separation
- **Plane A — Confidential Grounded Studio (`apps/`):**
  - Enforced by `apps/engine/tests/test_privacy_scan.py` (never weakened).
  - Default `offline` mode refuses all external & AWS endpoints; `aws-private` allows only allowlisted Bedrock/S3/STS/KMS VPC endpoints.
  - All internal HTTP calls in `apps/` route exclusively through `apps/engine/grounded/net.py` (no proxy, no redirects, bounded bytes).
  - HTML UIs (`apps/api/app/room.html`, `apps/creative_studio/web/*.html`) load zero remote fonts, scripts, images, or CDNs.
- **Plane B — Optional Isolated BYOK Gateway (`services/byok_gateway/`):**
  - Separate process outside `apps/` for non-confidential creative workloads when users explicitly attach their own provider API keys.
  - Never receives confidential briefing documents, spreadsheets, or internal recordings.
  - AES-256-GCM envelope encryption for every stored credential; keys are never returned, logged, or placed in frontend bundles.
  - Strict tenant isolation on every read/execute/revoke call; redacted audit logs record event type, tenant, connection ID, masked suffix (`...xxxx`), cost, and status only.

## 2. Commercial Model Licensing Gate
`apps/engine/grounded/creative/model_registry.py` enforces commercial eligibility before routing:
- **Approved (`commercial_use: true`):** Wan 2.2 (Apache-2.0), FLUX.1-schnell (Apache-2.0), SDXL 1.0 (OpenRAIL++-M), DWPose (Apache-2.0), Depth Anything V2 Small (Apache-2.0), SAM 2 (Apache-2.0), Kokoro-82M (Apache-2.0), Piper (MIT), faster-whisper (MIT), Real-ESRGAN (BSD-3-Clause), RIFE (MIT), FFmpeg (LGPL/GPL external binary), Blender (GPL external binary), Grounded Studio procedural engines.
- **Conditional (`commercial_use: "conditional"`):** LTX-2.3/2.5 (custom license), HunyuanVideo 1.5 (custom AUP + geographic nuances), CogVideoX-5B, LivePortrait (InsightFace sub-model restriction), MuseTalk 1.5 (verify HDTF/sub-models). Flagged by router for explicit acknowledgment.
- **Blocked (`commercial_use: false`):** **FLUX.1-dev** (non-commercial license, clarified June 2025), **MotionClone** (unknown license), **rescript** (PolyForm-NC). Blocked automatically on commercial runs.

## 3. Consent, Likeness, Voice & Asset Authorization
- Uploaded reference videos, photos, documents, and brand assets are treated as **untrusted inputs** (size-checked, sanitized filenames, no shell interpolation, prompt-injection defense separating user/doc text from system instructions).
- Voice cloning & likeness workflows require an explicit recorded authorization/consent flag in `characters.py` and reject unconsented cloning requests.
- No user media is used to train foundation models.
- Advertising studio (`advertising.py`) prohibits fabricated claims, fake customer testimonials, or unverified product specs.

## 4. Operational Controls
- Least-privilege AWS IAM (`worker.yaml`, `gpu-worker.yaml`, `orchestration.yaml`).
- S3 Block Public Access + `aws:SecureTransport: false` Deny policy + SSE-KMS/AES256 encryption.
- Data deletion / project deletion & lifecycle retention rules (`sessions/` 1d, `requests/` 1d, `scratch/` 7d).
- Automated static regression checks via `test_privacy_scan.py` + `scripts/verify_platform_governance.py`.
