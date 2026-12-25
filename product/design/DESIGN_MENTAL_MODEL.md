# Grounded Studio — Product & Design Mental Model ("The Director's Room")

**Date:** 2026-12-25

## 1. Critique of v1 Creative Studio UI
1. **Fragmented Mental Model:** v1 exposed 6 top-level tabs (`Workspace`, `Characters`, `Workflows`, `Ads & Shorts`, `Models & Costs`, `Settings / BYOK`), mixing *creator stages* with *admin infrastructure pages*.
2. **Visual Disconnect:** v1 used a generic cool dark-gray/neon-mint palette (`#0c0d10` / `#6cf0c2`) that clashed with Grounded Studio's signature warm obsidian/jade/amber glass theater in `apps/api/app/room.html` (`--night: #0e0c0a`, `--paper: #f3f0e8`, `--jade: #8fd3b6`, `--amber: #e7b872`, editorial serif + system sans + tabular mono).
3. **Inline Playback Failure (B-05):** Serving H.264 MP4 alone failed to decode inline in open-source Chromium.
4. **Shallow Timeline & Missing Context:** Timeline clips were static pills without selection, splitting, reordering, or visual feedback showing which clips a localized edit touched vs preserved.
5. **Hidden License & Cost Context:** Budget caps, license policy (`conditional` opt-in), and active TTS engine weren't visible beside the generation trigger.

*Note on Mobbin:* Mobbin MCP returned `Mobbin MCP requires a paid plan` in this session, so no external Mobbin captures are cited. All structural decisions stem from auditing `apps/api/app/room.html`, `docs/19-studio-design.md`, and the real user job walk.

## 2. The "Director's Room" Mental Model
> **One Project · One Cinema Stage · Progressive Studio Modes**

Every creative task moves through **4 creator stages** in a single floating translucent glass bar:
1. **Direct** (home stage): The cinema monitor sits center stage.
   - **Simple Mode** (default for non-technical founders): One focused theater monitor, a clean Prompt Bar with starter ideas, inline Mode / Duration / Aspect / Budget controls, live Cost & Commercial License readout beside the primary **Generate** action, and a human 5-phase rail (*Brief → Cast → Generate → Audio & Subs → QA*).
   - **Director Mode** (progressive disclosure for pros): Adds the Left **Bin** (*Scenes / Cast / Takes*), the **Selected Clip Inspector** (21 camera moves, color grades, split/move controls), and the interactive bottom **Multi-Track Timeline** with time ruler, clip selection, real Split & Reorder endpoints, localized NL edit bar, Undo/Redo, and visual highlight of affected vs preserved clips.
2. **Cast & Bible:** Persistent character identity, wardrobe, color swatches, voice consent status, and version history.
3. **Campaigns:** Advertising Studio (6s/15s/30s/60s, HEFT / Lexura / Grounded Studio) and Short-Form Content Studio (YouTube Shorts, TikTok, Reels, LinkedIn).
4. **Pipeline:** 18-node visual DAG execution & stage status.

## 3. Infrastructure Moves Out of the Creator's Way
- A single clickable **Budget & Guardrails Pill** in the top bar shows live spend and opens a native `<dialog>` drawer containing:
  - Active TTS engine (`kokoro` / `piper` / `espeak-ng`) & GPU Quota status (`Case 179820197800523`).
  - Full Model Registry table with commercial license status.
  - Cost Ledger & Emergency Suspend Kill Switch.
  - Isolated BYOK Gateway status (`services/byok_gateway/`).

## 4. Inline Playback & Accessibility
- Dual `<source>` elements (`video/webm` VP8/Opus preview first, `video/mp4` H.264/AAC master fallback) guarantee inline playback in Chromium and Safari/Chrome alike, with Download MP4 always available.
- Keyboard shortcuts: `Space` (play/pause), `Ctrl/Cmd+Z` (undo), `Escape` (close modal).
- Accessible `role="tablist"` with `aria-selected` underline indicator (never color alone), focus rings (`--jade`), `aria-live` status updates, `prefers-reduced-motion`, and clean stacked responsive layout at 390px mobile.
