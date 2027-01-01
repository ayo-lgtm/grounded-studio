"""Projects, versions, assets, jobs and exports on this computer. SQLite plus content-addressed files."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

VIDEO_CODECS = {"h264", "hevc", "vp8", "vp9", "av1", "mpeg4", "prores", "mjpeg"}
MAX_ASSET_BYTES = 2 * 1024 ** 3
RIGHTS = {"own": "I made it or own it", "licensed": "I have a licence for this use", "synthetic": "Made for this project"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, doc TEXT NOT NULL, revision INTEGER NOT NULL,
  created REAL NOT NULL, updated REAL NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS versions(project_id TEXT NOT NULL, revision INTEGER NOT NULL, doc TEXT NOT NULL, note TEXT NOT NULL,
  at REAL NOT NULL, PRIMARY KEY(project_id, revision));
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, probe TEXT NOT NULL,
  rights TEXT NOT NULL, rights_note TEXT NOT NULL, concept INTEGER NOT NULL, workspace TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS uploads(id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, rights TEXT NOT NULL, note TEXT NOT NULL,
  concept INTEGER NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, revision INTEGER NOT NULL, quality TEXT NOT NULL,
  aspect TEXT NOT NULL, state TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0, export_id TEXT, created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS exports(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, revision INTEGER NOT NULL, quality TEXT NOT NULL,
  aspect TEXT NOT NULL, dir TEXT NOT NULL, evidence TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS brand_kits(id TEXT PRIMARY KEY, kit TEXT NOT NULL, revision INTEGER NOT NULL, created REAL NOT NULL,
  updated REAL NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
"""


class Conflict(RuntimeError):
    pass


class BadMedia(ValueError):
    pass


class Store:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        for d in ("assets", "uploads", "voice", "segments", "exports"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.root / "studio.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        with self.lock:
            self.db.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self.lock, self.db:
            yield self.db

    def one(self, sql: str, *a: Any) -> dict[str, Any] | None:
        with self.lock:
            row = self.db.execute(sql, a).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, *a: Any) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, a).fetchall()]

    # projects
    def check_boundary(self, doc: dict[str, Any]) -> None:
        """Refuse any mention of private footage, including in the brief and in openings that are not in use."""
        ids: set[str] = set()

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                node = list(node.values())
            if isinstance(node, list):
                for item in node:
                    walk(item)
            elif isinstance(node, str) and node.startswith("ast_"):
                ids.add(node)

        walk(doc)
        for aid in ids:
            row = self.one("SELECT workspace FROM assets WHERE id=?", aid)
            if row and row["workspace"] != "creative":
                raise PermissionError("Private briefing material cannot be used in Creative Studio.")

    def create(self, doc: dict[str, Any], note: str = "Created") -> dict[str, Any]:
        self.check_boundary(doc)
        pid, now = "prj_" + uuid.uuid4().hex[:12], time.time()
        with self.tx() as db:
            db.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,0)", (pid, doc["name"], json.dumps(doc), 1, now, now))
            db.execute("INSERT INTO versions VALUES(?,?,?,?,?)", (pid, 1, json.dumps(doc), note, now))
        return self.project(pid)

    def project(self, pid: str) -> dict[str, Any]:
        row = self.one("SELECT * FROM projects WHERE id=?", pid)
        if not row:
            raise KeyError("project not found")
        row["doc"] = json.loads(row["doc"])
        return row

    def projects(self) -> list[dict[str, Any]]:
        rows = self.all("SELECT id,name,revision,created,updated,doc FROM projects WHERE archived=0 ORDER BY updated DESC")
        for r in rows:
            doc = json.loads(r.pop("doc"))
            r.update(brand=doc["brand"]["name"], aspect=doc["format"]["aspect"], shots=len(doc["shots"]))
        return rows

    def save(self, pid: str, doc: dict[str, Any], base: int, note: str) -> dict[str, Any]:
        """Save on top of the revision the editor was looking at; refuse to overwrite someone else's change."""
        self.check_boundary(doc)
        with self.tx() as db:
            now = time.time()
            cur = db.execute("UPDATE projects SET doc=?, name=?, revision=revision+1, updated=? WHERE id=? AND revision=?",
                             (json.dumps(doc), doc["name"], now, pid, base))
            if cur.rowcount != 1:
                raise Conflict("This project changed in another window. Reload to see the latest version.")
            db.execute("INSERT INTO versions VALUES(?,?,?,?,?)", (pid, base + 1, json.dumps(doc), note, now))
        return self.project(pid)

    def versions(self, pid: str) -> list[dict[str, Any]]:
        return self.all("SELECT revision,note,at FROM versions WHERE project_id=? ORDER BY revision DESC", pid)

    def version(self, pid: str, revision: int) -> dict[str, Any]:
        row = self.one("SELECT doc FROM versions WHERE project_id=? AND revision=?", pid, revision)
        if not row:
            raise KeyError("version not found")
        return json.loads(row["doc"])

    def archive(self, pid: str, on: bool = True) -> None:
        with self.tx() as db:
            db.execute("UPDATE projects SET archived=? WHERE id=?", (int(on), pid))

    def delete(self, pid: str) -> None:
        """Remove a project, its history and its exports. Uploaded footage stays, because other projects may use it."""
        self.project(pid)
        with self.tx() as db:
            if db.execute("SELECT 1 FROM jobs WHERE project_id=? AND state IN('queued','running')", (pid,)).fetchone():
                raise Conflict("This project is still rendering. Cancel that first.")
            dirs = [r["dir"] for r in db.execute("SELECT dir FROM exports WHERE project_id=?", (pid,))]
            for table in ("versions", "jobs", "exports"):
                db.execute(f"DELETE FROM {table} WHERE project_id=?", (pid,))
            db.execute("DELETE FROM projects WHERE id=?", (pid,))
        for d in dirs:
            shutil.rmtree(self.root / "exports" / d, ignore_errors=True)

    # assets
    def begin_upload(self, name: str, size: int, rights: str, note: str, concept: bool) -> str:
        if rights not in RIGHTS:
            raise BadMedia("Say what rights you have to this file before uploading it.")
        if not 0 < size <= MAX_ASSET_BYTES:
            raise BadMedia("Files can be up to 2 GB.")
        if shutil.disk_usage(self.root).free < size + 512 * 1024 ** 2:
            raise BadMedia("There is not enough free disk space for this file.")
        uid = "up_" + uuid.uuid4().hex
        clean = re.sub(r"[^\w .()-]", "_", Path(name.replace("\\", "/")).name)[:120] or "upload"
        with self.tx() as db:
            db.execute("INSERT INTO uploads VALUES(?,?,?,?,?,?,?)", (uid, clean, size, rights, note[:500], int(concept), time.time()))
        (self.root / "uploads" / uid).touch()
        return uid

    def upload_status(self, uid: str) -> dict[str, Any]:
        row = self.one("SELECT * FROM uploads WHERE id=?", uid)
        if not row:
            raise KeyError("upload not found")
        return {**row, "received": (self.root / "uploads" / uid).stat().st_size}

    def append(self, uid: str, offset: int, chunk: bytes) -> dict[str, Any]:
        with self.lock:
            st = self.upload_status(uid)
            if offset != st["received"]:
                raise Conflict(f"expected offset {st['received']}")
            if offset + len(chunk) > st["size"]:
                raise BadMedia("The file is larger than announced.")
            with (self.root / "uploads" / uid).open("ab") as fh:
                fh.write(chunk)
        return self.upload_status(uid)

    def finish_upload(self, uid: str) -> dict[str, Any]:
        st = self.upload_status(uid)
        if st["received"] != st["size"]:
            raise Conflict("The upload is not finished.")
        path = self.root / "uploads" / uid
        try:
            asset = self.add_asset(path, st["name"], st["rights"], st["note"], bool(st["concept"]))
        finally:
            path.unlink(missing_ok=True)
            with self.tx() as db:
                db.execute("DELETE FROM uploads WHERE id=?", (uid,))
        return asset

    def add_asset(self, path: Path, name: str, rights: str, note: str = "", concept: bool = False) -> dict[str, Any]:
        probe = probe_video(path)
        digest = file_hash(path)
        dest = self.root / "assets" / f"{digest}.media"
        if not dest.exists():
            shutil.copyfile(path, dest)
        aid = "ast_" + uuid.uuid4().hex[:12]
        with self.tx() as db:
            db.execute("INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (aid, name, dest.name, digest, json.dumps(probe), rights, note, int(concept), "creative", time.time()))
        return self.asset(aid)

    def asset(self, aid: str) -> dict[str, Any]:
        row = self.one("SELECT * FROM assets WHERE id=?", aid)
        if not row:
            raise KeyError("asset not found")
        row["probe"] = json.loads(row["probe"])
        row["file"] = str(self.root / "assets" / row.pop("path"))
        return row

    def used_by(self, aid: str) -> list[str]:
        """Projects that use this footage now or in a version someone could restore."""
        rows = self.all("SELECT DISTINCT p.name FROM projects p LEFT JOIN versions v ON v.project_id=p.id WHERE instr(p.doc,?)>0 OR instr(v.doc,?)>0", aid, aid)
        return [r["name"] for r in rows]

    def delete_asset(self, aid: str) -> None:
        with self.lock:
            a, users = self.asset(aid), self.used_by(aid)
            if users:
                raise Conflict(f"This is used in {', '.join(users[:3])}{' and others' if len(users) > 3 else ''}. Delete those projects first.")
            with self.tx() as db:
                db.execute("DELETE FROM assets WHERE id=?", (aid,))
            if not self.one("SELECT 1 FROM assets WHERE sha256=?", a["sha256"]):
                for path in (Path(a["file"]), self.root / "assets" / f"{a['sha256']}.jpg"):
                    path.unlink(missing_ok=True)

    def assets(self) -> list[dict[str, Any]]:
        return [self.asset(r["id"]) for r in self.all("SELECT id FROM assets ORDER BY created DESC")]


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def probe_video(path: Path) -> dict[str, Any]:
    """Trust the decoder, not the file name."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-show_format", "-show_streams", "-of", "json",
                              str(path)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        data = json.loads(out.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        raise BadMedia("This file could not be read as video.") from None
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    dur = float((data.get("format") or {}).get("duration") or 0)
    if out.returncode or not v or v.get("codec_name") not in VIDEO_CODECS or dur < 0.2:
        raise BadMedia("This file is not a video we can use. Try an MP4, MOV or WebM.")
    w, h = int(v["width"]), int(v["height"])
    turn = next((abs(int(s.get("rotation", 0))) for s in v.get("side_data_list", []) if "rotation" in s), 0)
    if turn in (90, 270):
        w, h = h, w
    if not (16 <= w <= 8192 and 16 <= h <= 8192):
        raise BadMedia("This video's size is not supported.")
    return {"width": w, "height": h, "duration": round(dur, 3), "codec": v["codec_name"],
            "audio": any(s.get("codec_type") == "audio" for s in data["streams"])}
