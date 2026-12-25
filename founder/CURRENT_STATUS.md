# Grounded Studio — Current Status

**Last Updated:** 2026-12-25 (merged to `main` via `feat/creative-production-platform`)  
**Governance:** FounderLoop 1.0 (`MY-PRODUCT.html`) + `scripts/verify_platform_governance.py`  
**UI Design Model:** **The Director's Room** ([`product/design/DESIGN_MENTAL_MODEL.md`](../product/design/DESIGN_MENTAL_MODEL.md)) — warm obsidian/jade/amber glass theater matching `apps/api/app/room.html`

## Completed Capabilities
- **PR #10 CI & Runtime Fixes:** `creative_video.py` routed through `grounded.net.request_bytes()` (privacy scan 7/7 PASS); `motion_studio.py` unbounded `apad` deadlock fixed for FFmpeg 6.1.1; `pyflakes` CI check clean.
- **Core Creative Engine (`apps/engine/grounded/creative/`):** 35 checkpointed stages, 15 states, 28-model registry with **strict commercial license enforcement by default**, 8-mode router + NL budget solver, FinOps `BudgetLedger` + kill switch, `CharacterBible` + continuity checker, 21 camera moves + 12-principle choreography, articulated 2D animator + motion retargeter, neural-first TTS (`Kokoro`/`Piper` → `eSpeak NG`) + procedural Foley + `-14 LUFS` + SRT/VTT/ASS captions + **VP8/Opus WebM preview transcoding**, multi-track timeline (`split`, `reorder`, localized NL edits, undo/redo), false-animation QA detector, advertising & shorts studios, and 18-node DAG workflows.
- **Real Blender 3D Verified:** Blender 4.0.2 headless render (`--factory-startup --disable-autoexec`) produced `quality/generated-samples/test11_blender_3d.mp4` (`24,248 bytes`).
- **Director's Room Studio UI (`apps/creative_studio/`):** 4 creator stages (`Direct`, `Cast & Bible`, `Campaigns`, `Pipeline`), Simple ↔ Director Mode switch, clickable Budget & Guardrails `<dialog>`, dual-codec WebM/MP4 inline playback verified in Playwright Chromium at `1440×900` and `390×844`.
- **AWS IaC (`infra/aws/creative/`):** `foundation.yaml`, `build.yaml`, `worker.yaml`, `director.yaml`, scale-to-zero `gpu-worker.yaml`, `orchestration.yaml`, `gpu_worker/`, 5 pinned ComfyUI workflows, `colab_bridge.py`, and `deploy_all.py` quota/deploy CLI. All 6 CloudFormation stacks pass `cfn-lint`.
- **Isolated BYOK Gateway (`services/byok_gateway/`):** AES-256-GCM encryption, tenant isolation, redacted audit log, spend caps, rotation, disable, revocation, 13 provider contracts + verified loopback test provider.
- **Open External Blockers:** AWS GPU Quota Case **`179820197800523`** (4 On-Demand G/VT vCPUs, `us-east-2`, PENDING), no live AWS/BYOK credentials in devbox, and neural TTS/ASR weight staging. See `founder/REMAINING_BLOCKERS.md`.
