"""Local studio API: projects, uploads, previews, renders and exports. Loopback only; nothing leaves this computer."""
from __future__ import annotations

import copy
import io
import json
import os
import shutil
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import skia
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationError

from grounded.production import document, pipeline, planner, samples, segment, voice
from grounded.production import gfx as g
from grounded.production.store import RIGHTS, BadMedia, Conflict, Store
from skills.creative import Library
from skills.creative.web import skills_router

from .brands_api import brands_router, every, resolve
from .campaigns_api import campaigns_router
from .providers_api import Gateway, providers_router

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
EXPORT_FILES = {
    "video.mp4": "video/mp4", "captions.srt": "application/x-subrip", "captions.vtt": "text/vtt", "thumbnail.jpg": "image/jpeg",
    "copy.txt": "text/plain", "rights.json": "application/json", "project.json": "application/json",
}
CHUNK = 8 * 1024 * 1024


def local_only(request: Request) -> None:
    """Refuse DNS rebinding and other websites posting to this server."""
    if urlsplit(f"//{request.headers.get('host', '')}").hostname not in LOCAL_HOSTS:
        raise HTTPException(403, "The studio only answers on this computer.")
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD"}:
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            raise HTTPException(403, "Requests from other sites are refused.")
        if request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
            raise HTTPException(403, "Requests from other sites are refused.")


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    brand_id: str = "popmiles"
    brand_name: str = Field(default="", max_length=60)
    accent: str = "#2456a6"
    brief: document.Brief


class SaveIn(BaseModel):
    doc: dict[str, Any]
    base: int
    note: str = Field(default="Edited", max_length=120)


class BaseIn(BaseModel):
    base: int


class HookIn(BaseIn):
    hook_id: str


class RestoreIn(BaseIn):
    revision: int


class RenderIn(BaseModel):
    quality: Literal["draft", "final"] = "draft"
    aspect: document.Aspect | None = None


class PreflightIn(RenderIn):
    doc: dict[str, Any] | None = None


class FrameIn(BaseModel):
    doc: dict[str, Any]
    shot_id: str
    t: float = Field(ge=0, le=600)
    aspect: document.Aspect | None = None


class HelperFileIn(BaseModel):
    file: str = Field(max_length=120)
    source: str = Field(max_length=80)


class UploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int
    rights: str
    note: str = ""
    concept: bool = False


def build(root: Path, gate: Gateway | None = None) -> tuple[APIRouter, Store, pipeline.Runner]:
    store = Store(root)
    runner = pipeline.Runner(store)
    api = APIRouter(prefix="/api/studio", dependencies=[Depends(local_only)])
    draw_lock = threading.Lock()
    sample_lock = threading.Lock()

    def guard(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except KeyError as exc:
            raise HTTPException(404, str(exc.args[0]) if exc.args else "not found") from None
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except ValidationError as exc:
            e = exc.errors()[0]
            raise HTTPException(422, f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}") from None
        except (BadMedia, ValueError, PermissionError) as exc:
            raise HTTPException(422, str(exc)) from None
        except voice.VoiceUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    def checked(raw: dict[str, Any]) -> dict[str, Any]:
        doc = document.clean(raw)
        for s in doc["shots"]:
            if s["scene"].get("asset"):
                store.asset(s["scene"]["asset"])
        return doc

    def view(pid: str) -> dict[str, Any]:
        p = store.project(pid)
        exports = []
        for e in store.all("SELECT id,revision,quality,aspect,evidence,created FROM exports WHERE project_id=? ORDER BY created DESC LIMIT 30", pid):
            exports.append({**e, "evidence": json.loads(e["evidence"])})
        return {**p, "versions": store.versions(pid)[:200], "exports": exports,
                "jobs": store.all("SELECT * FROM jobs WHERE project_id=? ORDER BY created DESC LIMIT 10", pid)}

    @api.get("/status")
    def status() -> dict[str, Any]:
        free = shutil.disk_usage(store.root).free
        voices = voice.available()
        problems = []
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            problems.append({"id": "ffmpeg", "text": "FFmpeg is not installed, so videos cannot be made.", "fix": "Install FFmpeg, then restart the studio."})
        if not voices:
            problems.append({"id": "voice", "text": "No local voice was found.", "fix": "Turn narration off, or install a voice."})
        if free < 2 * 1024 ** 3:
            problems.append({"id": "disk", "text": f"Only {free / 1024 ** 3:.1f} GB of disk space is left.", "fix": "Free some space before exporting."})
        return {"voices": voices, "problems": problems, "free_gb": round(free / 1024 ** 3, 1), "data_dir": str(store.root),
                "provider": {"name": "This computer", "state": "ready" if not problems else "needs attention", "cost": "No paid service is called"},
                "spent_usd": 0.0, "paid_generation": "off"}

    @api.get("/home")
    def home() -> dict[str, Any]:
        projects = store.projects()
        for p in projects:
            last = store.one("SELECT id,quality,revision FROM exports WHERE project_id=? ORDER BY created DESC LIMIT 1", p["id"])
            p["last_export"] = last
        recent = store.all("SELECT e.id,e.project_id,p.name,e.quality,e.aspect,e.created FROM exports e JOIN projects p ON p.id=e.project_id "
                           "WHERE e.quality='final' AND p.archived=0 ORDER BY e.created DESC LIMIT 8")
        jobs = store.all("SELECT j.*,p.name FROM jobs j JOIN projects p ON p.id=j.project_id WHERE j.state IN('queued','running') ORDER BY j.created")
        failed = store.all("SELECT j.*,p.name FROM jobs j JOIN projects p ON p.id=j.project_id WHERE j.state='failed' AND p.archived=0 AND NOT EXISTS"
                           "(SELECT 1 FROM jobs n WHERE n.project_id=j.project_id AND n.created>j.created) ORDER BY j.created DESC LIMIT 5")
        archived = store.all("SELECT id,name,updated FROM projects WHERE archived=1 ORDER BY updated DESC")
        return {"projects": projects, "recent_exports": recent, "active": jobs, "failed": failed, "archived": archived}

    @api.get("/options")
    def options() -> dict[str, Any]:
        return {"brands": every(store), "channels": planner.CHANNELS, "rights": RIGHTS}

    # projects
    @api.post("/projects", status_code=201)
    def create(body: NewProject) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            if body.brief.channel not in planner.CHANNELS:
                raise ValueError("choose a channel from the list")
            kit = resolve(store, body.brand_id, body.brand_name.strip() or body.name, body.accent)
            for a in (body.brief.asset_id, body.brief.clip_id):
                if a:
                    store.asset(a)
            if not (kit.get("facts") or body.brief.promise.strip()):
                raise ValueError(f"Say what {kit['name']} does. The studio has no checked facts for it and will not invent any.")
            doc = planner.new_ad(body.name.strip(), body.brief.model_dump(exclude_none=True), kit)
            doc["voice"]["on"] = bool(voice.available())
            doc = checked(doc)
            return view(store.create(doc)["id"])
        return guard(go)

    @api.get("/projects/{pid}")
    def get(pid: str) -> dict[str, Any]:
        return guard(view, pid)

    @api.put("/projects/{pid}")
    def save(pid: str, body: SaveIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            p = store.save(pid, checked(body.doc), body.base, body.note)
            return {"revision": p["revision"], "doc": p["doc"], "updated": p["updated"]}
        return guard(go)

    @api.post("/projects/{pid}/opening")
    def opening(pid: str, body: HookIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            doc = copy.deepcopy(store.project(pid)["doc"])
            planner.set_hook(doc, body.hook_id)
            store.save(pid, checked(doc), body.base, "Changed the opening")
            return view(pid)
        return guard(go)

    @api.post("/projects/{pid}/restore")
    def restore(pid: str, body: RestoreIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            store.save(pid, store.version(pid, body.revision), body.base, f"Restored version {body.revision}")
            return view(pid)
        return guard(go)

    @api.post("/projects/{pid}/duplicate", status_code=201)
    def duplicate(pid: str) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            doc = copy.deepcopy(store.project(pid)["doc"])
            doc["name"] = f"{doc['name'][:110]} copy"
            return view(store.create(doc, "Copied from another project")["id"])
        return guard(go)

    @api.post("/projects/{pid}/archive")
    def archive(pid: str) -> dict[str, bool]:
        guard(store.project, pid)
        store.archive(pid)
        return {"archived": True}

    @api.post("/projects/{pid}/unarchive")
    def unarchive(pid: str) -> dict[str, bool]:
        guard(store.project, pid)
        store.archive(pid, False)
        return {"archived": False}

    @api.delete("/projects/{pid}")
    def delete(pid: str) -> dict[str, bool]:
        guard(store.delete, pid)
        return {"deleted": True}

    @api.post("/projects/{pid}/preflight")
    def preflight(pid: str, body: PreflightIn) -> dict[str, Any]:
        return guard(lambda: pipeline.preflight(store, checked(body.doc) if body.doc else store.project(pid)["doc"], body.quality, body.aspect))

    @api.post("/projects/{pid}/render", status_code=202)
    def render(pid: str, body: RenderIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            p = store.project(pid)
            if shutil.disk_usage(store.root).free < 1024 ** 3:
                raise ValueError("There is less than 1 GB of disk space left. Free some space first.")
            return runner.submit(pid, p["revision"], body.quality, body.aspect or p["doc"]["format"]["aspect"])
        return guard(go)

    @api.get("/jobs/{jid}")
    def job(jid: str) -> dict[str, Any]:
        return guard(runner.job, jid)

    @api.delete("/jobs/{jid}")
    def cancel(jid: str) -> dict[str, Any]:
        return guard(runner.cancel, jid)

    @api.post("/frame")
    def frame(body: FrameIn) -> Response:
        """One still, drawn by the same code as the export."""
        def go() -> Response:
            doc = checked(body.doc)
            tl = pipeline.timeline(store, doc)
            item = next((x for x in tl["items"] if x["shot"]["id"] == body.shot_id), None)
            if item is None:
                raise KeyError("shot not found")
            aspect = body.aspect or doc["format"]["aspect"]
            job = pipeline.segment_job(store, doc, item, aspect, "draft")
            w, h = (v // 2 for v in segment.SIZES[aspect])
            with draw_lock:
                media = segment.Media(job["assets"], job["fps"], 0.5)
                try:
                    surface, _ = g.canvas(w, h)
                    with surface as c:
                        c.scale(0.5, 0.5)
                        segment.draw_frame(c, job, min(body.t, item["duration"] - 1 / job["fps"]), media)
                    data = surface.makeImageSnapshot().encodeToData(skia.kJPEG, 86)
                finally:
                    media.close()
            return Response(bytes(data), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        return guard(go)

    # footage
    @api.get("/assets")
    def assets() -> list[dict[str, Any]]:
        return [{k: v for k, v in a.items() if k != "file"} for a in store.assets()]

    @api.delete("/assets/{aid}")
    def remove_asset(aid: str) -> dict[str, bool]:
        guard(store.delete_asset, aid)
        return {"deleted": True}

    @api.post("/assets/samples")
    def make_samples() -> dict[str, str]:
        with sample_lock:
            return samples.install(store)

    @api.post("/assets/from-helper", status_code=201)
    def from_helper(body: HelperFileIn) -> dict[str, Any]:
        """Add a clip a helper made from the person's footage. It keeps the rights of the clip it came from."""
        def go() -> dict[str, Any]:
            src, folder = store.asset(body.source), store.root / "skill-files"
            store.check_boundary({"asset": body.source})
            path = next((p for p in folder.glob("*.mp4") if p.name == body.file), None)
            if path is None:
                raise KeyError("That file is not here any more. Run the helper again.")
            a = store.add_asset(path, f"{src['name'][:100]} (repaired)", src["rights"], src["rights_note"], bool(src["concept"]))
            return {k: v for k, v in a.items() if k != "file"}
        return guard(go)

    @api.get("/assets/{aid}/file")
    def asset_file(aid: str) -> FileResponse:
        return FileResponse(guard(store.asset, aid)["file"], media_type="video/mp4")

    @api.get("/assets/{aid}/poster")
    def asset_poster(aid: str) -> Response:
        a = guard(store.asset, aid)
        dest = store.root / "assets" / f"{a['sha256']}.jpg"
        if not dest.is_file():
            subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe", "-ss", str(min(1.0, a["probe"]["duration"] / 2)),
                            "-i", a["file"], "-frames:v", "1", "-vf", "scale=360:-2", str(dest)], timeout=30)
        if not dest.is_file():
            raise HTTPException(404, "No preview picture for this file.")
        return FileResponse(dest, media_type="image/jpeg")

    @api.post("/uploads", status_code=201)
    def begin(body: UploadIn) -> dict[str, Any]:
        return {"id": guard(store.begin_upload, body.name, body.size, body.rights, body.note, body.concept), "chunk": CHUNK}

    @api.get("/uploads/{uid}")
    def upload_status(uid: str) -> dict[str, Any]:
        return guard(store.upload_status, uid)

    @api.put("/uploads/{uid}")
    async def append(uid: str, offset: int, request: Request) -> dict[str, Any]:
        buf = bytearray()
        async for part in request.stream():
            buf += part
            if len(buf) > CHUNK:
                raise HTTPException(413, "Send the file in smaller parts.")
        return guard(store.append, uid, offset, bytes(buf))

    @api.post("/uploads/{uid}/finish", status_code=201)
    def finish(uid: str) -> dict[str, Any]:
        a = guard(store.finish_upload, uid)
        return {k: v for k, v in a.items() if k != "file"}

    # exports
    def export_dir(eid: str) -> tuple[dict[str, Any], Path]:
        row = store.one("SELECT e.*,p.name FROM exports e JOIN projects p ON p.id=e.project_id WHERE e.id=?", eid)
        if not row:
            raise HTTPException(404, "export not found")
        return row, store.root / "exports" / row["dir"]

    def file_stem(row: dict[str, Any]) -> str:
        name = "".join(ch if ch.isalnum() else "-" for ch in row["name"]).strip("-").lower() or "video"
        return f"{name}-v{row['revision']}-{row['aspect'].replace(':', 'x')}"

    @api.get("/exports/{eid}/kit.zip")
    def kit(eid: str) -> Response:
        row, folder = export_dir(eid)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            for name in EXPORT_FILES:
                if (folder / name).is_file():
                    z.write(folder / name, name)
        return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{file_stem(row)}.zip"'})

    @api.get("/exports/{eid}/{name}")
    def export_file(eid: str, name: str, download: bool = False) -> FileResponse:
        row, folder = export_dir(eid)
        if name not in EXPORT_FILES or not (folder / name).is_file():
            raise HTTPException(404, "file not found")
        return FileResponse(folder / name, media_type=EXPORT_FILES[name], filename=f"{file_stem(row)}-{name}" if download else None)

    api.include_router(brands_router(store, guard))
    api.include_router(campaigns_router(store, guard))
    api.include_router(providers_router(store, gate or Gateway()))
    api.include_router(skills_router(Library(store.root / "skills.json"), store, checked))
    return api, store, runner


def data_root(fallback: Path) -> Path:
    return Path(os.environ.get("GROUNDED_STUDIO_DATA") or fallback)
