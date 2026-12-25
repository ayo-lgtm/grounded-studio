# AI Motion Studio for private creative footage

Use this operator workflow only for synthetic or authorized creative assets.
Keep these files outside briefing ingestion and evidence storage. Run in an
egress-denied environment. Python socket guards cannot isolate subprocesses.

## Choose the input

- For a new generated shot, follow the [private ComfyUI pilot](../21-creative-video.md).
  Inspect each clip before spending GPU time on another. Keep the original.
- For motion graphics, bring a locally rendered HyperFrames or Remotion MP4.
  For 3D shots, render an MP4 in Blender first. These engines are external.
- For narration, bring a timed WAV from an approved local voice workflow.
  A replacement WAV removes all source sound. Mix effects into the WAV first.
- For captions, use a reviewed UTF-8 SRT timed to the full edit, or generate
  subtitles locally with a staged whisper.cpp model and review the result.

## Render

Install FFmpeg with ffprobe, libx264, AAC, loudnorm and libass on the operator
machine. Use trusted local files, a writable private output directory supporting
hard links, and a fresh name for every master. From the repository root run

```bash
export PYTHONPATH=apps/engine
export GROUNDED_CREATIVE_ENABLED=1
python -m grounded.motion_studio /private/clip.mp4 /private/second.mp4 \
  --narration /private/voice.wav --srt /private/final.srt \
  --aspect 9:16 --fps 24 --output /private/short.mp4
```

For local transcription, replace `--srt /private/final.srt` with
`--whisper-model /private/models/ggml-base.en.bin` and put `whisper-cli` on PATH.
Omit both options for no captions. No models are downloaded.

Clips play in argument order with hard cuts. Without narration, audio follows
each clip, including silence where needed. Narration is trimmed or padded to
the picture. The timeline limit is 30 minutes. Each process has a 30-minute
timeout. Use short edits and allow scratch space for uncompressed audio.

The default canvas follows the first clip. Choose 9:16 or 16:9 for a padded
1080p export that keeps the entire frame. Available rates are 24, 30 and 60
(default). Frame-rate conversion can repeat frames and cannot add new poses.
Inspect the MP4 for motion continuity, subtitle timing and intelligibility.
FFprobe checks format and duration before the master appears.

## Source and scope

Adapted the mastering and auto-caption pipelines from
[AI Motion Studio at 749a2ed](https://github.com/gmidave/ai-motion-studio/tree/749a2ed51f5e18c78816aa4c536bf24c218c3e25/pipelines)
under its [MIT license](LICENSE). Changes include local input restrictions,
timeline assembly, padding, optional voice replacement and exclusive publication.
External tools and model weights retain their respective terms. This integration
does not install the upstream tool catalog or modify the web app.
