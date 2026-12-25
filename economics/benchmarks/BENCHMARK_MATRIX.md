# Production Benchmark Matrix — Measured Local vs Modeled AWS GPU

**Measured Date:** 2026-12-25  
**Source Evidence:** [`quality/evidence/production_benchmarks_2026-12-25.json`](../../quality/evidence/production_benchmarks_2026-12-25.json)  
**Hardware Measured:** Remote devbox CPU (4 vCPU Intel Xeon, 15 GiB RAM, **no GPU**).  
**Honesty Rule:** Local procedural CPU render times/costs are **MEASURED**. AWS GPU diffusion inference times/costs are **MODELED ONLY** pending AWS Support Case **`179820197800523`** (4 On-Demand G/VT vCPUs in `us-east-2`).

## 1. Real-World Production Tests 01–10 (Measured Locally)

| Test | Artifact | Size | Elapsed (CPU) | QA Passed | Scorecard | Engine / Notes |
|---|---|---|---|---|---|---|
| **01 Anime Action** | `test01_anime_action.mp4` | 436 KB | **7.38 s** | **YES** | **85/100** | Articulated 2D anime duel (Kaze vs Ren), impact frames, debris, procedural SFX |
| **02 HEFT Commercial** | `test02_heft_commercial.mp4` | 533 KB | **17.35 s** | **YES** | **85/100** | HEFT brand spot, eSpeak NG narration, ASS word-highlight captions, 3 CTA variants |
| **03 Lexura Commercial** | `test03_lexura_commercial.mp4` | 540 KB | **16.98 s** | **YES** | **85/100** | Lexura legal-tech spot, narration, captions, accurate messaging |
| **04 Animated Story** | `test04_animated_story.mp4` | 761 KB | **12.21 s** | **YES** | **85/100** | Consistent Kaze & Ren characters, narrated arc, ASS captions |
| **05 Product Ad** | `test05_product_ad.mp4` | 349 KB | **11.35 s** | **YES** | **85/100** | Preserves authorized `test05_product_source.png` (Verdant bottle) |
| **06 Doc-to-Video** | `test06_doc_to_video.mp4` | 261 KB | **11.72 s** | **YES** | **83/100** | Deterministic FY26 chart + exact citation (`Summary!B2:E2`) + narration |
| **07 Motion Transfer** | `test07_motion_transfer.mp4` | 176 KB | **5.13 s** | **YES** | **81/100** | Skeleton reference retargeted onto Kaze side-by-side |
| **08 BYOK E2E** | JSON evidence | — | <1 s | **YES** | — | AES-256-GCM connect → health → generate → `user_byok` billing → revoke → blocked |
| **09 Budget FinOps** | JSON evidence | — | <1 s | **YES** | — | Duplicate, over-cap, infinite retry, cancellation, idle GPU sweep, kill switch |
| **10 Autonomous 35-Stage** | `test10_autonomous/*_master.mp4` | 551 KB | **14.20 s** | **YES** | **85/100** | Single NL prompt → 35 checkpointed stages → master MP4 + project JSON + SRT/VTT/ASS |
| **Negative Control** | Static black MP4 | — | <1 s | **REJECTED ✓** | — | False-animation detector accurately rejected static video |

*Scorecard note: Technical/codec/motion scores are measured from decoded media; aesthetic scores are heuristic baselines pending human creative review.*

## 2. Modeled Output Cost Matrix (Pending Live GPU Measurement)

| Output | Draft (Self-Hosted CPU / LTX) | Balanced (Self-Hosted `g6.xlarge` modeled) | Professional (Wan 2.2 / `g6e.xlarge` modeled) | Commercial API Ref. (2026) |
|---|---|---|---|---|
| 1 Image | `$0.002` (FLUX.1-schnell) | `$0.003` | `$0.005` | ~$0.03–$0.05 |
| 5s Video | `$0.001` (CPU 2D) / `$0.015` (LTX) | `$0.06` (Wan 2.2 5B) | `$0.24` (Wan 2.2 A14B) | $0.65 (Kling) – $1.44 (Runway Gen-4.5) |
| 10s Animation | `$0.002` (CPU 2D) / `$0.03` (LTX) | `$0.12` | `$0.48` | $1.30–$2.88 |
| 15s Ad | `$0.003` (CPU 2D) | `$0.18` (hybrid) | `$0.72` | $1.95–$4.32 |
| 30s Video | `$0.006` (CPU 2D) | `$0.36` | `$1.44` | $3.90–$8.64 |
| 60s Animated Short | `$0.012` (CPU 2D) | `$0.72` | `$2.88` | $7.80–$17.28 |
| 90s Action Animation | `$0.018` (CPU 2D) | `$1.08` | `$4.32` | $11.70–$25.92 |
| 5-min Business Explainer | `$0.015` (CPU deterministic charts) | `$0.08` (with Kokoro-82M) | `$0.45` (hybrid) | $20+ (avatar SaaS) |

*Disclaimer: GPU-tier savings of 50–80% are **targets** pending actual measurement on AWS `g6.xlarge` / `g6e.xlarge` once Case `179820197800523` is approved (including cold starts, retries, and idle tail).*
