Last recorded change: 2026-12-26T05:03:28+00:00
No product behavior has been linked to a test yet.
Current builder report
Actor: Builder A
Change: Added meta-muse (muse-video-2.0 and muse-image-2.0) to services/byok_gateway, registered both in ai/models/registry.json (30 models, sdxl-1.0 fallback), wired optional loopback-only BYOK mode in apps/creative_studio/server.py via grounded.net.post_json, updated index.html and founder docs
Decision: Keep Meta Muse 2 strictly inside services/byok_gateway and never mix with confidential briefings
Goal: Add Meta Muse 2 BYOK provider support
Limits: Loopback mock verified only; no live MODEL_API_KEY in devbox yet; Meta API retains data for 30 days (not ZDR) so isolated from confidential briefings
Next: Save MODEL_API_KEY via credential card and run one 4-5s live smoke test (~$0.32-$0.40)
Open: AWS GPU Quota Case 179820197800523 pending; awaiting user MODEL_API_KEY via credential card for live smoke test
Resume: Check services/byok_gateway/providers.py, ai/models/registry.json, and apps/creative_studio/server.py
Why: Allow founder to generate live AI videos using their own Meta Model API key inside budget caps without weakening offline/privacy boundaries
Latest file changes: ai/models/registry.json, apps/creative_studio/server.py, apps/creative_studio/web/index.html, founder/AUDIT_TRAIL.md, founder/CURRENT_STATUS.md, founder/WHAT_CHANGED.md, services/byok_gateway/providers.py, services/byok_gateway/server.py, services/byok_gateway/tests/test_byok_gateway.py
No linked features yet.