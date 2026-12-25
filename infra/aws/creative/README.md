# Private creative staging in us-east-2

This standalone path processes authorized creative assets only. Keep customer
and internal briefing data outside this stack. There is no public function URL.
Use a separate operator profile with permissions to read the foundation stack,
write inputs, invoke the staging function, and read masters. The worker can
only read inputs and write results via the stack's S3 endpoint. No public route,
NAT, GPU or provisioned concurrency is required. Storage, build, logging, data
transfer and invocation charges can apply. No hard spending cap is configured.

## Run a short edit

Use a trusted workstation with Python, boto3, FFmpeg and ffprobe. Render the
original clips with [the private adapter](../../../docs/21-creative-video.md)
or use existing authorized MP4s. Only run the optional voice step on a host
with staged Piper or Kokoro and faster-whisper weights. Review caption text
and timing before uploading. Omit voice and captions flags to use original audio.

```bash
export PYTHONPATH=apps/engine GROUNDED_CREATIVE_ENABLED=1
python -m grounded.creative_voice script.txt track
python infra/aws/creative/submit.py shot1.mp4 shot2.mp4 --aspect 9:16 --fps 24 \
  --voice track/voice.wav --captions track/captions.srt --output short.mp4 --submit
python -m grounded.creative_qa short.mp4
```

The staging worker accepts 1–12 inputs, 512 MiB combined, 120 seconds total,
up to 2160 pixels per side. Test with a few seconds first. The 600 second
timeout can interrupt large edits. After interruption check masters/JOB.mp4
in the media bucket before another submission. Inputs and masters persist
until explicitly removed. Only scratch results expire after seven days.
Inspect flagged intervals and watch the full edit before any release.

## Reproduce or recover

1. Create grounded-studio-creative-foundation from foundation.yaml in Ohio.
2. Create grounded-studio-creative-build from build.yaml with Bucket and Image
   from the Media and Images outputs. Upload Dockerfile, handler.py and
   grounded/{__init__,motion_studio}.py from apps/engine under build/TAG/
   preserving paths. Use a unique alphanumeric TAG per build. Start Builder
   with that TAG override. Review ECR findings and record the digest.
3. Create grounded-studio-creative-render from worker.yaml with foundation
   Network, Subnet, Endpoint, Bucket from Media, Prefix from the regional S3
   prefix list and Image set to the full repository URI plus @sha256 digest.
   Restrict build starts and source writes to trusted deployers.
4. Invoke grounded-studio-creative-staging synchronously with a fresh job ID
   (32 lowercase hex characters), selftest true and aspect 9:16. Verify the
   scratch result in S3. To roll back, restore the previous worker image digest
   or disable invocation. Retain source and media until reviewed.

## Internet Well selection

Reviewed ayo-lgtm/Internet-Well at 5575508ece32881e5d64de30a819d528042c3138.
The structural evaluation passed. Used ComfyUI for the existing private shot
interface, Whisper through the existing local provider and the FFmpeg Skill
catalog entry as a reference for native post-render checks. The upstream
kajisho5/ffmpeg-skill SKILL.md blob was 9e54aecb5a68a18a8a8cc2a86b50bdd987f35392.
No third-party agent scripts are installed. MotionClone remains research-only
pending license review. HyperFrames can provide rendered inputs. External
generation services and automatic publication are outside this workflow.

## Staging review

Restrict validation to synthetic assets pending image review. The first
Debian 13 scan flagged TIFF (CVE-2026-52490) and Perl (CVE-2026-151128,
CVE-2026-151129). Review each new digest independently. Review the packages
and fixes before exposing any upload interface. Neither GPU generation nor
model weights are included in this render container. The reference-image
adapter targets an independently managed private ComfyUI server.
