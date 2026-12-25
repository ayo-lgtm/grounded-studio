# What Changed (2026-12-25)

## Pass 1 — Platform Transformation (`c0e3345`, `8ce7313`)
- Fixed PR #10 CI `test_privacy_scan.py` violation (`net.py::request_bytes` + `creative_video.py`) and FFmpeg 6.1.1 `apad` deadlock (`motion_studio.py`).
- Installed FounderLoop 1.0 (78 files); created model registry (`28` models), Internet-Well register (`27` entries @ `5575508`), AWS GPU matrix, competitive benchmark (`22` platforms), unit economics, security/IP governance, and 8 `founder/*.md` guides.
- Built `infra/aws/creative/{gpu-worker.yaml,orchestration.yaml,gpu_worker/*,workflows/*,colab_bridge.py}`, `apps/engine/grounded/creative/*`, `services/byok_gateway/*`, `apps/creative_studio/*`, and executed production benchmarks 01–10.

## Pass 2 — Blocker Fixes, Director's Room UI Redesign & Merge to `main`
- **B-05 Fixed (Inline Chromium Playback):** Added `transcode_webm_preview()` (VP8/Opus) in `audio_engine.py`, wired sibling `*_preview.webm` into `orchestrator.py`, added `?format=webm|mp4` in `apps/creative_studio/server.py`, and switched `<video>` to dual `<source>`. Verified real inline playback in Playwright (`readyState >= 2 && videoWidth > 0 && !error`).
- **B-06 Fixed (Strict Commercial Licensing):** Added `acknowledge_conditional_licenses: bool = False` gate on `GenerationRequest`, `ModelRouter`, and `/api/creative/route`.
- **B-04 Improved (Blender 3D + Neural TTS + Docker):** Installed Blender 4.0.2 and rendered real 3D animated clip `quality/generated-samples/test11_blender_3d.mp4`; wired `active_tts_engine()` + `synthesize_narration()` to prefer staged Kokoro/Piper before `espeak-ng`; copied `ai/models/registry.json` into `Dockerfile` and made `ModelRegistry` path Docker-safe.
- **AWS Deploy Ergonomics:** Added `infra/aws/creative/deploy_all.py` (STS + `L-DB2E81BA` quota check + dry-run deploy sequence).
- **Director's Room Redesign:** Rebuilt `apps/creative_studio/web/{index,landing}.html` to unify with `apps/api/app/room.html` warm obsidian/jade/amber theater language, 4 creator stages (`Direct`, `Cast & Bible`, `Campaigns`, `Pipeline`), Simple ↔ Director progressive disclosure, selectable timeline with real `/split` and `/reorder` endpoints, Budget & Guardrails `<dialog>`, and starter prompt chips. Documented in `product/design/DESIGN_MENTAL_MODEL.md`.
- **CI Parity:** Verified `pyflakes apps tests` clean + `cfn-lint` 6/6 clean + full test sweep + merged to `main`.
