"""Render a trusted, animated Blender scene to a silent creative input clip."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from .motion_studio import probe
from .policy import assert_runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--fps", type=int, choices=(24, 30, 60), default=24)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert_runtime()
    if os.getenv("GROUNDED_CREATIVE_ENABLED") != "1":
        parser.error("creative tools disabled")
    if not args.scene.is_file() or args.scene.suffix != ".blend":
        parser.error("choose a trusted local Blender project")
    if args.output.exists() or args.output.suffix != ".mp4":
        parser.error("choose a fresh MP4 path")
    frames = args.end - args.start + 1
    if args.start < 1 or not 1 <= frames <= 120 * args.fps:
        parser.error("select a range of up to 120 seconds")
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        root = Path(tmp)
        subprocess.run(["blender", "--background", "--factory-startup", "--disable-autoexec",
                        str(args.scene.resolve()), "-o", str(root / "frame-######"),
                        "-F", "PNG", "-s", str(args.start), "-e", str(args.end), "-a"],
                       cwd=root, timeout=3600, check=True)
        dest = root / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-framerate", str(args.fps),
                        "-start_number", str(args.start), "-i", str(root / "frame-%06d.png"),
                        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "17", "-movflags", "+faststart", str(dest)], timeout=600, check=True)
        if int(probe(dest)[0]["nb_frames"]) != frames:
            raise RuntimeError("incomplete scene render")
        os.link(dest, args.output)


if __name__ == "__main__":
    main()
