# Remaining Blockers

**Last Updated:** 2026-12-25

| ID | Blocker | Type | Impact | Exact Resolution Path |
|---|---|---|---|---|
| B-01 | **AWS GPU Quota Case `179820197800523`** (4 On-Demand G/VT vCPUs in `us-east-2`) | External / AWS Support | Cannot launch live EC2 GPU (`g4dn`/`g5`/`g6`/`g6e`) for Wan 2.2 / LTX / FLUX inference yet | Wait for AWS Support approval; optionally request Spot G/VT quota and `us-west-2` backup region |
| B-02 | **No AWS IAM Credentials in Devbox** (`~/.aws` absent) | Authorization / Env | Cannot execute live `cloudformation deploy`, ECR rebuild (`pilot5` + `apad` fix), or live Bedrock/Polly/S3 runs from this VM | Operator runs deploy commands in `infra/aws/creative/README.md` with scoped AWS IAM profile |
| B-03 | **No External Paid BYOK API Keys in Devbox** | Authorization / Secrets | Cannot verify live paid calls to OpenAI/Runway/Kling/Luma/ElevenLabs/Veo/fal/Replicate | Test 08 proves full encrypted vault + execution + usage + revocation via loopback provider; operator adds real keys via UI |
| B-04 | **Neural TTS / ASR / Blender Weights Not Installed Locally** | Environment | Local devbox uses `espeak-ng` + procedural SFX + articulated 2D animator instead of Kokoro-82M / faster-whisper / Blender | Pre-stage Kokoro-82M (Apache-2.0) & faster-whisper (MIT) weights into Docker image / S3 model cache |
| B-05 | **Headless Chromium Inline MP4 Preview** (from PR #10) | Browser codec | PR #10 noted download fallback when headless Chromium lacks H.264 codec | Keep download fallback visible; verify inline playback in desktop Chrome/Safari |
| B-06 | **Commercial License Review on Conditional Models** | Legal | LTX-2.5/2.3, HunyuanVideo 1.5, CogVideoX-5B, LivePortrait (InsightFace), MuseTalk 1.5 need legal review before commercial resale | Default commercial router to Apache-2.0 / MIT models (Wan 2.2, FLUX.1-schnell, Kokoro-82M, DWPose, SAM 2) |
