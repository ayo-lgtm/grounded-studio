"""Prepare timed voiceover and captions with staged local models."""
import argparse
import os
from pathlib import Path
import tempfile

from . import guard
from .policy import assert_runtime


def timestamp(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, second = divmod(seconds, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02}:{minute:02}:{second:02},{fraction:03}"


def subtitles(rows):
    return "\n\n".join(
        f"{i}\n{timestamp(r['t_start_ms'])} --> {timestamp(r['t_end_ms'])}\n"
        + " ".join(r["text"].splitlines())
        for i, r in enumerate(rows, 1)
    ) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--language", default="en")
    args = parser.parse_args()
    guard.install(assert_runtime())
    if os.environ.get("GROUNDED_CREATIVE_ENABLED") != "1":
        parser.error("creative tools disabled")
    from .local_voice import synthesize
    from .providers.local import LocalWhisper

    script = args.script.read_text(encoding="utf-8").strip()
    if not 1 <= len(script) <= 4000 or args.destination.exists():
        parser.error("provide 1–4000 characters and a new output directory")
    with tempfile.TemporaryDirectory(dir=args.destination.parent) as folder:
        wav = Path(folder) / "voice.wav"
        synthesize(script, wav)
        rows = LocalWhisper().transcribe(wav, args.language)
        args.destination.mkdir(mode=0o700)
        os.link(wav, args.destination / wav.name)
        (args.destination / "captions.srt").write_text(subtitles(rows), encoding="utf-8")


if __name__ == "__main__":
    main()
