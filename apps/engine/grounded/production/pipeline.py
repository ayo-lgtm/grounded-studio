"""Plan, price and render a project. A shot is rendered again only when something it shows has changed."""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import skia

from . import planner, props, scenes, sound, verify, voice
from .segment import SIZES
from .store import Store

LEAD, TAIL = 0.16, 0.34
WORKERS = max(1, min(4, (os.cpu_count() or 2) // 3))


SHOT_MB = 700  # one renderer and its encoder at full size, with room to spare
LOST_ENCODER = re.compile(r"OSError: \[Errno (22|32)\]|BrokenPipeError|MemoryError|Cannot allocate memory")


class Canceled(RuntimeError):
    pass


class EncoderLost(RuntimeError):
    """The encoder vanished part way, which is what running out of memory looks like."""


def free_mb() -> int | None:
    """Memory that can be used right now, or None when the system does not say."""
    try:
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in "abcdefg"]
            s = Status(length=ctypes.sizeof(Status))
            return int(s.b >> 20) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else None
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") >> 20
    except (AttributeError, OSError, ValueError):
        return None


def workers() -> int:
    """How many shots to draw at once: limited by the processor and by the memory free now."""
    free = free_mb()
    return WORKERS if free is None else max(1, min(WORKERS, free // SHOT_MB))


def timeline(store: Store, doc: dict[str, Any]) -> dict[str, Any]:
    """Speak what needs speaking and lay the shots end to end."""
    store.check_boundary(doc)  # before anything is read, spoken or drawn
    lines = [s["line"].strip() for s in doc["shots"]]
    takes: list[dict[str, Any] | None] = [None] * len(lines)
    if doc["voice"]["on"]:
        idx = [i for i, x in enumerate(lines) if x]
        for i, take in zip(idx, voice.speak([lines[i] for i in idx], doc["voice"]["id"], int(doc["voice"]["rate"]),
                                            doc["brand"].get("pronounce", {}), store.root / "voice")):
            takes[i] = take
    fps = doc["format"]["fps"]
    at, out = 0, []
    for s, line, take in zip(doc["shots"], lines, takes):
        spoken = take["duration"] if take else (planner.read_seconds(line) if line else 0)
        frames = math.ceil(max(float(s["hold"]), LEAD + spoken + TAIL if line else 0) * fps)
        words = take["words"] if take else voice._estimate(line.split(), spoken) if line else []
        words = [{"word": w["word"], "start": round(w["start"] + LEAD, 3), "end": round(w["end"] + LEAD, 3)} for w in words]
        take_id = take["key"] if take else "timed-" + hashlib.sha256(line.encode()).hexdigest()[:20]
        edit = s.get("cues")
        timed = bool(edit and edit["take"] == take_id and edit["words"][-1]["end"] <= frames / fps)
        if timed:
            words = edit["words"]
        out.append({"shot": s, "take": take, "take_id": take_id, "timed": timed, "words": words, "start": at / fps, "frames": frames, "duration": frames / fps})
        at += frames
    return {"items": out, "duration": at / fps, "fps": fps}


def shot_assets(shot: dict[str, Any]) -> list[str]:
    """Every video a shot shows: its own, and any app screen placed on top."""
    return [a for a in (shot["scene"].get("asset"), *(x.get("asset") for x in shot.get("layers", []))) if a]


def segment_job(store: Store, doc: dict[str, Any], item: dict[str, Any], aspect: str, quality: str) -> dict[str, Any]:
    s = item["shot"]
    assets, identity = {}, {}
    for aid in shot_assets(s):
        a = store.asset(aid)
        if a["workspace"] != "creative":
            raise PermissionError("Private briefing material cannot be used in Creative Studio.")
        assets[a["id"]] = {"path": a["file"], "width": a["probe"]["width"], "height": a["probe"]["height"], "concept": bool(a["concept"])}
        identity[a["id"]] = [a["sha256"], a["concept"]]
    kit = doc["brand"]
    brand = {k: kit.get(k) for k in ("name", "font", "palette", "logo", "tagline", "descriptor")}
    job = {"scene": {k: v for k, v in s["scene"].items() if k != "volume"}, "layers": s.get("layers", []), "words": item["words"], "duration": item["duration"], "frames": item["frames"], "fps": doc["format"]["fps"],
           "aspect": aspect, "quality": quality, "captions": doc["captions"], "brand": brand, "enter": s["enter"], "leave": s["leave"]}
    if doc.get("notice"):
        job["notice"] = doc["notice"]
    key = hashlib.sha256(json.dumps([scenes.RENDERER_VERSION, skia.__version__, job, identity], sort_keys=True).encode()).hexdigest()[:40]
    return {**job, "assets": assets, "key": key, "out": str(store.root / "segments" / f"{key}.mp4")}


def preflight(store: Store, doc: dict[str, Any], quality: str, aspect: str | None = None) -> dict[str, Any]:
    """Say exactly which shots would render, and what it would cost."""
    aspect = aspect or doc["format"]["aspect"]
    tl = timeline(store, doc)
    shots = []
    for it in tl["items"]:
        job = segment_job(store, doc, it, aspect, quality)
        shots.append({"id": it["shot"]["id"], "start": round(it["start"], 3), "duration": round(it["duration"], 3), "words": it["words"],
                      "reuse": Path(job["out"]).is_file(), "key": job["key"], "take": it["take_id"],
                      "timing": "yours" if it["timed"] else it["take"]["timing"] if it["take"] else "estimated"})
    todo = [s for s in shots if not s["reuse"]]
    per_frame = 0.28 if quality == "final" else 0.08  # measured on an 8-core laptop
    secs = sum(s["duration"] for s in todo) * tl["fps"] * per_frame / workers() + 6
    return {"duration": round(tl["duration"], 2), "shots": shots, "render": len(todo), "reuse": len(shots) - len(todo), "mix": mix_key(doc, tl),
            "est_seconds": round(secs), "est_cost_usd": 0.0,
            "cost_note": "Runs on this computer. No paid service is called. Electricity is not counted.",
            "warnings": warnings(store, doc, tl)}


def mix_key(doc: dict[str, Any], tl: dict[str, Any]) -> str:
    """Changes when the sound would change, so a preview with old music is never called up to date."""
    parts = [[it["frames"], it["take_id"] if it["take"] else "", it["shot"]["enter"], it["shot"]["scene"]["type"],
              [it["shot"]["scene"].get(k) for k in ("asset", "trim_in", "speed")] if it["shot"]["scene"].get("volume") else 0,
              it["shot"]["scene"].get("volume", 0), [it["shot"]["scene"].get(k) for k in ("objects", "away", "early")]] for it in tl["items"]]
    return hashlib.sha256(json.dumps([tl["fps"], doc["music"], parts], sort_keys=True).encode()).hexdigest()[:24]


SELF = re.compile(r"\b(i|i'm|i've|i'd|i'll|me|my|mine|myself)\b", re.I)


def person_problems(store: Store, doc: dict[str, Any]) -> list[dict[str, str]]:
    """A made-up person must be labelled, and cannot claim to have used anything."""
    made_up = "person" in doc.get("notice", "").lower()
    for s in doc["shots"]:
        for a in map(store.asset, shot_assets(s)):
            if a["rights"] == "synthetic" and "person" in f"{a['name']} {a['rights_note']}".lower():
                made_up = True
    if not made_up:
        return []
    out = [] if doc.get("notice") else [{"shot": "", "text": "A person in this ad was made by AI. Add the label “AI-generated person” under Look."}]
    return out + [{"shot": s["id"], "text": "An AI-generated person cannot speak from experience. Say “you”, not “I” or “my”."}
                  for s in doc["shots"] if SELF.search(s["line"].replace("\u2019", "'"))]


EARLY = 9.0  # seconds within which a viewer should know what this is for
COMMON = set("about after again also because been before being does down each even every from have here into it's just like made make more most much only other over "
             "that that's their them then there these they this those what when where which will with without your you're yours today".split())


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z']{4,}", text.lower().replace("\u2019", "'")) if w not in COMMON}


def message_problems(doc: dict[str, Any], tl: dict[str, Any]) -> list[str]:
    """Would someone who watched once know what this is for? Props and jokes may support the message, never replace it."""
    from .planner import main_message
    if not any(s["purpose"] in {"Hook", "Call to action"} for s in doc["shots"]):
        return []  # a film or a briefing, not an ad
    message = main_message(doc["brief"], doc["brand"])
    if not message:
        return ["This ad has no main message. Say the one thing people should remember."]
    out, items = [], tl["items"]
    name = _stems(doc["brand"]["name"])
    said = [(it["start"] + w["start"], w["word"]) for it in items for w in it["words"]]
    early = _stems(" ".join(w for at, w in said if at < EARLY))
    wanted = _stems(message) - name
    if wanted and len(wanted & early) < min(2, len(wanted)):
        out.append(f"The main message is not clear in the first {EARLY:.0f} seconds. It is: {message}")
    total = tl["duration"] or 1
    share = lambda kinds: sum(it["duration"] for it in items if it["shot"]["scene"]["type"] in kinds) / total  # noqa: E731
    props, product = share({"objects", "character"}), share({"screen", "footage"})
    if props > 0.34 and props > product:
        out.append(f"Props and characters fill {props:.0%} of this ad, and the product {product:.0%}. People may remember the props instead.")
    cards = sum(it["duration"] for it in items if it["shot"]["scene"]["type"] in {"kinetic", "reveal", "endcard"}
                and not any(x["kind"] == "screen" for x in it["shot"].get("layers", []))) / total
    if cards > 0.5:
        out.append(f"Words and logos fill {cards:.0%} of this ad. Show a person or the product instead.")
    last = next((it["shot"]["line"] for it in reversed(items) if it["shot"]["line"].strip()), "")
    if last and not planner.ASK.search(last):
        out.append("Nobody asks the viewer to do anything. End by saying what to do, such as “Tap below and start free.”")
    return out


def warnings(store: Store, doc: dict[str, Any], tl: dict[str, Any]) -> list[dict[str, str]]:
    from .brands import claim_problems, opening_problems, vague_words
    out = []
    target = float(doc["brief"].get("duration", 25))
    if abs(tl["duration"] - target) > 5:
        out.append({"shot": "", "text": f"Runs {tl['duration']:.0f} seconds. You asked for about {target:.0f}."})
    out += [{"shot": "", "text": p} for p in message_problems(doc, tl)] + person_problems(store, doc)
    for it in tl["items"]:
        s = it["shot"]
        out += [{"shot": s["id"], "text": p} for p in claim_problems(s["line"], doc["brand"]) + vague_words(s["line"])]
        if s["purpose"] == "Hook":
            out += [{"shot": s["id"], "text": p} for p in opening_problems(s["line"], doc["brand"])]
        if s.get("cues") and not it["timed"]:
            out.append({"shot": s["id"], "text": "The narration changed, so your caption timing for this shot is not being used."})
        for layer in s.get("layers", []):
            if layer["kind"] == "screen":
                a = store.asset(layer["asset"])
                if a["probe"]["duration"] - layer.get("trim_in", 0) < min(layer.get("end", 1e9), it["duration"]) - layer.get("start", 0) - 0.1:
                    out.append({"shot": s["id"], "text": f"{a['name']} is shorter than its time on screen, so its last frame will hold."})
            if layer.get("start", 0) >= it["duration"]:
                out.append({"shot": s["id"], "text": f"A {layer['kind']} layer starts after this shot ends."})
        if s["scene"].get("asset"):
            a = store.asset(s["scene"]["asset"])
            if s["scene"].get("volume") and not a["probe"]["audio"]:
                out.append({"shot": s["id"], "text": f"{a['name']} has no sound to play."})
            left = a["probe"]["duration"] - s["scene"].get("trim_in", 0)
            if left / s["scene"].get("speed", 1) < it["duration"] - 0.1:
                out.append({"shot": s["id"], "text": f"{a['name']} is shorter than this shot, so its last frame will hold."})
    return out


def captions_files(tl: dict[str, Any], dest: Path) -> None:
    cues = []
    for it in tl["items"]:
        for cue in scenes.caption_cues(it["words"], 7, 38):
            cues.append((it["start"] + cue[0]["start"], it["start"] + cue[-1]["end"], " ".join(w["word"] for w in cue)))

    def stamp(s: float, sep: str) -> str:
        ms = round(s * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}{sep}{ms % 1000:03}"

    (dest / "captions.srt").write_text("\n".join(f"{i}\n{stamp(a, ',')} --> {stamp(b, ',')}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1)), encoding="utf-8")
    (dest / "captions.vtt").write_text("WEBVTT\n\n" + "\n".join(f"{stamp(a, '.')} --> {stamp(b, '.')}\n{t}\n" for a, b, t in cues), encoding="utf-8")


def rights_summary(store: Store, doc: dict[str, Any], tl: dict[str, Any]) -> dict[str, Any]:
    used = {a for it in tl["items"] for a in shot_assets(it["shot"])}
    items = [{"item": a["name"], "kind": "Footage", "rights": a["rights"], "note": a["rights_note"], "concept": bool(a["concept"]), "sha256": a["sha256"]}
             for a in (store.asset(x) for x in sorted(used))]
    if doc["voice"]["on"]:
        v = voice.resolve(doc["voice"]["id"])
        items.append({"item": v["label"], "kind": "Synthetic voice", "rights": v["rights"], "note": "No real person was cloned."})
    if doc["music"]["mood"]:
        items.append({"item": f"{doc['music']['mood'].title()} score", "kind": "Music", "rights": "Original, generated by Grounded Studio", "note": "No samples or third-party recordings."})
    items.append({"item": {"archivo": "Archivo", "atkinson": "Atkinson Hyperlegible Next"}[doc["brand"]["font"]], "kind": "Font", "rights": "SIL Open Font License 1.1", "note": ""})
    items.append({"item": "Character and motion graphics", "kind": "Animation", "rights": "Original, drawn by code in this project", "note": "Procedural animation, not generative video."})
    return {"items": items, "claims": [{"line": s["line"], "source": s["source"]} for s in doc["shots"] if s.get("source")]}


def render(store: Store, pid: str, revision: int, quality: str, aspect: str, report: Callable[[int, int, str], None],
           stop: threading.Event) -> str:
    doc = store.version(pid, revision)
    began = time.time()
    report(0, len(doc["shots"]), "Recording narration" if doc["voice"]["on"] else "Timing captions")
    tl = timeline(store, doc)
    jobs = [segment_job(store, doc, it, aspect, quality) for it in tl["items"]]
    todo = {j["key"]: j for j in jobs if not Path(j["out"]).is_file()}
    done = len(jobs) - sum(1 for j in jobs if j["key"] in todo)
    report(done, len(jobs), "Drawing shots")
    lock = threading.Lock()
    timings: dict[str, float] = {}

    alone = threading.Lock()

    def one(job: dict[str, Any]) -> None:
        try:
            draw(job)
        except EncoderLost:
            with alone:  # once more, without another retry beside it
                try:
                    draw(job)
                except EncoderLost:
                    raise RuntimeError("This computer ran out of memory while drawing a shot. Close other apps and try again. "
                                       "Finished shots are kept.") from None

    def draw(job: dict[str, Any]) -> None:
        nonlocal done
        if stop.is_set():
            raise Canceled()
        spec = store.root / "segments" / f"{job['key']}.{uuid.uuid4().hex[:6]}.json"
        spec.write_text(json.dumps(job), encoding="utf-8")
        t0 = time.time()
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])}
        log_path = spec.with_suffix(".log")
        try:
            # append mode: the renderer and its encoder share this file and must not write over each other
            with open(log_path, "a", encoding="utf-8") as log:
                proc = subprocess.Popen([sys.executable, "-X", "faulthandler", "-m", "grounded.production.segment", str(spec)], env=env, stderr=log, stdout=log)
                try:
                    while proc.poll() is None:
                        if stop.wait(0.05):
                            raise Canceled()
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            if proc.returncode:
                text = log_path.read_text(encoding="utf-8", errors="replace").strip()
                shutil.copyfile(log_path, store.root / "last-render-error.log")
                reason = next((x for x in reversed(text.splitlines()) if re.match(r"[\w.]+(Error|Missing|Exception)\b|Windows fatal|Fatal Python", x)), f"The renderer stopped with code {proc.returncode}.")
                if LOST_ENCODER.search(reason):
                    raise EncoderLost(reason)
                raise RuntimeError(f"A shot could not be drawn. {reason}")
        finally:
            for leftover in (log_path, spec, *Path(job["out"]).parent.glob(f"{job['key']}.*.part.mp4")):
                try:
                    leftover.unlink(missing_ok=True)
                except PermissionError:  # Windows can hold a killed encoder's file for a moment
                    pass
        with lock:
            timings[job["key"]] = round(time.time() - t0, 2)
            done += 1
            report(done, len(jobs), "Drawing shots")

    with ThreadPoolExecutor(workers()) as pool:
        futures = [pool.submit(one, j) for j in todo.values()]
        try:
            for fut in futures:
                fut.result()
        except BaseException:
            stop.set()
            raise
    if stop.is_set():
        raise Canceled()
    report(len(jobs), len(jobs), "Mixing and checking")
    eid = "exp_" + uuid.uuid4().hex[:12]
    dest = store.root / "exports" / eid
    work = store.root / "exports" / f".{eid}"
    work.mkdir(parents=True)
    try:
        voices = [(it["start"] + LEAD, voice.read_wav(Path(it["take"]["wav"]))) for it in tl["items"] if it["take"]]
        cues = []
        for it in tl["items"]:
            if it["shot"]["enter"] == "wipe":
                cues.append((max(0, it["start"] - 0.17), "sweep"))
            if it["shot"]["scene"]["type"] in {"reveal", "endcard"}:
                cues.append((it["start"] + 0.1, "land"))
            if it["shot"]["scene"]["type"] == "objects":
                cues += [(it["start"] + at, kind) for at, kind in props.sounds(it["shot"]["scene"], it["words"])]
        clips = [(it["start"], sound.clip(store.asset(sc["asset"])["file"], sc.get("trim_in", 0), sc.get("speed", 1), it["duration"]), sc["volume"])
                 for it in tl["items"] for sc in [it["shot"]["scene"]] if sc.get("volume") and store.asset(sc["asset"])["probe"]["audio"]]
        has_audio = bool(voices or clips or doc["music"]["mood"])
        mixinfo = sound.mix(tl["duration"], voices, cues, doc["music"]["mood"], float(doc["music"]["db"]), int(doc["music"]["seed"]), work / "mix.wav", clips) if has_audio else {}
        (work / "list.txt").write_text("".join(f"file '{Path(j['out']).as_posix()}'\n" for j in jobs), encoding="utf-8")
        cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt")]
        if has_audio:
            cmd += ["-i", str(work / "mix.wav"), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
        cmd += ["-c:v", "copy", "-t", f"{tl['duration']:.4f}", "-movflags", "+faststart", "-map_metadata", "-1", "-map_chapters", "-1", "-metadata", f"title={doc['name']}", str(work / "video.mp4")]
        subprocess.run(cmd, check=True, timeout=180)
        (work / "list.txt").unlink()
        (work / "mix.wav").unlink(missing_ok=True)
        vw, vh = SIZES[aspect]
        k = 1 if quality == "final" else 0.5
        qa = verify.inspect(work / "video.mp4", width=int(vw * k) // 2 * 2, height=int(vh * k) // 2 * 2, duration=tl["duration"], audio=has_audio)
        if not qa["ok"]:
            bad = "; ".join(f"{c['name']}: {c['detail']}" for c in qa["checks"] if c["blocking"] and not c["ok"])
            raise RuntimeError(f"The finished file failed its checks. {bad}")
        captions_files(tl, work)
        late = [it["shot"]["purpose"] for it in tl["items"] if it["words"] and it["words"][-1]["end"] > it["duration"] + 0.02]
        qa["checks"].append({"name": "Captions match the narration", "ok": not late, "blocking": True,
                             "detail": "every word falls inside its shot" if not late else "times run past: " + ", ".join(late)})
        if late:
            raise RuntimeError("Caption times run past the narration in: " + ", ".join(late))
        thumb = min(tl["items"][0]["duration"] - 0.25, (tl["items"][0]["words"][-1]["start"] + 0.35) if tl["items"][0]["words"] else 1)
        subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{thumb:.2f}", "-i", str(work / "video.mp4"), "-frames:v", "1", "-q:v", "2",
                        str(work / "thumbnail.jpg")], check=True, timeout=30)
        copy = planner.copy_pack(doc)
        (work / "copy.txt").write_text(f"{copy['headline']}\n\n{copy['caption']}\n\n{' '.join(copy['hashtags'])}\n\nAlt text: {copy['alt_text']}\n", encoding="utf-8")
        rights = rights_summary(store, doc, tl)
        (work / "rights.json").write_text(json.dumps(rights, indent=2), encoding="utf-8")
        evidence = {
            "project": pid, "revision": revision, "quality": quality, "aspect": aspect, "duration": tl["duration"],
            "renderer": scenes.RENDERER_VERSION, "seconds": round(time.time() - began, 1), "cost_usd": 0.0, "provider": "This computer", "motion": doc["motion_kind"],
            "segments": [{"shot": it["shot"]["id"], "purpose": it["shot"]["purpose"], "start": round(it["start"], 3), "duration": round(it["duration"], 3),
                          "key": j["key"], "reused": j["key"] not in todo, "render_seconds": timings.get(j["key"]), "voice_reused": it["take"]["reused"] if it["take"] else None}
                         for it, j in zip(tl["items"], jobs)],
            "audio": mixinfo, "mix": mix_key(doc, tl), "qa": qa, "copy": copy,
        }
        manifest = {"schema": 1, "document": doc, "evidence": evidence, "rights": rights,
                    "assets": {x["id"]: {"name": x["name"], "sha256": x["sha256"], "rights": x["rights"]} for x in
                               (store.asset(a) for a in {a for s in doc["shots"] for a in shot_assets(s)})}}
        (work / "project.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        work.replace(dest)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    with store.tx() as db:
        db.execute("INSERT INTO exports VALUES(?,?,?,?,?,?,?,?)", (eid, pid, revision, quality, aspect, eid, json.dumps(evidence), time.time()))
    return eid


class Runner:
    """One durable queue. Jobs left running by a crash go back in line; finished shots are not drawn again."""

    MAX_ATTEMPTS = 2

    def __init__(self, store: Store):
        self.store = store
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.current: tuple[str, threading.Event] | None = None
        with store.tx() as db:
            db.execute("UPDATE jobs SET state='failed', error='Stopped twice while rendering. Try again.' WHERE state='running' AND attempts>=?", (self.MAX_ATTEMPTS,))
            db.execute("UPDATE jobs SET state='queued', detail='Resuming after a restart' WHERE state='running'")
        self.thread = threading.Thread(target=self._loop, name="studio-render", daemon=True)
        self.thread.start()

    def submit(self, pid: str, revision: int, quality: str, aspect: str) -> dict[str, Any]:
        now = time.time()
        with self.store.tx() as db:
            same = db.execute("SELECT id FROM jobs WHERE project_id=? AND revision=? AND quality=? AND aspect=? AND state IN('queued','running')",
                              (pid, revision, quality, aspect)).fetchone()
            jid = same["id"] if same else "job_" + uuid.uuid4().hex[:12]
            if not same:
                db.execute("INSERT INTO jobs(id,project_id,revision,quality,aspect,state,detail,created,updated) VALUES(?,?,?,?,?,'queued','Waiting',?,?)",
                           (jid, pid, revision, quality, aspect, now, now))
        self.wake.set()
        return self.job(jid)

    def job(self, jid: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM jobs WHERE id=?", jid)
        if not row:
            raise KeyError("job not found")
        return row

    def cancel(self, jid: str) -> dict[str, Any]:
        with self.store.tx() as db:
            db.execute("UPDATE jobs SET state='canceled', detail='Canceled', updated=? WHERE id=? AND state='queued'", (time.time(), jid))
        cur = self.current
        if cur and cur[0] == jid:
            cur[1].set()
        return self.job(jid)

    def close(self) -> None:
        self.stopping.set()
        if self.current:
            self.current[1].set()
        self.wake.set()
        self.thread.join(20)

    def _set(self, jid: str, **kw: Any) -> None:
        cols = ",".join(f"{k}=?" for k in kw)
        with self.store.tx() as db:
            db.execute(f"UPDATE jobs SET {cols}, updated=? WHERE id=?", (*kw.values(), time.time(), jid))

    def _loop(self) -> None:
        while not self.stopping.is_set():
            row = self.store.one("SELECT * FROM jobs WHERE state='queued' ORDER BY created LIMIT 1")
            if not row:
                self.wake.wait(2)
                self.wake.clear()
                continue
            stop = threading.Event()
            self.current = (row["id"], stop)
            self._set(row["id"], state="running", attempts=row["attempts"] + 1, error="")
            try:
                eid = render(self.store, row["project_id"], row["revision"], row["quality"], row["aspect"],
                             lambda d, t, s: self._set(row["id"], done=d, total=t, detail=s), stop)
                self._set(row["id"], state="completed", detail="Finished", export_id=eid)
            except Canceled:
                if self.stopping.is_set():
                    self._set(row["id"], state="queued", detail="Paused by shutdown", attempts=row["attempts"])
                else:
                    self._set(row["id"], state="canceled", detail="Canceled")
            except Exception as exc:  # noqa: BLE001 - reported to the person, never swallowed
                self._set(row["id"], state="failed", detail="Failed", error=str(exc)[:400] or type(exc).__name__)
            finally:
                self.current = None
