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


def spent() -> dict | None:
    """What paid providers have cost, from the app-wide spending record. None when no provider was ever set up."""
    home = Path(os.environ.get("BYOK_DATA_DIR") or Path.home() / ".grounded-studio" / "gateway")
    record = Path(os.environ.get("BYOK_SPEND_DB") or home / "spend.db")
    if not record.is_file():
        return None
    sys.path.insert(0, str(ROOT / "services"))
    from byok_gateway.spending import WORKSPACE
    from economics.spend.guard import SpendGuard
    r = SpendGuard(record).report(WORKSPACE)
    return {"paid_jobs": r["paid_jobs"], "spent_usd": r["spent"] / 1_000_000, "still_held_usd": r["still_held"] / 1_000_000, "known": True}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setup", action="store_true", help="install what the studio needs")
    ap.add_argument("--check", action="store_true", help="check this computer and stop")
    ap.add_argument("--port", type=int, default=8710)
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "studio", help="where projects are kept")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--backup", type=Path, metavar="FILE.zip", help="save every project, clip and export to one file, and stop")
    ap.add_argument("--restore", type=Path, metavar="FILE.zip", help="bring a backup back into the empty folder given with --data, and stop")
    ap.add_argument("--totals", type=Path, metavar="FILE.json", help="write counts, times and costs (no names or contents) to a file, and stop")
    args = ap.parse_args()
    if sys.version_info < (3, 12):
        print("Grounded Studio needs Python 3.12 or newer. This is", sys.version.split()[0])
        return 1
    if args.setup:
        return setup()
    if VENV_PY.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        return subprocess.run([str(VENV_PY), str(ROOT / "studio.py"), *sys.argv[1:]]).returncode
    if args.backup or args.restore:
        sys.path[:0] = [str(ROOT), str(ROOT / "apps" / "engine")]
        from grounded.production import backup
        try:
            if args.backup:
                r = backup.save(args.data, args.backup)
                print(f"Projects saved: {r['projects']}, with {r['files']} files, in {args.backup} ({r['bytes'] / 1024 ** 2:.0f} MB). Provider keys are not included.")
            else:
                r = backup.restore(args.restore, args.data)
                print(f"Projects restored: {r['projects']}, in {args.data}. Open them with: python studio.py --data \"{args.data}\"")
        except (ValueError, OSError) as exc:
            print(f"Problem: {exc}")
            return 1
        return 0
    if args.totals:
        sys.path[:0] = [str(ROOT), str(ROOT / "apps" / "engine")]
        from grounded.production import totals
        try:
            made = totals.write(args.data, args.totals, spent())
        except (ValueError, OSError) as exc:
            print(f"Problem: {exc}")
            return 1
        print(f"Totals for {made['projects']} projects and {made['full_quality_exports']} full-quality exports are in {args.totals}. Nothing was sent anywhere.")
        return 0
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
