# Next Steps

1. Complete Steps 3–7 on branch `feat/creative-production-platform`:
   - AWS IaC extensions (`gpu-worker.yaml`, `orchestration.yaml`, GPU worker daemon, pinned ComfyUI workflows).
   - Full `apps/engine/grounded/creative/` production engine.
   - Isolated `services/byok_gateway/`.
   - Creative Studio web workspace (`apps/creative_studio/`).
   - Execute all 10 real-world production benchmark tests & independent QA.
2. Decide whether to fund a GPU worker. The quota is granted; the worker image is not built.
3. Rebuild and deploy updated Lambda renderer image (includes `motion_studio.py` `apad` fix) using trusted AWS operator role; run ECR scan before promoting.
4. Deploy `orchestration.yaml` and `gpu-worker.yaml` (keeping `DesiredCapacity=0` until first test job).
5. Run first real GPU smoke test with `infra/aws/creative/workflows/ltx_video_fast.json` and `wan22_t2v_draft.json`; record actual GPU timing & cost into `ai/models/registry.json` and `economics/benchmarks/BENCHMARK_MATRIX.md`.
6. Complete legal review before flipping any `conditional` model to commercial default.
