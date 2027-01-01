"""Print the commands an operator would run, and optionally read the GPU quota.

This never deploys. It only prints commands.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

GPU_QUOTA_CODE = "L-DB2E81BA"  # Running On-Demand G and VT instances
FALLBACK_REGIONS = ("us-east-2", "us-west-2", "us-east-1")


def check_environment(region: str) -> dict:
    import boto3

    sts = boto3.client("sts", region_name=region)
    ident = sts.get_caller_identity()
    quotas = {}
    for reg in FALLBACK_REGIONS:
        try:
            sq = boto3.client("service-quotas", region_name=reg)
            q = sq.get_service_quota(ServiceCode="ec2", QuotaCode=GPU_QUOTA_CODE)["Quota"]
            quotas[reg] = {"value": q.get("Value", 0.0), "adjustable": q.get("Adjustable", False)}
        except Exception as exc:  # noqa: BLE001
            quotas[reg] = {"error": type(exc).__name__}
    return {"account": ident["Account"], "arn": ident["Arn"], "g_vt_on_demand_vcpu": quotas}


def build_deploy_commands(region: str, *, bucket: str, model_cache_bucket: str, monthly_budget_usd: int, alert_email: str) -> list[str]:
    here = Path(__file__).resolve().parent
    return [
        f"# Owner-approved monthly limit first, before any other change:",
        f"aws cloudformation deploy --region {region} --stack-name grounded-studio-creative-guardrails --template-file {here / 'guardrails.yaml'} --capabilities CAPABILITY_IAM --parameter-overrides MonthlyUsd={monthly_budget_usd or '<OWNER_APPROVED_LIMIT>'} AlertEmail='{alert_email or '<ALERT_EMAIL>'}' DirectorRole=<DIRECTOR_ROLE_NAME> --tags Project=GroundedStudio",
        f"aws cloudformation deploy --region {region} --stack-name grounded-studio-creative-foundation --template-file {here / 'foundation.yaml'} --tags Project=GroundedStudio",
        f"aws cloudformation deploy --region {region} --stack-name grounded-studio-creative-orchestration --template-file {here / 'orchestration.yaml'} --tags Project=GroundedStudio",
        f"# GPU worker is not ready to run. Enabled=false makes a launch impossible:",
        f"aws cloudformation deploy --region {region} --stack-name grounded-studio-creative-gpu --template-file {here / 'gpu-worker.yaml'} --capabilities CAPABILITY_IAM --parameter-overrides Network=<VPC_ID> Subnet=<SUBNET_ID> MediaBucket={bucket or '<MEDIA_BUCKET>'} ModelCacheBucket={model_cache_bucket or '<MODEL_CACHE_BUCKET>'} JobQueueArn=<QUEUE_ARN> JobQueueName=grounded-studio-generation.fifo InstanceType=g6.xlarge PurchaseOption=on-demand Enabled=false --tags Project=GroundedStudio",
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--bucket", default="")
    parser.add_argument("--model-cache-bucket", default="")
    parser.add_argument("--monthly-budget-usd", type=int, default=0, help="Limit the owner approved. Left blank in the output until given.")
    parser.add_argument("--alert-email", default="")
    parser.add_argument("--check-aws", action="store_true", help="Call STS and Service Quotas read-only")
    args = parser.parse_args()

    result = {
        "region": args.region,
        "mode": "dry-run",
        "commands": build_deploy_commands(
            args.region,
            bucket=args.bucket,
            model_cache_bucket=args.model_cache_bucket,
            monthly_budget_usd=args.monthly_budget_usd,
            alert_email=args.alert_email,
        ),
    }
    if args.check_aws:
        try:
            result["aws_check"] = check_environment(args.region)
        except Exception as exc:  # noqa: BLE001
            result["aws_check_error"] = f"{type(exc).__name__}: {exc}"
            print(json.dumps(result, indent=2))
            return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
