# How Grounded Studio Works (Founder Guide)

Grounded Studio combines **two coordinated planes** under one creative studio experience:

1. **Briefing & Core Creative Engine (`apps/`)** — Private, auditable, offline-capable:
   - **Document/Data Briefings (`apps/api`, `apps/worker`):** Turns Excel, PDF, Word, PowerPoint, and screen recordings into cited, grounded briefings with zero hallucinations.
   - **Creative Production Engine (`apps/engine/grounded/creative/`):**
     - *Model Registry & Router* picks the right model and cost tier (`Draft`, `Economy`, `Balanced`, `Professional`, `Cinematic`, `Custom`, `BYOK`, `Self-hosted only`) from natural language (e.g. *"best video for $2"*).
     - *Character Bible & Continuity Engine* stores reusable characters, clothing, palettes, views, expressions, and checks shot-to-shot continuity.
     - *Cinematographer & Animation Director* plans 19 camera moves, 12 animation principles, and pose-to-pose action choreography.
     - *Articulated 2D Animator & Motion Graphics Engine* renders real frame-by-frame character movement, motion transfer, ads, and charts on CPU when GPUs aren't attached.
     - *Audio & Subtitle Engine* synthesizes narration, procedural SFX/ambience, `-14 LUFS` loudness mastering, and `SRT`/`VTT`/`ASS` captions.
     - *Timeline Editor & Localized Edits* lets you edit or swap one scene without re-rendering unaffected scenes.
     - *Automated QA & False-Animation Detector* checks black/frozen frames, A/V sync, and flags static zoom slideshows when real animation was requested.
     - *35-Stage Orchestrator & Visual Workflow DAG* persists every stage, retries safely, respects budget caps, and lets you pause/resume/cancel.
2. **Optional Isolated BYOK Gateway (`services/byok_gateway/`)**:
   - Lets you plug in your own API keys (OpenAI, Gemini/Veo, Runway, Kling, Luma, ElevenLabs, Stability, Replicate, fal.ai, Hugging Face, Bedrock) using AES-256-GCM encryption, tenant isolation, spend limits, and instant revocation.
   - Confidential briefings **never** touch this gateway.

## How to Operate (Quick Tasks)
- **Generate your first video:** Launch `apps/creative_studio`, use Simple Mode → enter prompt → pick style, duration, and budget → click Generate → review → export MP4.
- **Stop GPU usage immediately:** Toggle the Emergency Kill Switch in **Queue & Costs** (for the AWS worker, terminate the instance in the EC2 console and redeploy `infra/aws/creative/gpu-worker.yaml` with `Enabled=false`).
- **Add a new model:** Add an entry to `ai/models/registry.json` (with verified license & VRAM) and run `python3 scripts/verify_platform_governance.py`.
- **Connect an API key:** Go to **Settings / BYOK** → add connection → test → set spending limit → delete anytime to revoke.
