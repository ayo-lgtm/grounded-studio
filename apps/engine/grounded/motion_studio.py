"""Assemble private creative clips with AI Motion Studio mastering and captions.

Adapted from gmidave/ai-motion-studio pipelines at 749a2ed.
See docs/ai-motion-studio/LICENSE.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_complex_threads", "2"]


def local_input(path):
    if not path.is_file():
        raise ValueError(f"Expected a local file: {path.name}")
    return ["-protocol_whitelist", "file", "-f", "mov", "-i", str(path.resolve())]


def probe(path):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", *local_input(path)
    ], timeout=30)
    streams = json.loads(raw)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    if not video or not 0 < float(video.get("duration", 0)):
        raise ValueError("Expected an MP4 with a timed video track")
    return video, next((s for s in streams if s["codec_type"] == "audio"), None)


def run(command, folder):
    subprocess.run(command, check=True, cwd=folder, timeout=1800)


def render(args, folder):
    inputs, filters, tracks, audio_filters = [], [], [], []
    specs = [probe(path) for path in args.clips]
    duration = sum(float(v["duration"]) for v, _ in specs)
    if duration > 1800:
        raise ValueError("Timeline exceeds 30 minutes")
    width, height = SIZES.get(args.aspect, (specs[0][0]["width"], specs[0][0]["height"]))
    width += width % 2
    height += height % 2
    audio = args.narration is not None or any(a for _, a in specs)
    if args.whisper_model and not audio:
        raise ValueError("Automatic captions require audio")
    for i, (path, (video, sound)) in enumerate(zip(args.clips, specs)):
        inputs.extend(local_input(path))
        filters.append(
            f"[{i}:v:0]setpts=PTS-STARTPTS,scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={args.fps},format=yuv420p[v{i}]"
        )
        tracks.append(f"[v{i}]")
        if audio and not args.narration:
            source = f"[{i}:a:0]asetpts=PTS-STARTPTS,apad" if sound else "anullsrc"
            audio_filters.append(f"{source},aformat=sample_rates=48000:channel_layouts=stereo,"
                           f"atrim=duration={float(video['duration'])}[a{i}]")
    filters.append("".join(tracks) + f"concat=n={len(specs)}:v=1:a=0[video]")
    if audio:
        wav = folder / "mix.wav"
        if args.narration:
            if not args.narration.is_file():
                raise ValueError("Expected a local narration WAV")
            source = ["-protocol_whitelist", "file", "-f", "wav", "-i", str(args.narration.resolve())]
        else:
            channels = "".join(f"[a{i}]" for i in range(len(specs)))
            audio_filters.append(channels + f"concat=n={len(specs)}:v=0:a=1[sound]")
            source = [*inputs, "-filter_complex", ";".join(audio_filters), "-map", "[sound]"]
        run([*FFMPEG, *source, "-t", str(duration),
             "-ar", "48000", "-ac", "2", str(wav)], folder)
        inputs.extend(["-i", str(wav)])
        filters.append(f"[{len(specs)}:a]loudnorm=I=-14:TP=-1.5:LRA=11,apad=whole_dur={duration}[mix]")
    if args.whisper_model:
        if not args.whisper_model.is_file():
            raise ValueError("Missing local whisper.cpp model")
        run([*FFMPEG, "-i", "mix.wav", "-ar", "16000", "-ac", "1", "speech.wav"], folder)
        run(["whisper-cli", "-m", str(args.whisper_model.resolve()), "-f", "speech.wav",
             "-osrt", "-of", "captions"], folder)
    elif args.srt:
        if not args.srt.is_file():
            raise ValueError("Missing local SRT")
        if args.srt.resolve() != (folder / "captions.srt").resolve():
            shutil.copyfile(args.srt, folder / "captions.srt")
    if args.srt or args.whisper_model:
        filters.append("[video]subtitles=captions.srt:force_style='FontSize=18,Outline=2,MarginV=36'[out]")
    else:
        filters.append("[video]null[out]")
    output = folder / "master.mp4"
    sound_args = ["-map", "[mix]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]
    run([*FFMPEG, *inputs, "-filter_complex", ";".join(filters), "-map", "[out]",
         *(sound_args if audio else ["-an"]), "-c:v", "libx264", "-threads", "4",
         "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
         str(output)], folder)
    video, sound = probe(output)
    if (abs(float(video["duration"]) - duration) > max(0.1, len(specs) / args.fps)
            or (video["width"], video["height"]) != (width, height) or video["codec_name"] != "h264"
            or video["pix_fmt"] != "yuv420p" or (sound and sound["codec_name"] != "aac")
            or bool(sound) != audio):
        raise ValueError("Master failed stream verification")
    os.link(output, args.output)


def main():
    from . import guard
    from .policy import assert_runtime

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--aspect", choices=["keep", *SIZES], default="keep")
    parser.add_argument("--fps", type=int, choices=[24, 30, 60], default=60)
    parser.add_argument("--narration", type=Path, help="Replace clip audio with a local WAV")
    captions = parser.add_mutually_exclusive_group()
    captions.add_argument("--srt", type=Path)
    captions.add_argument("--whisper-model", type=Path)
    args = parser.parse_args()
    guard.install(assert_runtime())
    if os.environ.get("GROUNDED_CREATIVE_ENABLED") != "1":
        parser.error("creative generation disabled")
    if args.output.suffix.lower() != ".mp4" or args.output.exists():
        parser.error("output must be a new MP4 path")
    try:
        with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
            render(args, Path(tmp))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
