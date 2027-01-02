# Private creative staging in us-east-2

This standalone path processes authorized creative assets only. Keep customer
and internal briefing data outside this stack. There is no public function URL.
Use a separate operator profile with permissions to read the foundation stack,
write inputs, invoke the staging function, and read masters. The worker can
only read inputs and write results via the stack's S3 endpoint. No public route,
NAT, GPU or provisioned concurrency is required. Storage, build, logging, data
transfer and invocation charges can apply. See Spending limits below.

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

## Open the private editor

Run `python infra/aws/creative/open_studio.py` from the repository root on a
workstation with boto3, a browser and an AWS profile with lambda:InvokeFunction
on grounded-studio-director in us-east-2. Keep the URL private. It grants a
single export session for up to 30 minutes. Anyone with that URL can access the
session until its signature expires. Use a fresh session for each edit.

In the AWS Lambda console the same function accepts the synchronous event
`{"action":"session"}`. Its response is the private URL. Do not publish a function
URL or turn off S3 Block Public Access. Use a trusted operator role only.

The editor accepts authorized synthetic MP4 clips. Drag-free order controls
determine the final sequence. A script requests standard US English speech
and word marks from Amazon Polly. The director groups the marks into SRT cues.
Leaving the script empty preserves clip audio. This is separate from the
offline Piper and Whisper path. Polly synthesis and storage can incur charges.

An S3 request object starts the director. A conditional write claims the job
once before narration or rendering. On timeout, inspect the status and master
keys before starting another edit. Session pages and request objects have
a one-day lifecycle. Expiration of the link does not erase saved assets.
Only the trusted staging operator should access this dashboard. Do not ingest
confidential briefings, customer data or untrusted media.

## Deploy the editor after the renderer

1. Upload index.html to studio/index.html in the private media bucket.
2. Generate the director template with `python infra/aws/creative/package_director.py`.
   Deploy the output as grounded-studio-creative-director, passing the media
   bucket name and the render stack's Function output as Bucket and Worker.
3. Update the foundation stack with Director set to the new director ARN.
   This enables notifications only for PUT requests under requests/. Clear
   Director before removing the director stack.
4. Verify a synthetic edit, the generated audio and captions, and the master
   object. Browser layout checks use Playwright with a simulated transport.
   The separate AWS integration check exercises actual S3 events and Polly.

## Blender input

On an isolated host with Blender, FFmpeg and no external network access, use
trusted scenes with an active camera and baked animation. Blender scripts are
disabled. With PYTHONPATH=apps/engine and GROUNDED_CREATIVE_ENABLED=1 run
`python -m grounded.creative_blender shot.blend --start 1 --end 48 --fps 24 --output shot.mp4`.
The resulting silent clip can be imported into the editor. Frame rate sets
playback speed. No rigging or motion synthesis is performed automatically.

## Staging review

The pilot5 Alpine image replaces both Debian builds. The AWS ECR basic scan
completed with no findings reported for that image. This result covers the
scanned packages only. Recheck new digests independently. Earlier images with
known findings must not be selected for rollback. No GPU instance or model
weights are bundled with the renderer.

A separate mobile-width Chromium check loaded the signed HTML in an isolated
test page at the bucket origin, uploaded two synthetic clips, submitted an edit
and polled the resulting status. S3 returned the media byte range. This test
did not establish video playback in headless Chromium. When inline decoding
fails, download the MP4 for review in a compatible player.

## Spending limits

Items 2 and 3 are live in us-east-2 since 2027-01-01 with the owner's approved
monthly limit. GpuRole in guardrails.yaml is newer and is not deployed.

1. [economics/spend/guard.py](../../../economics/spend/guard.py) is the cap. It
   holds the most a job can cost before the job is sent, and refuses it if the
   job, project, day or month limit would be passed. All limits start at zero.
2. worker.yaml and director.yaml limit how many copies run at once. One render
   at a time, nonstop for a month, would cost about 127 dollars. That is the
   ceiling if everything else fails. Director and narration charges are extra.
3. guardrails.yaml adds a budget for this project only, hourly usage alarms, and
   an automatic stop for the editor at 90 percent. AWS budget figures lag by
   hours, so this is a backstop. Narration cannot be tagged, so the budget does
   not see it and the alarm covers it. The stop does not block an operator who
   calls the renderer directly. Confirm the alert email when AWS asks.

Tag every stack Project=GroundedStudio, including the director, or the budget
will miss it.

To undo: set MaxParallel back or redeploy the earlier template, and delete the
guardrails stack. If the stop was applied, reset the budget action first.

## Wan 2.2 clips on a GPU

Each run needs the owner's approval of the cost. One approved run was made on
2027-01-02. The stack is deployed with Enabled=false, so nothing can start a GPU.

gpu-worker.yaml makes one batch of clips per run on a g6e.xlarge: one L40S with
48 GB, and 4 vCPU, which is all the current quota allows. Wan's own 14B command
asks for 80 GB. This uses ComfyUI's smaller fp8 files of the same 14B models,
which ComfyUI lists as fitting a 24 GB card at 640x640.

Measured in that run, 23 minutes in all: 7 minutes to load, then about 105 seconds
for a fast 4-second 720x1280 clip and 333 seconds for a full-quality 5-second
480x832 clip. Memory was enough for both. Full quality at 720x1280 is untested.

Order of work after approval:

1. Deploy gpu-worker.yaml with Enabled=true, then guardrails.yaml with GpuRole.
2. Copy gpu_worker/Dockerfile, run_job.py, models.json and stage.sh to code/ and
   the job to jobs/first-test.json in the Store bucket.
3. Start the Stage build once. It downloads about 67 GB, checks every checksum
   and builds the worker image. No GPU is used.
4. Start the Run state machine with {"job": "first-test"}. Results appear in
   results/<run name>/ as each clip finishes, with status.json and worker.log.
   jobs/popmiles-made-for-you.json is a second job, with shots written for the Popmiles ad.
   A job with several still seeds pauses for up to 6 minutes after making them. To
   choose, store the name, such as still-2, at jobs/<run name>.pick in the Store
   bucket. A mistyped name is ignored until you correct it. "none" ends the run. No answer means still-1.
5. Redeploy with Enabled=false. This removes the only permission to start a GPU.

How a run stops is described at the top of gpu-worker.yaml. The budget alone
would not stop a running GPU: its figures arrive hours late and its action only
blocks new runs. The time limit is what caps the cost.

### A person who talks

A clip with mode "talk" makes the still speak a recorded line, using InfiniteTalk
on Wan 2.1. It moves the lips, face and body at 25 frames a second, in joined
pieces of about 3 seconds. The line is a wav of 1 to 20 seconds. The still can be
a small picture of a person: "redraw" makes up to 6 sharper versions to choose
from. A low strength keeps the person, a high one follows the prompt more.

jobs/popmiles-talking-test.json is the example. Store its picture and recording in
jobs/popmiles-talking-test/ in the Store bucket. Before the first talking run, start
the Stage build again with MODELS_ONLY=1 to add about 22 GB of models without
rebuilding the image. A run downloads only the models its job opens.

Licences on the model pages: Apache-2.0 for InfiniteTalk, Wan 2.1 and the speed
file, MIT for the audio encoder. An ad that shows an AI-made person needs a
readable label saying so.

Measured on one g6e.xlarge run for a 9.7 second line: about 16 minutes at 720x1280
and about 6 minutes at 480x832, after about 6 minutes of startup. The first still
took 70 seconds and the others 17. The whole run, four stills and both clips, took
36 minutes. Lip match was checked from still frames only, not watched with sound.

Estimates come from gpu_run and gpu_models in economics/spend/estimate.py.
AWS runs are not yet reserved in economics/spend/guard.py.

Tests, no AWS and no GPU: run `python infra/aws/creative/tests/test_gpu_worker.py`.
It needs PyYAML, bash and Linux.
