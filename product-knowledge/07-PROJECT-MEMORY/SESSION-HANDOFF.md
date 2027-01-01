Last recorded change: 2027-01-01T21:48:23+00:00
All listed local checks passed. Independent review is a separate step.
Current builder report
Actor: Claude
Change: Added the Providers screen, app-wide spending limits with an emergency stop, Make a clip with a price and consent step, a Helpers tab for the creative skills, and rendering that copes with low memory
Decision: Keys stay in a separate local program; the page never talks to it. Both the app-wide limits and the provider budget must allow a paid clip
Goal: Connect outside providers safely and use the creative skills inside the editor
Limits: No real provider, key or budget has been used. Text, speech and image providers can be connected but nothing uses them yet. Three skills still need their own screens. Phone sizes were emulated
Next: Merge the campaign work and build its screens
Open: Real provider test needs a key and an approved budget from Ayo
Resume: Branch feat/local-ad-studio, then origin/claude/project-thread-dw47uf for campaigns
Why: Ayo needs to connect services without exposing keys or spending by surprise, and to use the skills without leaving the editor
Latest file changes: .github/workflows/engine-tests.yml, apps/creative_studio/providers_api.py, apps/creative_studio/server.py, apps/creative_studio/studio_api.py, apps/creative_studio/tests/test_providers_api.py, apps/creative_studio/tests/test_studio_api.py, apps/creative_studio/web/studio/app.css, apps/creative_studio/web/studio/app.js, apps/creative_studio/web/studio/app.providers.js, apps/creative_studio/web/studio/app.skills.js, apps/creative_studio/web/studio/index.html, apps/engine/grounded/net.py, apps/engine/grounded/production/document.py, apps/engine/grounded/production/planner.py, apps/engine/grounded/skill_registry.py, quality/ACCEPTANCE_MATRIX.md, services/byok_gateway/README.md, services/byok_gateway/__main__.py, services/byok_gateway/center.py, services/byok_gateway/routes.py, services/byok_gateway/server.py, services/byok_gateway/spending.py