# Internet Well Resource Integration Register

**Source Repository:** `ayo-lgtm/Internet-Well`  
**Pinned Commit:** `5575508ece32881e5d64de30a819d528042c3138`  
**Audit Date:** 2026-12-25  
**Rule:** No third-party agent scripts or repositories are blindly vendored. Copyleft (AGPL/GPL), Sustainable Use, PolyForm Noncommercial, and unknown-license repos are isolated or excluded from the commercial runtime.

| Resource | License | Risk | Classification | Grounded Studio Disposition |
|---|---|---|---|---|
| `Comfy-Org/ComfyUI` | GPL-3.0 | low | **Already integrated** | External isolated GPU worker via `creative_video.py` + `infra/aws/creative/workflows/` |
| `openai/whisper` / `faster-whisper` | MIT | low | **Already integrated** | Local ASR in `providers/local.py` & `creative_voice.py` |
| `kajisho5/ffmpeg-skill` | MIT | low | **Already integrated** | Post-render check patterns in `creative_qa.py` & `creative/qa_engine.py` |
| `gmidave/ai-motion-studio` (`749a2ed`) | MIT | low | **Already integrated** | Mastering & caption pipeline in `motion_studio.py` |
| `arjun988/blender-skills` | MIT | low | **Already integrated** | Headless Blender adapter (`--disable-autoexec`) in `creative_blender.py` |
| `Wan-AI/Wan2.2` | Apache-2.0 | low | **Ready to integrate** | Pinned ComfyUI workflow graphs ready; awaiting AWS GPU quota Case `179820197800523` |
| `zhuyansen/awesome-claude-video-skills` | CC0-1.0 | low | **Ready to integrate** | Reference catalog only (no executable scripts installed) |
| `heygen-com/hyperframes` | Apache-2.0 | medium | **Ready to integrate** | Optional HTML-to-MP4 deterministic renderer |
| `ManimCommunity/manim` | MIT | low | **Ready to integrate** | Optional deterministic math/data explainer renderer |
| `AgriciDaniel/claude-shorts` | MIT | low | **Requires adaptation** | Hook/cadence/caption design adapted into `creative/shorts.py` |
| `kurbaitaev/ghost-editor` | MIT | low | **Requires adaptation** | Localized edit planning adapted into `creative/editing.py` |
| `iart-ai/motion-skills` | MIT | low | **Requires adaptation** | Easing/timing/typography patterns adapted into `creative/cinematography.py` |
| `JamesDimachkie/make-the-film` | Apache-2.0 | low | **Requires adaptation** | Synced-sound shot planning adapted into `creative/orchestrator.py` |
| `JuneYaooo/rea-video` | Apache-2.0 | low | **Requires adaptation** | Reference-video structural profile analyzer |
| `LPengYang/MotionClone` | unknown | **high-license** | **Unsuitable licensing** | Blocked until commercial licensing terms exist |
| `n8n-io/n8n` | Sustainable-Use | medium-autonomy | **Unsuitable licensing** | Restricts commercial SaaS hosting; replaced by first-party `creative/workflows.py` |
| `wassgha/rescript` | PolyForm-NC-1.0 | **high-license** | **Unsuitable licensing** | Non-commercial license prohibits commercial bundling |
| `debpalash/VoiceStudio` | AGPL-3.0 | **high-license** | **Unsuitable licensing** | AGPL + voice cloning risk; Kokoro-82M (Apache-2.0) preferred |
| `Panniantong/Agent-Reach` | MIT | **high-session-access** | **Security concern** | Excluded: session-scraping access violates egress & credential policy |
| `calesthio/OpenMontage` | AGPL-3.0-only | medium-license | **Future consideration** | Never vendored; architectural separation referenced only |
| `Leonxlnx/earshot` | MIT | low | **Future consideration** | CPU-only SFX option alongside built-in procedural Foley synth |
| `ACE-Music/ACE-Step-1.5` | MIT | medium-model | **Future consideration** | Pending music training-corpus provenance review |
| `CloudAI-X/threejs-skills` | MIT | low | **Future consideration** | Optional WebGL 3D export adapter |
| `higgsfield-ai/skills` | MIT | medium-data | **Future consideration** | Reference only; no virality guarantees |
| `Likely7/Veyra-NRVideo` | GPL-3.0 | low | **Future consideration** | Real-ESRGAN (BSD-3-Clause) preferred for commercial core |
| `rushindrasinha/youtube-shorts-pipeline` | MIT | medium-data | **Duplicates existing** | Superseded by `creative/shorts.py` (human-approved publishing only) |
| `Reanimate` / `AgentVerse-OS` | N/A | unknown | **Future consideration** | Not found in Internet-Well catalog at `5575508`; requires upstream verification |
