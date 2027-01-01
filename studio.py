"""Start Grounded Studio on this computer:  python studio.py

First time only:  python studio.py --setup   (creates .venv and installs the studio's packages)
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NEEDS = {"fastapi": "fastapi", "uvicorn": "uvicorn", "skia": "skia-python", "numpy": "numpy", "pydantic": "pydantic"}


def setup() -> int:
    if not VENV_PY.exists():
        print("Creating .venv")
        subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
    req = str(ROOT / "apps/creative_studio/requirements.txt")
    uv = shutil.which("uv")
    cmd = [uv, "pip", "install", "--python", str(VENV_PY), "-r", req] if uv else [str(VENV_PY), "-m", "pip", "install", "-r", req]
    print("Installing the studio's packages")
    return subprocess.run(cmd).returncode


def problems() -> list[tuple[str, str]]:
    found = []
    missing = [pkg for mod, pkg in NEEDS.items() if importlib.util.find_spec(mod) is None]
    if missing:
        found.append((f"Missing Python packages: {', '.join(missing)}", "python studio.py --setup"))
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        fix = {"nt": "winget install Gyan.FFmpeg", "posix": "brew install ffmpeg" if sys.platform == "darwin" else "sudo apt install ffmpeg"}[os.name]
        found.append(("FFmpeg is not installed, or this window was opened before it was", fix))
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setup", action="store_true", help="install what the studio needs")
    ap.add_argument("--check", action="store_true", help="check this computer and stop")
    ap.add_argument("--port", type=int, default=8710)
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "studio", help="where projects are kept")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if sys.version_info < (3, 12):
        print("Grounded Studio needs Python 3.12 or newer. This is", sys.version.split()[0])
        return 1
    if args.setup:
        return setup()
    if VENV_PY.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        return subprocess.run([str(VENV_PY), str(ROOT / "studio.py"), *sys.argv[1:]]).returncode
    bad = problems()
    for what, fix in bad:
        print(f"Problem: {what}\n  Fix it with: {fix}")
    if bad:
        return 1
    sys.path[:0] = [str(ROOT), str(ROOT / "apps" / "engine")]
    from grounded.production import voice
    voices = voice.available()
    print("Narration:", voices[0]["label"] if voices else "no local voice found, so exports will have captions and music only")
    if args.check:
        print("This computer is ready.")
        return 0
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", args.port)) == 0:
            print(f"Port {args.port} is already in use. The studio may already be open at http://127.0.0.1:{args.port}\n  Or use another: python studio.py --port {args.port + 1}")
            return 1
    args.data.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("GROUNDED_CREATIVE_WORKDIR", str(args.data / "directors-room"))
    import uvicorn

    from apps.creative_studio.server import create_app
    url = f"http://127.0.0.1:{args.port}"
    print(f"Grounded Studio is at {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        threading.Timer(1.2, webbrowser.open, [url]).start()
    uvicorn.run(create_app(args.data / "directors-room", studio_dir=args.data), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
