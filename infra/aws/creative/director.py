"""IAM session issuance and private S3 edit requests for synthetic staging assets."""
import io
import json
import os
import re
import uuid
import wave

BUCKET = os.getenv("MEDIA")
TTL = 1800


def stamp(ms):
    s, f = divmod(int(ms), 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02}:{m:02}:{s:02},{f:03}"


def speak(polly, text, voice):
    if voice not in ("Joanna", "Matthew") or not 1 <= len(text) <= 1500:
        raise ValueError("invalid narration")
    args = dict(Text=text, VoiceId=voice, Engine="standard")
    pcm = polly.synthesize_speech(**args, OutputFormat="pcm", SampleRate="16000")["AudioStream"].read()
    marks = polly.synthesize_speech(**args, OutputFormat="json", SpeechMarkTypes=["word"])["AudioStream"].read()
    words = [json.loads(line) for line in marks.splitlines()]
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(pcm)
    lines = []
    for i in range(0, len(words), 6):
        end = words[i+6]["time"] if i+6 < len(words) else len(pcm)//32
        line = " ".join(w["value"] for w in words[i:i+6])
        lines.append(f"{len(lines)+1}\n{stamp(words[i]['time'])} --> {stamp(end)}\n{line}\n")
    return audio.getvalue(), "\n".join(lines).encode()


def issue(s3):
    job = uuid.uuid4().hex

    def url(key, upload=False):
        params = dict(Bucket=BUCKET, Key=key)
        if upload:
            params.update(ContentType="application/octet-stream", IfNoneMatch="*")
        return s3.generate_presigned_url("put_object" if upload else "get_object",
                                         Params=params, ExpiresIn=TTL)
    data = dict(files=[url(f"inputs/{job}/{i}.mp4", True) for i in range(12)],
                submit=url(f"requests/{job}.json", True), status=url(f"status/{job}.json"),
                result=url(f"masters/{job}.mp4"), job=job)
    html = s3.get_object(Bucket=BUCKET, Key="studio/index.html")["Body"].read()
    page = html.replace(b"/*SESSION*/null", json.dumps(data).encode())
    key = f"sessions/{job}.html"
    s3.put_object(Bucket=BUCKET, Key=key, Body=page, ContentType="text/html; charset=utf-8",
                  CacheControl="private, no-store")
    return url(key)


def process(s3, job, client):
    from botocore.exceptions import ClientError
    target = dict(Bucket=BUCKET, Key=f"status/{job}.json")
    try:
        s3.put_object(**target, Body=b'"Rendering"', IfNoneMatch="*")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "PreconditionFailed":
            return
        raise
    try:
        body = s3.get_object(Bucket=BUCKET, Key=f"requests/{job}.json")["Body"].read(8193)
        if len(body) > 8192:
            raise ValueError("oversize request")
        edit = json.loads(body)
        n, aspect, fps = edit["clips"], edit["aspect"], edit["fps"]
        if type(n) is not int or not 1 <= n <= 12 or aspect not in ("keep","9:16","16:9") or fps not in (24,30,60):
            raise ValueError("invalid edit")
        event = dict(job=job, clips=n, aspect=aspect, fps=fps)
        text = edit.get("script", "").strip()
        if text:
            audio, captions = speak(client("polly"), text, edit["voice"])
            for name, payload in [("voice.wav", audio), ("captions.srt", captions)]:
                s3.put_object(Bucket=BUCKET, Key=f"inputs/{job}/{name}", Body=payload)
            event.update(voice=True, captions=bool(captions and edit.get("captions")))
        r = client("lambda").invoke(FunctionName=os.environ["WORKER"], Payload=json.dumps(event).encode())
        if r.get("FunctionError") or json.loads(r["Payload"].read())["key"] != f"masters/{job}.mp4":
            raise RuntimeError("render failed")
        status = "Ready"
    except Exception:
        s3.put_object(**target, Body=b'"Failed"')
        raise
    s3.put_object(**target, Body=json.dumps(status).encode())


def main(event, context):
    import boto3
    from botocore.config import Config
    region = os.environ["AWS_REGION"]

    def client(name):
        return boto3.client(name, region_name=region, config=Config(
            read_timeout=620, retries={"total_max_attempts": 1}, signature_version="s3v4" if name == "s3" else "v4",
            s3={"addressing_style": "virtual", "us_east_1_regional_endpoint": "regional"}),
            endpoint_url=f"https://s3.{region}.amazonaws.com" if name == "s3" else None)

    s3 = client("s3")
    if event == {"action": "session"}:
        return issue(s3)
    for item in event.get("Records", []):
        record = item["s3"]
        m = re.fullmatch(r"requests/([a-f0-9]{32})\.json", record["object"]["key"])
        if m and record["bucket"]["name"] == BUCKET:
            process(s3, m[1], client)
