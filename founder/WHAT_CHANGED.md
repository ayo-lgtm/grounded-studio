# What Changed (2026-12-25)

1. **Baseline Fixes (`c0e3345`):**
   - `apps/engine/grounded/net.py`: Added `request_bytes()` (private-only, no proxy, no redirect, bounded bytes).
   - `apps/engine/grounded/creative_video.py`: Delegated HTTP to `grounded.net.request_bytes()` (fixed PR #10 CI `privacy-and-unit` failure).
   - `apps/engine/grounded/motion_studio.py`: Bounded `apad=whole_dur={duration}` (fixed FFmpeg 6.1.1 filter deadlock).
2. **FounderLoop 1.0 & Governance:** Installed 78 FounderLoop template files; created `ai/models/registry.json` (28 models), `architecture/aws/AWS_MIGRATION_AND_GPU_MATRIX.md`, `architecture/integrations/INTERNET_WELL_REGISTER.md` + JSON (27 entries pinned to `5575508`), `product/research/COMPETITIVE_BENCHMARK.md` (22 platforms), `economics/cost-models/UNIT_ECONOMICS.md`, `economics/benchmarks/BENCHMARK_MATRIX.md`, `security/GOVERNANCE_AND_IP.md`, `founder/*.md`, and `scripts/verify_platform_governance.py`.
3. **AWS IaC & GPU Worker:** Added `infra/aws/creative/gpu-worker.yaml`, `orchestration.yaml`, `gpu_worker/{Dockerfile,worker_daemon.py}`, 5 pinned ComfyUI workflows under `infra/aws/creative/workflows/`, `colab_bridge.py`, and `docs/22-colab-optional-compute.md`.
4. **Core Creative Engine (`apps/engine/grounded/creative/`):** Added 15 modules + `apps/engine/tests/test_creative_platform.py`. Fixed 3 dangling fallback IDs caught by `ModelRegistry.validate()` and Pillow 13 deprecation warning.
5. **Isolated BYOK Gateway (`services/byok_gateway/`):** Added AES-256-GCM vault, 13 provider adapters, FastAPI service, and security tests.
6. **Creative Studio Web App (`apps/creative_studio/`):** Added FastAPI server, `web/index.html` (Simple/Pro workstation, mobile header layout fixed after Playwright 390px test), `web/landing.html`, and API + Playwright smoke tests.
7. **Real-World Benchmarks:** Added & ran `quality/tests/run_production_benchmarks.py` generating verified real MP4/WAV/SRT/VTT/ASS/JSON artifacts in `quality/generated-samples/` and `quality/evidence/production_benchmarks_2026-12-25.json`.
