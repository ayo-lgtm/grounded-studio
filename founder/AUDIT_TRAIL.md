# Dated Audit Trail

## 2026-12-25 (Pass 1)
- Audited `grounded-studio` (`main` @ `7032ea2`, PR #9 @ `053edd6`, PR #10 @ `f0e9c20`), `FounderLoop` (`6489091`), `Internet-Well` (`5575508ece32881e5d64de30a819d528042c3138`).
- Verified AWS Support Case `179820197800523` (`us-east-2`, All G and VT instances, limit = 4) **PENDING** via Gmail (`04:36 PST`).
- Fixed PR #10 CI privacy scan & FFmpeg `apad` deadlock (`c0e3345`).
- Built AWS GPU/orchestration IaC, core creative engine, isolated BYOK gateway, Creative Studio UI, FounderLoop 1.0, and executed Benchmarks 01–10 (`8ce7313`).

## 2026-12-25 (Pass 2 — Blockers, Director's Room Redesign & Merge to `main`)
- Checked Mobbin MCP: refused (`Mobbin MCP requires a paid plan`); recorded honestly and designed from existing `apps/api/app/room.html` theater system.
- Re-checked Gmail for `179820197800523`: still pending internal AWS review.
- Fixed B-05 (WebM preview dual-codec inline Chromium playback), B-06 (strict commercial license opt-in gate), and improved B-04 (real Blender 4.0.2 3D render `test11_blender_3d.mp4`, neural-first TTS priority, Docker `registry.json` copy).
- Added `infra/aws/creative/deploy_all.py` and `product/design/DESIGN_MENTAL_MODEL.md`.
- Rebuilt `apps/creative_studio/web/{index,landing}.html` in the warm obsidian/jade/amber **Director's Room** theater design system.
- Verified `pyflakes` clean, `cfn-lint` 6/6 clean, Playwright inline WebM playback + 1440px/390px, all unit suites, FounderLoop sync/check, and merged cleanly to `main`.

## 2026-12-25 (Pass 3 — CI Registry Fix & Mobbin-Backed Redesign)
- Diagnosed both failing `main` CI runs on `e321588` (`51843315955` `private-runtime-tests`, `51843315981` `Publish offline image`): unanchored `models/` in `.gitignore` excluded `ai/models/registry.json`. Fixed `.gitignore` and tracked `ai/models/registry.json`.
- Searched and visually examined Mobbin web screens (`Descript`, `Riverside`, `Vimeo`, `Krea AI`, `Higgsfield`, `ElevenLabs`, `VEED`, `Leonardo AI`). Adopted Direction A (full-viewport docked studio workstation) and applied 5 structural moves to `apps/creative_studio/web/index.html` while keeping Grounded Studio's warm obsidian/jade/amber palette and zero-CDN privacy boundary.
- Captured before/after screenshots, built standalone comparison board, strengthened Playwright layout assertions, updated `DESIGN_MENTAL_MODEL.md`, verified full suite + FounderLoop + governance checks.

## 2026-12-25 (Pass 4 — Landing Page & Secondary Studio Views)
- Confirmed AWS GPU Quota Case `179820197800523` remains pending via Gmail (`Fri, 25 Dec 2026 04:36 PST`).
- Searched and visually examined Mobbin marketing sections (`Vimeo`, `Descript`, `Framer`, `Runway`, `Spline`, `Leonardo AI`) and workflow canvas (`Weavy`, `FLORA`).
- Upgraded `Cast & Bible` (split roster + SVG rig continuity sheet + environments), `Campaigns` (proportional beat timelines + approval locks + handoff buttons), `Pipeline` (connected 2×5 node graph + live Node Inspector), and `landing.html` (split hero + miniature workstation + interactive tour + guardrails strip).
- **Verified:** `390×844` mobile landing overflow fixed (`394px -> 390px`), built Pass 4 standalone before/after comparison board, extended Playwright tests, and synced FounderLoop.

## 2026-12-26 (Pass 5 — Meta Muse 2 BYOK Adapter & Studio Loopback Wiring)
- Added `meta-muse` (`muse-video-2.0` & `muse-image-2.0`) to `services/byok_gateway/{providers,server}.py` and `ai/models/registry.json` (`30` total models, `sdxl-1.0` fallback).
- Added optional loopback-only BYOK execution path in `apps/creative_studio/server.py` strictly via `grounded.net.post_json()`, plus `BYOK (Muse 2 / External)` option and 30-day retention note in `apps/creative_studio/web/index.html`.
- Verified `services/byok_gateway/tests` (3/3 including loopback mock of `GET /v1/videos?limit=1`, `POST /v1/images/generations`, async `POST /v1/videos` -> poll -> download, and spend cap enforcement). Live Meta API inference awaits user `MODEL_API_KEY`.

## 2027-01-01 (Pass 6 — A working local ad studio)
- Checked every branch. `main` already contains PR 10. Three other branches each hold one commit that appears, from its title, to be an earlier copy of merged work; they were not compared line by line. Nothing was merged, closed or deleted.
- Added `python studio.py`: brief, three openings, editing, preview, export. Made a 27 second Popmiles ad at $0.
- Tests found and fixed: a sound mix crash on some lengths, a blank first frame, and private footage still being referenced by unused parts of a project.
- Older Director's Room test failed on Windows because its databases were left open. Fixed.
- An uncommitted FounderLoop entry (number 13) was discarded by mistake during clean-up, which stopped the audit check. It was rebuilt and matches the recorded fingerprint exactly. The anchor was not reset.
- Line endings are now fixed to LF, so the audit gives the same result on Windows and Linux.

## 2027-01-01 (Pass 7 — Advanced editing)
- Added layers on top of any shot (text, arrow, box, logo, blur) that can move over time, fades, sound from uploaded footage, and caption timing word by word.
- Captions, headlines and the concept-screen label moved inside the area that Reels-style apps leave clear (top 14%, bottom 35%, sides 6%). Those figures come from secondary guides that disagree on the bottom margin; Meta's own page was not read. Check in Ads Manager before spending.
- Tested in the browser: dragging a layer, undo, redo, and two windows editing one project. Keeping both versions works.
- Fixed: a crash in the blur, and the cooking sample clip whose headline covered the character's hair.

## 2027-01-01 (Pass 8 — Spending limits and AWS status)
- Brought in the spending guard, price estimates and safer AWS templates from pull request 11 after reading and testing them. Nothing was deployed.
- Read the AWS quota directly: 4 on-demand GPU vCPUs are granted in Ohio, Spot is 0, and no GPU is running. Earlier entries calling this "pending" are out of date. What is missing is a GPU worker and a GPU budget.
- The older `creative/budget.py` could let several jobs through one cap when requests arrive together. It controls no real spending today. The new guard must be used before any paid provider is switched on.

## 2027-01-01 (Pass 7: demos, recovery and handoff)
- Added brands, guided setup for an unlisted video service, backup and restore, a private briefing demo, a totals file and three guides.
- Made eight demo videos at $0, and a draft campaign with an offline upload kit. Nothing was submitted.
- Found and fixed: headings over a face in square and wide ads, captions under the Reels buttons, and keyboard focus lost after each redraw.
- Installed the pushed branch from scratch, and restored a backup of the real studio with matching counts.
- GitHub's four check groups passed on commit 474ae0b.
