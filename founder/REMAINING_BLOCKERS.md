# Remaining Blockers

**2027-01-01:** the current list is in [the handoff](HANDOFF.md). The tables below are kept as a dated record.

**Last Updated:** 2026-12-25 (post blocker-fix & Director's Room redesign)

## Resolved in This Pass
| ID | Former Blocker | Resolution | Verification |
|---|---|---|---|
| **B-05** | Headless Chromium could not decode H.264 MP4 inline | Added VP8/Opus WebM preview (`transcode_webm_preview`) + dual `<source>` `<video>` player + `/media?format=webm` endpoint | Playwright Chromium `readyState >= 2 && videoWidth > 0 && !error` |
| **B-06** | Conditional-license models allowed without explicit opt-in | Added `acknowledge_conditional_licenses: bool = False` gate on `GenerationRequest`, `ModelRouter`, and `/api/creative/route` (blocks conditional & non-commercial models by default) | `test_conditional_license_blocked_by_default_and_allowed_on_ack` + API test |
| **B-04 (partial)** | Blender binary missing & creative TTS ignored staged neural engines | Installed Blender 4.0.2 & verified real 3D render (`test11_blender_3d.mp4`); wired `active_tts_engine()` + `synthesize_narration()` to prefer staged Kokoro/Piper before `espeak-ng`; copied `ai/models/registry.json` into `Dockerfile` | `test_real_blender_3d_render` + `test_tts_engine_and_webm_preview` |

## Still Open (External / Authorization Required)
| ID | Blocker | Type | Impact | Exact Resolution Path |
|---|---|---|---|---|
| **B-01** | **GPU worker and GPU budget** (the quota of 4 on-demand G/VT vCPUs is granted) | Owner budget, then build work | Cannot launch live EC2 GPU (`g4dn/g5/g6/g6e`) for Wan 2.2 / LTX / FLUX inference yet | Approve a GPU budget, build the worker image, then run `python3 infra/aws/creative/deploy_all.py --check-aws` |
| **B-02** | **No AWS IAM Credentials in Devbox** (`~/.aws` absent) | Authorization / Env | Cannot run live `cloudformation deploy` or rebuild ECR Lambda image from this VM | Operator runs `infra/aws/creative/deploy_all.py` with scoped AWS IAM profile |
| **B-03** | **No External Paid BYOK API Keys in Devbox** | Authorization / Secrets | Live SaaS provider calls untested (loopback E2E verified) | Add user keys via isolated `services/byok_gateway/` |
| **B-04 (remaining)** | **Kokoro-82M / faster-whisper Neural Weights** | Environment | Local devbox uses `espeak-ng` fallback until ONNX/CTranslate2 weights are staged | Pre-stage via `infra/install-local-models.sh` or S3 model cache |
