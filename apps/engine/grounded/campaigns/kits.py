"""Upload kits: everything a person needs to post by hand. No account or connection is required."""
from __future__ import annotations

import csv
import io
import json
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any

from . import builder, links, media, presets
from .service import Campaigns


def _steps(post: dict[str, Any], preset: dict[str, Any], approved: bool) -> str:
    doc = post["doc"]
    what = {"video": "Upload video.mp4.", "image": "Upload image.jpg.", "carousel": "Upload the slides in number order."}[preset["kind"]]
    lines = [f"{preset['label']} upload kit", "", "APPROVED" if approved else "DRAFT. NOT APPROVED. Do not post this yet.", "",
             f"Account: {doc['account']['handle'] or 'not chosen'}", f"Time: {post['shown_time'] or 'not chosen'}", f"Audience: {doc['audience']}",
             f"Link: {doc['link'] or 'none'}", "", "Steps", f"1. Sign in to the account above. {what}"]
    n = 2
    if preset["kind"] == "video":
        lines += [f"{n}. Set the cover from cover.jpg.", f"{n + 1}. If the platform accepts a caption file, add captions.srt."]
        n += 2
    lines.append(f"{n}. Copy the words from caption.txt" + (" and the title from title.txt." if preset.get("title") else "."))
    lines.append(f"{n + 1}. Add the alt text from alt-text.txt where the platform offers it.")
    lines.append(f"{n + 2}. Add the link where this placement allows one. Check the preview, then post.")
    lines.append(f"{n + 3}. Come back to the studio and mark the post as posted.")
    lines += ["", "Platform limits used", f"Last checked: {preset['checked']}"]
    lines += [f"- {k}: {json.dumps(v['value'])} ({v['source']}, checked {v['checked']})" for k, v in preset["limits"].items()]
    lines += [f"- {k}: not known. {t}" for k, t in preset["unknown"].items()] + [f"- {t}" for t in preset["notes"]]
    return "\n".join(lines) + "\n"


def _fill(svc: Campaigns, pid: str, folder: Path) -> dict[str, Any]:
    post = svc.post(pid)
    doc, preset = post["doc"], svc.preset(post["doc"]["preset"])
    if not doc["export_id"]:
        raise ValueError("Choose a finished export before making an upload kit.")
    ex = media.export(svc.store, doc["export_id"])
    cover = media.cover(ex, doc["cover_at"])
    report = svc.check(pid)
    wrong = next((f for f in report["findings"] if f["level"] == "block" and f["field"] == "asset"), None)
    if wrong:
        raise ValueError(wrong["text"])
    folder.mkdir(parents=True)
    if preset["kind"] == "video":
        shutil.copyfile(ex["video"], folder / "video.mp4")
        media.still(ex["video"], cover, folder / "cover.jpg")
        if doc["preset"] == "instagram_reels":
            media.still(ex["video"], cover, folder / "cover-square-crop.jpg", 1.0)
        for name in ("captions.srt", "captions.vtt"):
            if (ex["folder"] / name).is_file():
                shutil.copyfile(ex["folder"] / name, folder / name)
    elif preset["kind"] == "image":
        media.still(ex["video"], cover, folder / "image.jpg")
    else:
        for i, at in enumerate(media.slides(ex), 1):
            media.still(ex["video"], at, folder / f"slide-{i:02d}.jpg")
    cap = presets.limit(preset, "bytes_max")
    if preset["kind"] != "video" and cap:
        for f in folder.glob("*.jpg"):
            if f.stat().st_size > cap:
                raise ValueError(f"{f.name} is larger than {preset['label']} allows.")
    approved = bool(post["approval"])
    text = {"caption.txt": builder.compose(doc["caption"], doc["hashtags"]), "alt-text.txt": doc["alt_text"], "link.txt": doc["link"],
            "START-HERE.txt": _steps(post, preset, approved)}
    if preset.get("title"):
        text["title.txt"] = doc["title"]
    for name, body in text.items():
        (folder / name).write_text(body, encoding="utf-8")
    manifest = {"post": pid, "campaign": post["campaign_id"], "preset": doc["preset"], "variant": doc["variant_id"], "approved": approved,
                "approval": post["approval"], "snapshot": svc.snapshot(pid), "findings": report["findings"], "rights": ex["manifest"]["rights"]}
    (folder / "details.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return post


def _name(svc: Campaigns, post: dict[str, Any]) -> str:
    day = post["doc"]["when"]["local"][:10] if post["doc"]["when"] else "no-date"  # the date the poster sees, not the UTC one
    return f"{'' if post['approval'] else 'DRAFT-'}{day}-{links.slug(post['doc']['preset'])}-{links.slug(post['doc']['variant_id'] or 'post')}-{post['id'][4:10]}"


def build(svc: Campaigns, post_ids: list[str]) -> Path:
    """One zip with a folder per post and a calendar. Nothing is written if any post cannot be packed."""
    if not post_ids:
        raise ValueError("Choose at least one post.")
    root = svc.store.root / "kits"
    root.mkdir(exist_ok=True)
    work = root / f".{uuid.uuid4().hex}"
    try:
        work.mkdir()
        posts = []
        for pid in dict.fromkeys(post_ids):
            name = _name(svc, svc.post(pid))
            posts.append({**_fill(svc, pid, work / name), "kit": name})
        (work / "calendar.csv").write_text(calendar_csv(svc, posts), encoding="utf-8-sig", newline="")
        dest = root / f"{posts[0]['kit'] if len(posts) == 1 else f'upload-kits-{len(posts)}'}-{uuid.uuid4().hex[:6]}.zip"
        part = work.with_suffix(".zip")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:
            for f in sorted(work.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(work).as_posix())
        part.replace(dest)
        return dest
    finally:
        shutil.rmtree(work, ignore_errors=True)
        work.with_suffix(".zip").unlink(missing_ok=True)


def cell(value: Any) -> str:
    """Stop a spreadsheet from running text as a formula."""
    s = str(value or "")
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def calendar_csv(svc: Campaigns, posts: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Campaign", "Platform", "Variant", "Account", "Local time", "Time zone", "UTC", "State", "Caption", "Link", "Kit folder", "Post ID"])
    for p in posts:
        d, at = p["doc"], p["doc"]["when"] or {}
        w.writerow([cell(x) for x in (svc.campaign(p["campaign_id"])["code"], svc.preset(d["preset"])["label"], d["variant_id"], d["account"]["handle"], at.get("local"),
                                      at.get("timezone"), p["utc"], p["state"], builder.compose(d["caption"], d["hashtags"]), d["link"], p.get("kit"), p["id"])])
    return buf.getvalue()
