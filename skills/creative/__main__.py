"""python -m skills.creative list [words] | show ID | sample ID | check | release"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from .library import ROOT, Library, SampleContext, fingerprint


def release() -> int:
    """Record new versions in the lock file. A version that is already released can never be changed."""
    path = ROOT / "library.lock.json"
    lock = json.loads(path.read_text(encoding="utf-8"))
    for f in sorted((ROOT / "collections").glob("*/*/skill.json")):
        key, sha = f"{f.parent.parent.name}@{f.parent.name}", fingerprint(f.parent)
        if lock.setdefault(key, sha) != sha:
            print(f"{key} is already released and its files changed. Put the change in a new version folder.")
            return 1
    path.write_text(json.dumps(dict(sorted(lock.items())), indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(lock)} released versions")
    return 0


def main(argv: list[str]) -> int:
    cmd, rest = (argv or ["list"])[0], argv[1:]
    if cmd == "release":
        return release()
    lib = Library()
    if cmd == "list":
        for s in lib.search(" ".join(rest)):
            print(f"{s['id']:22}{s['version']:8}{s['collection']:32}{s['job']}")
    elif cmd == "show" and rest:
        print(json.dumps(lib.preview(rest[0]), indent=2))
    elif cmd == "sample" and rest:
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(lib.run(rest[0], lib.sample(rest[0])["input"], SampleContext(Path(tmp))), indent=2, ensure_ascii=False))
    elif cmd == "check":
        wrong = lib.check_samples()
        print("Every sample matches." if not wrong else "Different from the released sample: " + ", ".join(wrong))
        return bool(wrong)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
