# Grounded Studio — Product & Design Mental Model ("The Director's Room")

**Date:** 2026-12-25

## 1. Critique of v1 Creative Studio UI
1. **Fragmented Mental Model:** v1 exposed 6 top-level tabs (`Workspace`, `Characters`, `Workflows`, `Ads & Shorts`, `Models & Costs`, `Settings / BYOK`), mixing *creator stages* with *admin infrastructure pages*.
2. **Visual Disconnect:** v1 used a generic cool dark-gray/neon-mint palette (`#0c0d10` / `#6cf0c2`) that clashed with Grounded Studio's signature warm obsidian/jade/amber glass theater in `apps/api/app/room.html` (`--night: #0e0c0a`, `--paper: #f3f0e8`, `--jade: #8fd3b6`, `--amber: #e7b872`, editorial serif + system sans + tabular mono).
3. **Inline Playback Failure (B-05):** Serving H.264 MP4 alone failed to decode inline in open-source Chromium.
4. **Shallow Timeline & Missing Context:** Timeline clips were static pills without selection, splitting, reordering, or visual feedback showing which clips a localized edit touched vs preserved.
5. **Hidden License & Cost Context:** Budget caps, license policy (`conditional` opt-in), and active TTS engine weren't visible beside the generation trigger.

## 2. The "Director's Room" Mental Model
> **One Project · One Cinema Stage · Progressive Studio Modes**

Every creative task moves through **4 creator stages** in a single floating translucent glass bar:
1. **Direct** (home stage): The cinema monitor sits center stage.
   - **Simple Mode** (for non-technical founders): One focused theater monitor beside the Director's Brief composer, starter prompt presets, inline Mode / Duration / Aspect / Budget controls, live Cost & Commercial License readout beside the primary **Generate Take · ≤ $X.XX** action, and a single-line 5-step progress breadcrumb (*1 Brief › 2 Cast › 3 Generate › 4 Audio & Subs › 5 QA*).
   - **Director Mode** (full-viewport `100dvh` docked studio workstation): Full-height Left **Bin** (*Takes / Scenes / Cast*) with zero dead vertical void, Center Cinema Stage, Right Director's Brief & Selected Clip Inspector, and a **full-width docked bottom Multi-Track Timeline Deck** where all 3 tracks (`VIDEO`, `AUDIO`, `SUBTITLE`) stay visible inside `1440×900`.
2. **Cast & Bible:** Persistent character identity, wardrobe, color swatches, voice consent status, and version history.
3. **Campaigns:** Advertising Studio (6s/15s/30s/60s, HEFT / Lexura / Grounded Studio) and Short-Form Content Studio (YouTube Shorts, TikTok, Reels, LinkedIn).
4. **Pipeline:** 18-node visual DAG execution & stage status.

## 3. Infrastructure Moves Out of the Creator's Way
- A single clickable **Budget & Guardrails Pill** in the top bar shows live spend and opens a native `<dialog>` drawer containing:
  - Active TTS engine (`kokoro` / `piper` / `espeak-ng`) & GPU Quota status (`Case 179820197800523`).
  - Full Model Registry table with commercial license status.
  - Cost Ledger & Emergency Suspend Kill Switch.
  - Isolated BYOK Gateway status (`services/byok_gateway/`).

## 4. Mobbin Reference Audit (Pass 3 — 2026-12-25)
- **Direction Taken (A — Full-Viewport Docked Studio Workstation):** Full-height side rails flanking a central preview monitor, with a full-width docked multi-track timeline deck spanning the bottom of the viewport and transport seated directly on the timeline toolbar.
- **Direction Not Taken (B — Scrolling Generation Feed):** Prompt composer on the left with a vertical scrolling feed of rendered clips (as in [Leonardo AI](https://mobbin.com/screens/b3fe1515-ae34-495e-a087-faa841d7375f?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp)). Grounded Studio requires multi-track editing, localized edits, and clip ordering on the main stage, so a docked workstation fits better than a feed.
- **Anchors & Pool:**
  - Anchors: [Descript](https://mobbin.com/screens/57496fcd-1013-48f4-8f79-391e7cd7154f?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Riverside](https://mobbin.com/screens/b6fa37d0-105d-40c9-b5bc-5cf20f39c9e8?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Vimeo](https://mobbin.com/screens/a0f328e7-7d60-4319-a3aa-8db4c43b5dc9?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp).
  - Pool: [Krea AI](https://mobbin.com/screens/49303d6f-efb8-4ea8-9528-513a127bde2c?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Higgsfield](https://mobbin.com/screens/4f4c12e7-583f-43c0-a034-cebfde8b7d49?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [ElevenLabs](https://mobbin.com/screens/7f637f32-b612-4b77-92b7-cdf278e1c053?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [VEED](https://mobbin.com/screens/e9910626-e849-497b-9ba2-186b8484860f?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp).
- **Applied Structural Moves (preserving Grounded Studio's warm obsidian/jade/amber palette & zero-CDN rule):**
  1. Full-viewport `100dvh` split workstation (`docHeight = 900px` at `1440×900`) with full-height left bin (`598px`) and full-width bottom timeline (`1416px`).
  2. Unified transport + edit bar on the timeline header (`-1f`, `Play`, `+1f`, `00:00.0 / 00:09.0`, disabled until a take loads) and compact inline 5-step phase strip under the monitor.
  3. Duration-proportional timeline clips (`flex: duration_sec 0 0%`; 9s audio = `1292px` vs 3s video = `428px`, ratio `3.02x`), dynamic ruler ticks, click-to-seek amber vertical playhead, pure-CSS audio waveform bars, and dark label backing.
  4. Tight composer: 2×2 starter preset grid, single-row Preflight `Estimate`, and live budget cap on `Generate Take · ≤ $X.XX`.
  5. Mobile (`390×844`) reflow: 4-column evenly fitting tab bar (`maxTabRight = 371px`), `scrollWidth = 390px`, task-first ordering (Monitor → Composer → Timeline → Bin), and full `Generate Take` button visible above the fold (`bottom = 808px`).

## 5. Pass 4 — Landing Page & Secondary Studio Views (2026-12-25)
- **Cast & Bible (`#panel-cast`):** Split roster + environment cards (`Stormlit Skybridge`) beside an active continuity sheet with inline SVG rig preview, palette swatches, turnaround slots, voice-consent badge, and one-click handoff to Director's Brief. References: [Vimeo](https://mobbin.com/screens/a0f328e7-7d60-4319-a3aa-8db4c43b5dc9?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Descript](https://mobbin.com/screens/57496fcd-1013-48f4-8f79-391e7cd7154f?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp).
- **Campaigns (`#panel-campaigns`):** Replaced raw `<pre>` JSON dumps with auto-populated proportional ad beat timelines, verified feature tags, CTA variants, short-form retention packs with human-approval badges, handoff buttons to Director's Brief, and collapsed raw JSON toggles. References: [Higgsfield](https://mobbin.com/screens/4f4c12e7-583f-43c0-a034-cebfde8b7d49?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Descript](https://mobbin.com/screens/57496fcd-1013-48f4-8f79-391e7cd7154f?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp).
- **Pipeline (`#panel-pipeline`):** Connected 2×5 dotted node-graph canvas showing all 10 stages with zero horizontal clipping (`maxNodeRight = 1082px` inside `1101px` canvas), explicit `05 → 06` return bridge, and right-hand Node Inspector showing upstream/downstream edges and budget cap. Reference: [Weavy](https://mobbin.com/screens/1a1a38cc-7100-4331-ad6b-e0360e487b55?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp).
- **Public Landing Page (`/landing`):** Split hero with miniature Director's Room workstation preview, interactive four-stage tour, 2×2 capability grid, and transparent guardrails strip with zero external CDNs and `scrollWidth = 390px` on mobile. References: [Vimeo](https://mobbin.com/sites/sections/35694659-182b-4937-82fb-53019d818706?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Descript](https://mobbin.com/sites/sections/611110d9-3540-4f59-9650-92d252e6f82b?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Framer](https://mobbin.com/sites/sections/53821c7a-592f-482a-8498-74d48f81f474?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Runway](https://mobbin.com/sites/sections/ea55b360-4933-49c7-a782-547963920fe0?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Spline](https://mobbin.com/sites/sections/ce2fd149-68e2-4e2c-9cec-23b88383db95?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp).

## 6. Inline Playback & Accessibility
- Dual `<source>` elements (`video/webm` VP8/Opus preview first, `video/mp4` H.264/AAC master fallback) guarantee inline playback in Chromium and Safari/Chrome alike, with Download MP4 always available.
- Keyboard shortcuts: `Space` (play/pause), `Ctrl/Cmd+Z` (undo), `Escape` (close modal).
- Accessible `role="tablist"` with `aria-selected` underline indicator (never color alone), focus rings (`--jade`), `aria-live` status updates, `prefers-reduced-motion`, and clean stacked responsive layout at `390×844` mobile.
