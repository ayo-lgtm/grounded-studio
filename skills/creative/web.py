"""HTTP routes for the skills screen. Mount inside the studio's own router so its local-only guard applies:

    api.include_router(skills_router(library, store, lambda raw: checked(raw)))
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from .library import COLLECTIONS, Library, LocalContext, apply


class RunIn(BaseModel):
    input: dict[str, Any]


class ChoiceIn(BaseModel):
    enabled: bool | None = None
    version: str | None = None
    follow_newest: bool = False


class ApplyIn(BaseModel):
    doc: dict[str, Any]
    changes: list[dict[str, Any]]


def skills_router(lib: Library, store: Any, checked: Callable[[dict[str, Any]], dict[str, Any]]) -> APIRouter:
    """``checked`` is the studio's own project check. Applying changes returns a project; saving it stays with the studio."""
    api = APIRouter(prefix="/skills")
    ctx = LocalContext(store)

    def guard(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]["msg"]) from None
        except (ValueError, PermissionError) as exc:
            raise HTTPException(422, str(exc)) from None
        except KeyError as exc:
            raise HTTPException(404, str(exc.args[0]) if exc.args else "not found") from None

    @api.get("")
    def search(q: str = "", collection: str = "") -> dict[str, Any]:
        return {"collections": COLLECTIONS, "skills": lib.search(q, collection)}

    @api.post("/apply")
    def accept(body: ApplyIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            store.check_boundary(body.model_dump())
            r = apply(checked(body.doc), body.changes)
            return {**r, "doc": checked(r["doc"])}
        return guard(go)

    @api.get("/files/{name}")
    def file(name: str) -> FileResponse:
        folder = ctx.folder()
        if name not in {p.name for p in folder.iterdir() if p.suffix in {".png", ".mp4", ".csv"}}:
            raise HTTPException(404, "file not found")
        return FileResponse(folder / name, headers={"X-Content-Type-Options": "nosniff"})

    @api.get("/{skill_id}")
    def preview(skill_id: str, version: str | None = None) -> dict[str, Any]:
        return guard(lambda: lib.preview(skill_id, version))

    @api.patch("/{skill_id}")
    def choose(skill_id: str, body: ChoiceIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            if body.version or body.follow_newest:
                lib.use_version(skill_id, body.version)
            if body.enabled is not None:
                lib.enable(skill_id, body.enabled)
            return lib.preview(skill_id)
        return guard(go)

    @api.post("/{skill_id}/run")
    def run(skill_id: str, body: RunIn) -> dict[str, Any]:
        return guard(lambda: lib.run(skill_id, body.input, ctx))

    return api
