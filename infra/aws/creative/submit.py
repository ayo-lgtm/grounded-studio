"""Submit one authorized creative edit to private AWS staging."""
import argparse
import json
from pathlib import Path
import shutil
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+", type=Path)
    parser.add_argument("--voice", type=Path)
    parser.add_argument("--captions", type=Path)
    parser.add_argument("--aspect", choices=["keep", "9:16", "16:9"], default="keep")
    parser.add_argument("--fps", choices=[24, 30, 60], type=int, default=24)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--submit", action="store_true")
    args = parser.parse_args()
    if not args.submit or len(args.clips) > 12 or args.output.exists() or args.output.suffix != ".mp4":
        parser.error("requires --submit, up to 12 clips and a new .mp4 output")
    files = {f"{i}.mp4": clip for i, clip in enumerate(args.clips)}
    if args.voice:
        files["voice.wav"] = args.voice
    if args.captions:
        files["captions.srt"] = args.captions
    if not all(p.is_file() for p in files.values()) or sum(p.stat().st_size for p in files.values()) > 512*1024**2:
        parser.error("provide local files up to 512 MiB total")
    import boto3
    from botocore.config import Config
    session = boto3.Session(region_name="us-east-2")
    config = Config(read_timeout=640, retries={"total_max_attempts": 1})
    cf = session.client("cloudformation")
    stack = cf.describe_stacks(StackName="grounded-studio-creative-foundation")["Stacks"][0]
    bucket = next(x["OutputValue"] for x in stack["Outputs"] if x["OutputKey"] == "Media")
    s3 = session.client("s3")
    job = uuid.uuid4().hex
    print("Job", job, flush=True)
    for name, path in files.items():
        with path.open("rb") as body:
            s3.put_object(Bucket=bucket, Key=f"inputs/{job}/{name}", Body=body)
    event = dict(job=job, clips=len(args.clips), voice=bool(args.voice),
                 captions=bool(args.captions), aspect=args.aspect, fps=args.fps)
    response = session.client("lambda", config=config).invoke(
        FunctionName="grounded-studio-creative-staging", Payload=json.dumps(event).encode())
    if response.get("FunctionError"):
        raise RuntimeError("Worker failed. Inspect the job before resubmitting.")
    result = json.loads(response["Payload"].read())
    if result["key"] != f"masters/{job}.mp4":
        raise ValueError("Unexpected output key")
    stream = s3.get_object(Bucket=bucket, Key=result["key"])["Body"]
    with args.output.open("xb") as dest:
        shutil.copyfileobj(stream, dest)
    print(result)


if __name__ == "__main__":
    main()
