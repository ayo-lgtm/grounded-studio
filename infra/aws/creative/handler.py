"""IAM-invoked creative worker. No arbitrary paths, URLs, prompts or shell commands."""
import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path

from grounded.motion_studio import probe, render


def process(event, s3, bucket):
    job = event["job"]
    if not re.fullmatch("[a-f0-9]{32}", job):
        raise ValueError("expected a lowercase UUID hex job")
    n = event.get("clips", 1)
    fps = event.get("fps", 24)
    aspect = event.get("aspect", "keep")
    if type(n) is not int or not 1 <= n <= 12 or type(fps) is not int or fps not in (24, 30, 60):
        raise ValueError("invalid clip count or frame rate")
    if aspect not in ("keep", "9:16", "16:9"):
        raise ValueError("invalid canvas")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        remaining = 512 * 1024 * 1024

        def get(name):
            nonlocal remaining
            obj = s3.get_object(Bucket=bucket, Key=f"inputs/{job}/{name}")
            remaining -= obj["ContentLength"]
            if remaining < 0 or (name.endswith(".srt") and obj["ContentLength"] > 262144):
                raise ValueError("oversize input")
            path = root / name
            with path.open("xb") as out:
                for data in obj["Body"].iter_chunks(1024 * 1024):
                    out.write(data)
            return path

        if event.get("selftest") is True:
            clips = [root / "sample.mp4"]
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=320x180:d=1:r=24", "-threads", "2", str(clips[0])],
                           check=True, timeout=30)
            captions = root / "test.srt"
            captions.write_text("1\n00:00:00,000 --> 00:00:00,800\nGrounded Studio\n")
        else:
            clips = [get(f"{i}.mp4") for i in range(n)]
            captions = get("captions.srt") if event.get("captions") is True else None
        videos = [probe(path)[0] for path in clips]
        if sum(float(v["duration"]) for v in videos) > 120 or any(
                max(v["width"], v["height"]) > 2160 for v in videos):
            raise ValueError("staging limit 120 seconds and 2160px per side")
        output = root / "result.mp4"
        voice = get("voice.wav") if event.get("voice") is True else None
        render(argparse.Namespace(clips=clips, output=output, aspect=aspect, fps=fps,
                                  narration=voice, srt=captions, whisper_model=None), root)
        video, audio = probe(output)
        key = f"scratch/{job}/result.mp4" if event.get("selftest") is True else f"masters/{job}.mp4"
        with output.open("rb") as body:
            s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="video/mp4", IfNoneMatch="*")
        return dict(key=key, width=video["width"], height=video["height"],
                    seconds=video["duration"], audio=bool(audio), size=output.stat().st_size)


def main(event, context):
    import boto3
    if os.environ.get("GROUNDED_CREATIVE_ENABLED") != "1":
        raise RuntimeError("creative worker disabled")
    return process(event, boto3.client("s3", region_name=os.environ["AWS_REGION"]), os.environ["MEDIA"])


def serve():
    """Use the Lambda Runtime API over the local sandbox connection."""
    import http.client
    import json
    import traceback

    def request(method, path, body=None):
        conn = http.client.HTTPConnection(os.environ["AWS_LAMBDA_RUNTIME_API"])
        try:
            conn.request(method, "/2018-06-01/runtime/invocation/" + path,
                         None if body is None else json.dumps(body).encode(),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = response.read()
            if response.status not in (200, 202):
                raise RuntimeError("Lambda runtime connection failed")
            return response.getheader("Lambda-Runtime-Aws-Request-Id"), data
        finally:
            conn.close()

    while True:
        request_id, data = request("GET", "next")
        try:
            value = main(json.loads(data), None)
        except Exception as exc:
            traceback.print_exc()
            request("POST", request_id + "/error",
                    dict(errorType=type(exc).__name__, errorMessage="Creative render failed"))
        else:
            request("POST", request_id + "/response", value)


if __name__ == "__main__":
    serve()
