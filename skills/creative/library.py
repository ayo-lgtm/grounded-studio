"""Find, check and run creative skills.

A skill is one folder per released version: skill.json (the contract), skill.py (the code) and sample.json
(a real input with the output it gave). A skill suggests changes; it never saves, publishes or spends.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import types
from pathlib import Path
from typing import Any, Literal, Protocol

from grounded.production import document
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parent
COLLECTIONS = ("Strategy and research", "Writing and direction", "Instagram and distribution", "Animation and cinematography",
               "Editing and postproduction", "Speech and audio", "Product and business content", "Quality and growth")
PERMISSIONS = {
    "project:read": "Reads the project you give it",
    "project:suggest": "Suggests edits for you to accept",
    "media:read": "Opens the footage named in the project",
    "process:ffmpeg": "Runs FFmpeg on this computer",
    "files:write": "Writes new files into the studio's own folder",
}
# Skills get numbers, text and dates from here. Files, processes and media come only through the context, which checks permission.
IMPORTS = {"__future__", "collections", "csv", "datetime", "difflib", "fractions", "io", "itertools", "json", "math", "re", "statistics",
           "typing", "urllib.parse", "zoneinfo", "numpy", "pydantic", "skia", "skills.creative", "skills.creative.common",
           "grounded.production", "grounded.production.brands", "grounded.production.document", "grounded.production.gfx",
           "grounded.production.planner", "grounded.production.scenes"}
FORBIDDEN = {"open", "eval", "exec", "compile", "__import__", "input", "breakpoint", "globals", "vars", "getattr", "setattr", "delattr"}
SHOT_PATHS = re.compile(r"(line|hold|enter|leave|scene|scene\.(type|asset|action|label|text|headline|cta|disclaimer|tone|emphasis|trim_in|speed|focus|zooms))")
DOC_PATHS = re.compile(r"(hooks|captions\.(on|size|y)|music\.(mood|db)|voice\.(on|rate)|brand\.pronounce)")


class SkillError(ValueError):
    """Something the person can act on: a missing skill, a bad input, or a refused permission."""


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot: str | None = None
    path: str
    value: Any
    why: str


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{2,40}$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    title: str
    collection: Literal[COLLECTIONS]  # type: ignore[valid-type]
    job: str
    fails_when: str
    limits: str
    permissions: list[Literal[tuple(PERMISSIONS)]]  # type: ignore[valid-type]
    models: list[str] = []
    provenance: dict[str, Any]


class Context(Protocol):
    def check(self, payload: Any) -> None: ...
    def media(self, asset_id: str) -> dict[str, Any]: ...
    def folder(self) -> Path: ...


class LocalContext:
    """The studio's own store. Private briefing material is refused before a skill sees anything."""

    def __init__(self, store: Any):
        self.store = store

    def check(self, payload: Any) -> None:
        self.store.check_boundary(payload)

    def media(self, asset_id: str) -> dict[str, Any]:
        a = self.store.asset(asset_id)
        if a["workspace"] != "creative":
            raise PermissionError("Private briefing material cannot be used in Creative Studio.")
        return {k: a[k] for k in ("id", "name", "file", "sha256", "probe", "rights", "rights_note", "concept")}

    def folder(self) -> Path:
        d = self.store.root / "skill-files"
        d.mkdir(exist_ok=True)
        return d


class SampleContext:
    """The two bundled sample videos, so previews and samples run without a project."""

    FILES = {"ast_samplescreen": ("screen.mp4", 1, 780, 1600, 7.0), "ast_sampleclip": ("kitchen.mp4", 0, 1080, 1920, 6.0)}

    def __init__(self, folder: Path):
        self._folder = Path(folder)

    def check(self, payload: Any) -> None:
        pass

    def media(self, asset_id: str) -> dict[str, Any]:
        if asset_id not in self.FILES:
            raise KeyError("asset not found")
        file, concept, w, h, secs = self.FILES[asset_id]
        path = Path(document.__file__).parent / "media" / file
        return {"id": asset_id, "name": file, "file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "probe": {"width": w, "height": h, "duration": secs, "audio": False}, "rights": "synthetic", "rights_note": "", "concept": concept}

    def folder(self) -> Path:
        return self._folder


class Access:
    """What one running skill may touch. Anything its contract did not ask for is refused here."""

    def __init__(self, ctx: Context | None, manifest: Manifest):
        self._ctx, self._m = ctx, manifest

    def _need(self, permission: str) -> Context:
        if permission not in self._m.permissions:
            raise SkillError(f"{self._m.title} did not declare permission for: {PERMISSIONS[permission].lower()}.")
        if self._ctx is None:
            raise SkillError(f"{self._m.title} needs an open studio to read footage or write files.")
        return self._ctx

    def media(self, asset_id: str) -> dict[str, Any]:
        """Facts about an asset. The path stays out, so it cannot leak into a result."""
        try:
            return {k: v for k, v in self._need("media:read").media(asset_id).items() if k != "file"}
        except KeyError:
            raise SkillError(f"The footage {asset_id} is not in this studio.") from None

    def ffmpeg(self, asset_id: str, *args: str, out: str | None = None, timeout: int = 180) -> tuple[bytes, str]:
        """Decode an asset with these output options. Output goes to memory, or to a new file called ``out``."""
        ctx = self._need("process:ffmpeg")
        self._need("media:read")
        self.media(asset_id)
        if any(re.search(r"(^|[=,:;])(a?movie|[a-z]+://)|^-(i|f?filter_script|dump)", a) for a in args):
            raise SkillError("That FFmpeg option is not allowed in a skill.")
        cmd = ["ffmpeg", "-y", "-nostdin", "-hide_banner", "-nostats", "-protocol_whitelist", "file,pipe", "-i", ctx.media(asset_id)["file"], *args]
        cwd = ctx.folder() if "files:write" in self._m.permissions else None
        if out:
            self._need("files:write")
        cmd.append(self._name(out) if out else "-")
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd)
        except FileNotFoundError:
            raise SkillError("FFmpeg is not installed.") from None
        except subprocess.TimeoutExpired:
            raise SkillError("FFmpeg took too long on this footage. Try a shorter clip.") from None
        log = p.stderr.decode("utf-8", "replace")
        if p.returncode:
            raise SkillError("FFmpeg could not process this footage: " + (log.strip().splitlines() or ["no reason given"])[-1][:200])
        return p.stdout, log

    @staticmethod
    def _name(name: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,80}\.(png|mp4|csv|trf)", name):
            raise SkillError("A skill may only write plainly named files into the studio's folder.")
        return name

    def write(self, name: str, data: bytes) -> str:
        """Save a file and return its name. Files are named by content, so a repeat run reuses them."""
        folder = self._need("files:write").folder()
        stem, ext = self._name(name).rsplit(".", 1)
        final = f"{stem}-{hashlib.sha256(data).hexdigest()[:12]}.{ext}"
        if not (folder / final).is_file():
            tmp = folder / f".{final}.{os.getpid()}"
            tmp.write_bytes(data)
            tmp.replace(folder / final)
        return final

    def adopt(self, name: str) -> str:
        """Rename a file FFmpeg just made to its content name."""
        path = self._need("files:write").folder() / self._name(name)
        final = self.write(name, path.read_bytes())
        path.unlink()
        return final

    def drop(self, name: str) -> None:
        (self._need("files:write").folder() / self._name(name)).unlink(missing_ok=True)


def fingerprint(folder: Path) -> str:
    """One hash over a version's files, the same on Windows and Linux."""
    h = hashlib.sha256()
    for name in ("skill.json", "skill.py", "sample.json"):
        h.update(name.encode() + b"\0" + (folder / name).read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def review(source: str) -> list[str]:
    """Names in a skill's code that it may not use. This catches mistakes; it is not a sandbox for hostile code."""
    bad = []
    for node in ast.walk(ast.parse(source)):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or "."] if isinstance(node, ast.ImportFrom) else []
        bad += [f"import {n}" for n in names if n not in IMPORTS]
        if isinstance(node, ast.Name) and node.id in FORBIDDEN:
            bad.append(node.id)
        if isinstance(node, ast.Attribute) and (node.attr.startswith("__") or node.attr in {"_ctx", "_need", "_m"}):
            bad.append("." + node.attr)
    return bad


def _order(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


class Library:
    def __init__(self, state: Path | None = None, root: Path = ROOT):
        """``state`` is where this studio keeps its on/off and version choices. Without it, choices last until the program ends."""
        self.root, self.state_path = Path(root), Path(state) if state else None
        self.lock = json.loads((self.root / "library.lock.json").read_text(encoding="utf-8"))
        self._mutex = threading.RLock()
        self._loaded: dict[tuple[str, str], types.ModuleType] = {}
        self._state: dict[str, dict[str, Any]] = {}
        if self.state_path and self.state_path.is_file():
            self._state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.skills: dict[str, dict[str, Manifest]] = {}
        for path in sorted((self.root / "collections").glob("*/*/skill.json")):
            m = Manifest.model_validate_json(path.read_text(encoding="utf-8"))
            if (m.id, m.version) != (path.parent.parent.name, path.parent.name):
                raise SkillError(f"{path} does not match its folder")
            self.skills.setdefault(m.id, {})[m.version] = m

    # choosing
    def versions(self, skill_id: str) -> list[str]:
        if skill_id not in self.skills:
            raise SkillError(f"There is no skill called {skill_id}.")
        return sorted(self.skills[skill_id], key=_order, reverse=True)

    def active(self, skill_id: str) -> str:
        pinned = self._state.get(skill_id, {}).get("version")
        have = self.versions(skill_id)
        return pinned if pinned in have else have[0]

    def enabled(self, skill_id: str) -> bool:
        self.versions(skill_id)
        return bool(self._state.get(skill_id, {}).get("enabled", True))

    def _save(self, skill_id: str, **kw: Any) -> None:
        with self._mutex:
            self._state.setdefault(skill_id, {}).update(kw)
            if self.state_path:
                self.state_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.state_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self._state, indent=2, sort_keys=True), encoding="utf-8")
                tmp.replace(self.state_path)

    def enable(self, skill_id: str, on: bool = True) -> None:
        self.versions(skill_id)
        self._save(skill_id, enabled=on)

    def use_version(self, skill_id: str, version: str | None) -> None:
        """Roll back or forward. None follows the newest release."""
        if version is not None and version not in self.versions(skill_id):
            raise SkillError(f"{skill_id} has no version {version}.")
        self._save(skill_id, version=version)

    def search(self, text: str = "", collection: str = "") -> list[dict[str, Any]]:
        words = text.lower().split()
        out = []
        for sid in self.skills:
            m = self.skills[sid][self.active(sid)]
            hay = f"{m.id} {m.title} {m.collection} {m.job}".lower()
            if all(w in hay for w in words) and collection in ("", m.collection):
                out.append(((-sum(w in m.title.lower() for w in words), COLLECTIONS.index(m.collection), m.title),
                            {"id": sid, "title": m.title, "collection": m.collection, "job": m.job, "version": m.version,
                             "enabled": self.enabled(sid)}))
        return [x for _, x in sorted(out, key=lambda p: p[0])]

    def preview(self, skill_id: str, version: str | None = None) -> dict[str, Any]:
        version = version or self.active(skill_id)
        mod = self._load(skill_id, version)
        m = self.skills[skill_id][version]
        return {**m.model_dump(), "permissions": {p: PERMISSIONS[p] for p in m.permissions}, "enabled": self.enabled(skill_id),
                "versions": self.versions(skill_id), "sha256": self.lock[f"{skill_id}@{version}"],
                "input": mod.Input.model_json_schema(), "output": mod.Output.model_json_schema(), "sample": self.sample(skill_id, version)}

    def sample(self, skill_id: str, version: str | None = None) -> dict[str, Any]:
        """The released example. "@sample-ad" in its input stands for the shared sample project."""
        s = json.loads((self._dir(skill_id, version or self.active(skill_id)) / "sample.json").read_text(encoding="utf-8"))
        if s["input"].get("doc") == "@sample-ad":
            s["input"]["doc"] = json.loads((ROOT / "shared" / "sample_ad.json").read_text(encoding="utf-8"))
        return s

    # running
    def _dir(self, skill_id: str, version: str) -> Path:
        if version not in self.versions(skill_id):
            raise SkillError(f"{skill_id} has no version {version}.")
        return self.root / "collections" / skill_id / version

    def _load(self, skill_id: str, version: str) -> types.ModuleType:
        folder, key = self._dir(skill_id, version), (skill_id, version)
        with self._mutex:
            if key not in self._loaded:
                if self.lock.get(f"{skill_id}@{version}") != fingerprint(folder):
                    raise SkillError(f"{skill_id} {version} has changed since it was released, so it will not run.")
                source = (folder / "skill.py").read_text(encoding="utf-8")
                if bad := review(source):
                    raise SkillError(f"{skill_id} {version} uses something skills may not: {', '.join(bad)}")
                name = f"creative_skill_{skill_id.replace('-', '_')}_{version.replace('.', '_')}"
                spec = importlib.util.spec_from_file_location(name, folder / "skill.py")
                mod = importlib.util.module_from_spec(spec)
                sys.modules[name] = mod
                spec.loader.exec_module(mod)
                self._loaded[key] = mod
            return self._loaded[key]

    def run(self, skill_id: str, payload: dict[str, Any], context: Context | None = None) -> dict[str, Any]:
        """Run the chosen version. Returns {"output", "changes", "provenance"}; keep provenance in the project manifest."""
        version = self.active(skill_id)
        m = self.skills[skill_id][version]
        if not self.enabled(skill_id):
            raise SkillError(f"{m.title} is turned off.")
        mod = self._load(skill_id, version)
        if context is not None:
            context.check(payload)
        try:
            given = mod.Input.model_validate(payload)
        except ValidationError as exc:
            e = exc.errors()[0]
            raise SkillError(f"{m.title} needs a different {'.'.join(str(x) for x in e['loc']) or 'input'}: {e['msg']}") from None
        made = mod.run(given, Access(context, m))
        output = mod.Output.model_validate(made).model_dump(mode="json")
        changes = output.pop("changes", [])
        if changes and "project:suggest" not in m.permissions:
            raise SkillError(f"{m.title} did not declare permission for: suggesting edits.")
        for c in changes:
            _allowed(c)
        canon = json.dumps(payload, sort_keys=True, default=str).encode()
        return {"output": output, "changes": changes, "provenance": {
            "skill": skill_id, "version": version, "sha256": self.lock[f"{skill_id}@{version}"],
            "input_sha256": hashlib.sha256(canon).hexdigest(), "permissions": m.permissions, "cost_usd": 0.0}}

    def check_samples(self) -> list[str]:
        """Run every released version against its own sample. Returns what differs."""
        wrong = []
        for sid in self.skills:
            for v in self.versions(sid):
                one = Library(root=self.root)
                one.use_version(sid, v)
                s = self.sample(sid, v)
                with tempfile.TemporaryDirectory() as tmp:
                    got = one.run(sid, s["input"], SampleContext(Path(tmp)))
                if _steady(got["output"]) != _steady(s["output"]) or _steady(got["changes"]) != _steady(s["changes"]):
                    wrong.append(f"{sid}@{v}")
        return wrong


def _steady(value: Any) -> Any:
    """Drop content hashes from file names: encoders and font smoothing differ a little between computers."""
    return json.loads(re.sub(r"-[0-9a-f]{12}\.(png|mp4)", r".\1", json.dumps(value)))


def _allowed(c: dict[str, Any]) -> None:
    if not (SHOT_PATHS if c["shot"] else DOC_PATHS).fullmatch(c["path"]):
        raise SkillError(f"A skill may not change {c['path']}.")


def apply(doc: dict[str, Any], changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Put accepted changes into a copy of the project. Locked shots are left alone and reported."""
    new, done, skipped = copy.deepcopy(doc), [], []
    shots = {s["id"]: s for s in new["shots"]}
    for c in changes:
        c = Change.model_validate(c).model_dump()
        _allowed(c)
        node = shots.get(c["shot"]) if c["shot"] else new
        if node is None or c["shot"] and node.get("locked"):
            skipped.append({**c, "reason": "this shot is locked" if node else "this shot no longer exists"})
            continue
        *parents, last = c["path"].split(".")
        for p in parents:
            node = node[p]
        node[last] = copy.deepcopy(c["value"])
        done.append(c)
    return {"doc": document.clean(new), "applied": done, "skipped": skipped}
