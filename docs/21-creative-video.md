# Creative video: private GPU pilot

This is an opt-in operator-only clip generation adapter, separate from grounded briefings. Generated footage is synthetic and must not be treated as source evidence. Existing privacy policies remain unchanged.

## Setup

1. On company-controlled GPU infrastructure, install ComfyUI and an approved open-weight video model (e.g. Wan 2.2). Review model and dependency licenses; pin versions, verify checksums, and stage model files before enabling runtime egress denial.
2. Keep ComfyUI on a private network, restricted to authorized operators. Do not expose its API publicly. Use network-level egress denial on both client and GPU host.
3. In ComfyUI, build and manually validate a text-to-video workflow with CLIPTextEncode, KSampler or KSamplerAdvanced and MP4 output in the root output folder. Export the API-format JSON graph. Record the positive prompt and sampler node IDs. The adapter is not a bundled model-specific graph and does not yet support all video workflows.
4. Keep draft and final graphs separately; use lower resolution/fewer frames in the draft graph. Keep output paths and prompts private.
5. Run from the repository:

```bash
export PYTHONPATH=apps/engine
export GROUNDED_CREATIVE_ENABLED=1
export GROUNDED_COMFYUI_URL=http://127.0.0.1:8188
python -m grounded.creative_cli --workflow /private/draft-api.json \
  --prompt-node 6 --seed-node 3 --prompt-file /private/prompt.txt \
  --seed 42 --output /private/clip.mp4 --submit
```

Node IDs are examples, not guaranteed. Use the IDs from your actual graph. For a remote private GPU, use its approved internal endpoint and transport protection. Never submit company data to personal rented GPU services.

## Cost management

One explicit submission per invocation; no automatic retries. A timeout only stops polling, not GPU execution. Inspect the GPU queue before retrying. Set provider-side spend limits and shutdown controls independently. This pilot does not implement billing metering, hard financial caps, or automatic GPU shutdown. Local hardware still incurs power and equipment costs.

## Verification

```bash
PYTHONPATH=apps/engine python -m unittest discover -s apps/engine/tests -p test_creative_video.py
```

Before enabling for production, validate a synthetic clip on an actual GPU, inspect output with ffprobe, test security isolation and compare draft/final render economics. No web routes, multi-user authorization changes, or briefing-pipeline changes are introduced by this pilot.

## Remaining work

Pinned Wan/LTX workflow fixtures; live image-to-video validation; durable scene projects and budgets; authenticated queued API; asset isolation; creative UI; timeline assembly; cancellation and GPU lifecycle; real GPU integration and regression tests.

## Finish clips with AI Motion Studio

The [local finishing workflow](ai-motion-studio/README.md) accepts the MP4 from
`grounded.creative_cli` directly. Re-edit a saved clip without submitting another job.

## Reference-image generation

Use a manually validated image-to-video graph. Stage the authorized source
image at the private ComfyUI input root. Add `--image-node 12 --reference hero.png`
to the command above, replacing 12 with the graph's LoadImage node. The adapter
changes the graph's filename only. It never uploads the file. For a two-stage
workflow select the initial KSamplerAdvanced with add_noise enabled. Later
samplers retain their graph settings. Validate the model's conditioning and
motion on a draft before a full render.

See [AWS staging](../infra/aws/creative/README.md) for private finishing,
voice preparation and post-render review.
