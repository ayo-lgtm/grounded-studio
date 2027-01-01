# Monthly Costs Tracker

**As of:** 2026-12-25  
**Current Actual Devbox / Local Cost:** `$0.00` extra infrastructure (uses remote devbox CPU + FFmpeg + eSpeak NG).  
**Active AWS GPU Instances:** `0` (checked in `us-east-2` on 2027-01-01; the GPU template cannot launch one until it is enabled).

| Item | Monthly Estimate (Idle) | On-Demand Rate (Active) | Notes |
|---|---|---|---|
| AWS EC2 GPU (`g6.xlarge` L4 24GB) | **$0.00** (MinSize=0) | $0.8048/hr OD / ~$0.415–$0.607 Spot | Recommended default once approved |
| AWS EC2 GPU (`g4dn.xlarge` T4 16GB) | **$0.00** | ~$0.526/hr OD | Entry GPU |
| AWS EC2 GPU (`g6e.xlarge` L40S 48GB) | **$0.00** | ~$1.861/hr OD (us-east-1 ref) | Heavy models (Wan 2.2 A14B fp8) |
| AWS S3 + ECR + Logs (7d) + DynamoDB + SQS | **~$0.50–$3.00** | Usage-based | Lifecycle cleanup active |
| NAT Gateway | **$0.00** | Not deployed | Uses free S3 Gateway VPC Endpoint |
| Third-party SaaS generation subscriptions | **$0.00 required** | Optional BYOK | Core self-hosted pipeline needs zero SaaS subs |

See `economics/cost-models/UNIT_ECONOMICS.md` and `economics/benchmarks/BENCHMARK_MATRIX.md`.
