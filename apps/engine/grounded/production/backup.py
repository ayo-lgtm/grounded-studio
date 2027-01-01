"""Save a whole studio to one file, and bring it back. Provider keys are never included; they live elsewhere on the computer."""
from __future__ import annotations

import json
import shutil
import sqlite3
import time
import zipfile
from contextlib import closing
from pathlib import Path

from .store import file_hash

KEEP = ("assets", "exports", "kits", "skill-files")  # everything else is redrawn or respoken when needed
FILES = ("skills.json",)
MARK = "grounded-studio-backup.json"


def save(root: Path, dest: Path) -> dict[str, int]:
    """Safe while the studio is open: the database is copied through SQLite, not as a file."""
    root, dest = Path(root).resolve(), Path(dest).resolve()
    if not (root / "studio.db").is_file():
        raise ValueError(f"There is no studio in {root}.")
    if dest.exists():
        raise ValueError(f"{dest} already exists. Choose another name, so an older backup is not lost.")
    part, copy = dest.with_name(dest.name + ".part"), dest.with_name(dest.name + ".db")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        copy.unlink(missing_ok=True)
        with closing(sqlite3.connect(root / "studio.db")) as src, closing(sqlite3.connect(copy)) as out:
            src.backup(out)
            projects = out.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        count = 0
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:
            z.write(copy, "studio.db", zipfile.ZIP_DEFLATED)
            for path in [root / f for f in FILES] + [p for d in KEEP for p in sorted((root / d).rglob("*"))]:
                rel = path.relative_to(root)
                if path.is_file() and not path.is_symlink() and not any(x.startswith(".") for x in rel.parts):
                    z.write(path, rel.as_posix())
                    count += 1
            z.writestr(MARK, json.dumps({"format": 1, "made": time.time(), "projects": projects, "files": count}))
        part.replace(dest)
    finally:
        copy.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
    return {"projects": projects, "files": count, "bytes": dest.stat().st_size}


def restore(source: Path, root: Path) -> dict[str, int]:
    """Only into an empty folder, so a restore can never overwrite newer work. Every file is checked first."""
    source, root = Path(source).resolve(), Path(root).resolve()
    if root.exists() and any(root.iterdir()):
        raise ValueError(f"{root} is not empty. Restore into a new folder, so nothing is overwritten.")
    work = root.with_name(root.name + ".restoring")
    if work.exists():
        raise ValueError(f"{work} is left from an earlier restore. Look inside it, then delete it and try again.")
    try:
        with zipfile.ZipFile(source) as z:
            names = z.namelist()
            if MARK not in names or "studio.db" not in names or json.loads(z.read(MARK)).get("format") != 1:
                raise ValueError("That file is not a Grounded Studio backup.")
            for n in names:
                parts = n.split("/")
                if n not in (MARK, "studio.db", *FILES) and (parts[0] not in KEEP or any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts)):
                    raise ValueError("That backup holds a file that does not belong, so nothing was restored.")
            if sum(i.file_size for i in z.infolist()) + 512 * 1024 ** 2 > shutil.disk_usage(root.parent).free:
                raise ValueError("There is not enough free disk space to restore this backup.")
            if z.testzip():
                raise ValueError("The backup is damaged, so nothing was restored.")
            work.mkdir(parents=True)
            z.extractall(work)
        (work / MARK).unlink()
        with closing(sqlite3.connect(work / "studio.db")) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("The project list in this backup is damaged, so nothing was restored.")
            missing = [n for n, p, sha in db.execute("SELECT name,path,sha256 FROM assets")
                       if Path(p).name != p or not (work / "assets" / p).is_file() or file_hash(work / "assets" / p) != sha]
            projects = db.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
            db.execute("UPDATE jobs SET state='failed',error='This was still rendering when the backup was made.' WHERE state IN('queued','running')")
            db.commit()
        if missing:
            raise ValueError(f"Footage is missing or damaged in this backup: {', '.join(missing[:5])}. Nothing was restored.")
        if root.exists():
            root.rmdir()
        work.replace(root)
    except (zipfile.BadZipFile, sqlite3.DatabaseError, json.JSONDecodeError):
        raise ValueError("That file is damaged or is not a Grounded Studio backup.") from None
    finally:
        if source.exists() and work.exists():
            shutil.rmtree(work, ignore_errors=True)
    return {"projects": projects, "files": len(names) - 2}
