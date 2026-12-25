"""Inspect a finished creative master without editing or publishing it."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from .motion_studio import local_input, probe


def inspect(path):
    video, audio = probe(path)
    warnings = []
    if video["codec_name"] != "h264" or video["pix_fmt"] != "yuv420p":
        warnings.append("Unexpected video format")
    if audio:
        if audio["codec_name"] != "aac" or audio["sample_rate"] != "48000":
            warnings.append("Unexpected audio format")
        if abs(float(audio["duration"]) - float(video["duration"])) > 0.12:
            warnings.append("Check audio and video end times")
    command = ["ffmpeg", "-nostdin", "-nostats", "-xerror", *local_input(path),
               "-vf", "blackdetect=d=0.5:pix_th=0.10,freezedetect=n=-50dB:d=1"]
    if audio:
        command.extend(["-af", "silencedetect=noise=-50dB:d=2"])
    run = subprocess.run([*command, "-f", "null", "-"], stderr=subprocess.PIPE,
                         check=True, text=True, timeout=1800)
    for kind, value in re.findall(r"(black_start|freeze_start|silence_start)[:=]\s*([0-9.]+)", run.stderr):
        warnings.append(f"{kind} at {value}s")
    return dict(width=video["width"], height=video["height"], seconds=float(video["duration"]),
                fps=video["avg_frame_rate"], audio=bool(audio), review=warnings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("master", type=Path)
    print(json.dumps(inspect(parser.parse_args().master), indent=2))
