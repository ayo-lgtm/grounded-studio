"""Campaigns, posts, calendar and approvals, kept in the studio's own database on this computer."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from grounded.production import document
from grounded.production.store import Conflict, Store

from . import builder, claims, links, media, model, presets, when
from .presets import finding

SCHEMA = """
CREATE TABLE IF NOT EXISTS cmp_campaigns(id TEXT PRIMARY KEY, name TEXT NOT NULL, doc TEXT NOT NULL, revision INTEGER NOT NULL,
  created TEXT NOT NULL, updated TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS cmp_projects(project_id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL, variant_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cmp_posts(id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL, doc TEXT NOT NULL, revision INTEGER NOT NULL,
  state TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cmp_approvals(id TEXT PRIMARY KEY, post_id TEXT NOT NULL, fingerprint TEXT NOT NULL, snapshot TEXT NOT NULL,
  approver TEXT NOT NULL, at TEXT NOT NULL, void_at TEXT, void_reason TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS cmp_presets(preset TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL, source TEXT NOT NULL, checked TEXT NOT NULL,
  PRIMARY KEY(preset, field));
CREATE TABLE IF NOT EXISTS cmp_accounts(id TEXT PRIMARY KEY, page_id TEXT NOT NULL, page_name TEXT NOT NULL, instagram_id TEXT NOT NULL, user_id TEXT NOT NULL,
  scopes TEXT NOT NULL, user_token TEXT NOT NULL, page_token TEXT NOT NULL, expires TEXT, state TEXT NOT NULL, simulated INTEGER NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cmp_publish(post_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, duplicate_key TEXT NOT NULL, stage TEXT NOT NULL, container TEXT NOT NULL DEFAULT '',
  upload_url TEXT NOT NULL DEFAULT '', remote TEXT NOT NULL DEFAULT '', tries INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', busy_until TEXT NOT NULL DEFAULT '', sent_at TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cmp_log(at TEXT NOT NULL, post_id TEXT NOT NULL, what TEXT NOT NULL, detail TEXT NOT NULL);
"""
ORGANIC = ("account", "asset", "copy", "destination", "schedule", "audience")
PAID = ORGANIC + ("currency", "caps", "dates", "total_exposure")
DONE = {"posted_by_hand", "simulated"}
NAMES = {"account": "the account", "asset": "the video or cover", "copy": "the words", "destination": "where it goes", "schedule": "the time",
         "audience": "the audience", "terms": "the campaign's offer, proof, landing page or sign-off", "currency": "the currency", "caps": "the spending cap",
         "dates": "the paid dates", "total_exposure": "the total cost"}


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Campaigns:
    def __init__(self, store: Store, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.store, self.now = store, now
        with store.lock:
            store.db.executescript(SCHEMA)
            store.db.commit()

    def stamp(self) -> str:
        return self.now().astimezone(timezone.utc).isoformat(timespec="seconds")

    def today(self) -> date:
        return self.now().date()

    def log(self, db: Any, post_id: str, what: str, detail: str = "") -> None:
        db.execute("INSERT INTO cmp_log VALUES(?,?,?,?)", (self.stamp(), post_id, what, detail[:500]))

    # presets
    def preset(self, preset_id: str) -> dict[str, Any]:
        rows = self.store.all("SELECT * FROM cmp_presets WHERE preset=?", preset_id)
        return presets.resolve(preset_id, self.today(), {r["field"]: {**r, "value": json.loads(r["value"])} for r in rows})

    def presets(self) -> list[dict[str, Any]]:
        return [self.preset(p) for p in presets.DATA["presets"]]

    def recheck(self, preset_id: str, field: str, value: Any, source: str, checked: str) -> dict[str, Any]:
        """Record a limit someone read on the platform's own site, without a code change."""
        now = self.preset(preset_id)
        known = {"duration_min", "duration_max", "bytes_min", "bytes_max", "fps_min", "fps_max", "width_min", "width_max", "caption_max", "title_max",
                 "alt_max", "hashtags_max", "mentions_max", "slides_min", "slides_max"}
        if field not in known:
            raise ValueError("That limit cannot be changed here.")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1e12:
            raise ValueError("The limit must be a positive number.")
        if not presets.official(source):
            raise ValueError("Use the platform's own page as the source.")
        if date.fromisoformat(checked) > self.today():
            raise ValueError("The check date is in the future.")
        with self.store.tx() as db:
            db.execute("INSERT OR REPLACE INTO cmp_presets VALUES(?,?,?,?,?)", (now["id"], field, json.dumps(value), source, checked))
        return self.preset(preset_id)

    # campaigns
    def _campaign_doc(self, raw: dict[str, Any]) -> dict[str, Any]:
        raw = dict(raw)
        if not raw.get("proof") and isinstance(raw.get("brand"), dict):
            raw["proof"] = [{k: f[k] for k in ("say", "label", "source", "show") if f.get(k)} for f in raw["brand"].get("facts", []) if f.get("source")]
        doc = model.clean(model.Campaign, raw)
        when.zone(doc["timezone"])
        if doc["landing_page"] and (bad := links.check_url(doc["landing_page"])):
            raise ValueError(bad[0]["text"])
        if not (doc["proof"] or doc["promise"].strip()):
            raise ValueError(f"Say what {doc['brand']['name']} does, or add proof with a source. The studio will not invent it.")
        for a in (doc["asset_id"], doc["clip_id"]):
            if a:
                self.store.asset(a)
        self.store.check_boundary(doc)
        return doc

    def create(self, raw: dict[str, Any]) -> dict[str, Any]:
        doc, cid, at = self._campaign_doc(raw), "cmp_" + uuid.uuid4().hex[:12], self.stamp()
        with self.store.tx() as db:
            db.execute("INSERT INTO cmp_campaigns VALUES(?,?,?,?,?,?,0)", (cid, doc["name"], json.dumps(doc), 1, at, at))
        return self.campaign(cid)

    def campaign(self, cid: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM cmp_campaigns WHERE id=?", cid)
        if not row:
            raise KeyError("campaign not found")
        doc = json.loads(row["doc"])
        code = links.campaign_name(doc["brand"]["name"], doc["goal"], doc["name"], date.fromisoformat(doc["starts"]))
        return {**row, "doc": doc, "code": code, "landing": links.landing_report(doc),
                "projects": self.store.all("SELECT project_id,variant_id FROM cmp_projects WHERE campaign_id=?", cid)}

    def campaigns(self) -> list[dict[str, Any]]:
        return self.store.all("SELECT c.id,c.name,c.revision,c.updated,(SELECT COUNT(*) FROM cmp_posts p WHERE p.campaign_id=c.id) AS posts "
                              "FROM cmp_campaigns c WHERE c.archived=0 ORDER BY c.updated DESC")

    def update(self, cid: str, raw: dict[str, Any], base: int) -> dict[str, Any]:
        doc = self._campaign_doc(raw)
        with self.store.tx() as db:
            cur = db.execute("UPDATE cmp_campaigns SET doc=?,name=?,revision=revision+1,updated=? WHERE id=? AND revision=?",
                             (json.dumps(doc), doc["name"], self.stamp(), cid, base))
            if cur.rowcount != 1:
                raise Conflict("This campaign changed in another window. Reload to see the latest version.")
        for p in self.store.all("SELECT id FROM cmp_posts WHERE campaign_id=?", cid):
            self.approval(p["id"])  # withdraws approvals that the change affects
        return self.campaign(cid)

    def archive(self, cid: str, on: bool = True) -> None:
        self.campaign(cid)
        with self.store.tx() as db:
            db.execute("UPDATE cmp_campaigns SET archived=? WHERE id=?", (int(on), cid))

    def plan(self, cid: str) -> dict[str, Any]:
        return builder.plan(self.campaign(cid)["doc"])

    def make_project(self, cid: str, variant_id: str, preset_id: str) -> dict[str, Any]:
        """Create an ordinary studio project for one variant, so the existing editor and renderer do the rest."""
        c, p = self.campaign(cid)["doc"], self.preset(preset_id)
        v = next((x for x in builder.variants(c) if x["id"] == variant_id), None)
        if v is None:
            raise KeyError("variant not found")
        doc = builder.project(c, v, p["channel"], p["aspects"][0])
        doc["captions"]["on"] = p["kind"] == "video"  # a still would freeze the captions halfway through a sentence
        made = self.store.create(document.clean(doc), f"Made from campaign {c['name']}"[:120])
        with self.store.tx() as db:
            db.execute("INSERT INTO cmp_projects VALUES(?,?,?)", (made["id"], cid, variant_id))
        return made

    # posts
    def draft(self, cid: str, preset_id: str, variant_id: str = "a-control", **more: Any) -> dict[str, Any]:
        """A scheduling draft with copy and a tracked link already filled in."""
        camp = self.campaign(cid)
        c = camp["doc"]
        v = next((x for x in builder.variants(c) if x["id"] == variant_id), None)
        if v is None:
            raise KeyError("variant not found")
        p = self.preset(preset_id)
        line = next(h["line"] for h in builder.openings(c) if h["id"] == v["opening"])
        pid = "pst_" + uuid.uuid4().hex[:12]
        link = ""
        if c["landing_page"]:
            link = links.tracked(c["landing_page"], source=p["platform"], campaign=camp["code"], content=f"{variant_id}-{preset_id}-{pid[4:10]}", paid=bool(more.get("paid")))
        doc = model.clean(model.Post, {"preset": preset_id, "variant_id": variant_id, "link": link, **builder.copy_for(preset_id, c, line), **more})
        self._when(doc)
        at = self.stamp()
        with self.store.tx() as db:
            db.execute("INSERT INTO cmp_posts VALUES(?,?,?,?,?,?,?)", (pid, cid, json.dumps(doc), 1, "draft", at, at))
            self.log(db, pid, "Drafted")
        return self.post(pid)

    def remove(self, pid: str) -> None:
        """Delete a draft. Anything ever approved, sent or given results stays as a record."""
        row = self._row(pid)
        used = self.store.one("SELECT 1 FROM cmp_approvals WHERE post_id=? UNION SELECT 1 FROM cmp_publish WHERE post_id=?", pid, pid)
        if row["state"] in DONE or used:
            raise Conflict("This post was approved or sent before, so it is kept as a record.")
        with self.store.tx() as db:
            db.execute("DELETE FROM cmp_posts WHERE id=?", (pid,))
            db.execute("DELETE FROM cmp_log WHERE post_id=?", (pid,))

    def _row(self, pid: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM cmp_posts WHERE id=?", pid)
        if not row:
            raise KeyError("post not found")
        row["doc"] = json.loads(row["doc"])
        return row

    def _when(self, doc: dict[str, Any]) -> datetime | None:
        w = doc["when"]
        return when.to_utc(w["local"], w["timezone"], w["which"]) if w else None

    def post(self, pid: str) -> dict[str, Any]:
        row = self._row(pid)
        ok = self.approval(pid)
        at = self._when(row["doc"])
        state = row["state"]
        if state not in DONE:
            state = "approved" if ok else "waiting" if state == "waiting" else "draft"
        return {**row, "state": state, "approval": ok, "utc": at.isoformat() if at else None,
                "shown_time": when.show(at, row["doc"]["when"]["timezone"]) if at else "", "missed": bool(at and at < self.now() and state not in DONE),
                "history": self.store.all("SELECT at,what,detail FROM cmp_log WHERE post_id=? ORDER BY rowid DESC LIMIT 50", pid)}

    def edit(self, pid: str, raw: dict[str, Any], base: int) -> dict[str, Any]:
        """Save a post. Any change to what was approved withdraws the approval for good."""
        if self._row(pid)["state"] in DONE:
            raise Conflict("This post has already gone out. Duplicate it to make a new one.")
        doc = model.clean(model.Post, raw)
        if doc["link"] and (bad := links.check_url(doc["link"])):
            raise ValueError(bad[0]["text"])
        self._when(doc)
        with self.store.tx() as db:
            if db.execute("SELECT 1 FROM cmp_publish WHERE post_id=? AND (stage IN('publishing','unknown') OR busy_until>?)", (pid, self.now().isoformat())).fetchone():
                raise Conflict("This post is being sent. Wait until that finishes or is reconciled.")
            cur = db.execute("UPDATE cmp_posts SET doc=?,revision=revision+1,updated=?,state='draft' WHERE id=? AND revision=?", (json.dumps(doc), self.stamp(), pid, base))
            if cur.rowcount != 1:
                raise Conflict("This post changed in another window. Reload to see the latest version.")
            self.log(db, pid, "Edited")
        return self.post(pid)

    # checks
    def check(self, pid: str) -> dict[str, Any]:
        """Everything that stops this post, and everything a person should look at."""
        row = self._row(pid)
        doc, camp = row["doc"], self.campaign(row["campaign_id"])
        c, preset = camp["doc"], self.preset(doc["preset"])
        text = builder.compose(doc["caption"], doc["hashtags"])
        out = presets.check_copy(preset, text=text, title=doc["title"], hashtags=doc["hashtags"], alt=doc["alt_text"])
        if preset["stale"]:
            out.append(finding("warn", "destination", f"{preset['label']}'s limits were last checked on {preset['checked']}. Check them again on the official page."))
        spoken, zone = "", None
        if not doc["export_id"]:
            out.append(finding("block", "asset", "Choose a finished export."))
        else:
            try:
                ex = media.export(self.store, doc["export_id"])
            except (KeyError, PermissionError) as exc:
                out.append(finding("block", "asset", str(exc.args[0])))
            else:
                found, spoken = self._check_export(ex, preset, doc)
                out += found
                zone = presets.safe_zone(preset, ex["aspect"])
        out += claims.review("\n".join((doc["title"], text, doc["alt_text"], spoken)), c["brand"], c, doc["reviews"])
        if not doc["account"]["handle"]:
            out.append(finding("block", "account", "Say exactly which account this goes to."))
        at = self._when(doc)
        if at is None:
            out.append(finding("block", "schedule", "Choose a date and time."))
        elif at <= self.now():
            out.append(finding("block", "schedule", "That time has passed. Choose a new one."))
        elif not c["starts"] <= doc["when"]["local"][:10] <= c["ends"]:
            out.append(finding("warn", "schedule", "This is outside the campaign's dates."))
        out += links.landing_report(c) if doc["link"] else []
        out += self._clashes(pid, doc, at) + self._check_paid(row, c)
        return {"ready": not any(f["level"] == "block" for f in out), "findings": out, "safe_zone": zone, "needs_review": sorted(claims.topics("\n".join((text, spoken)), c["brand"]))}

    def _check_export(self, ex: dict[str, Any], preset: dict[str, Any], doc: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
        out, film = [], ex["manifest"]["document"]
        if ex["quality"] != "final":
            out.append(finding("block", "asset", "This is a draft-quality export. Export it in full quality first."))
        info = media.probe(ex["video"])
        out += presets.check_media(preset, info, ex["aspect"])
        if media.cover(ex, doc["cover_at"]) >= info["duration"]:
            out.append(finding("block", "asset", "The cover time is after the end of the video."))
        for item in ex["manifest"]["rights"]["items"]:
            if not item.get("rights"):
                out.append(finding("block", "asset", f"No rights are recorded for {item['item']}."))
            if item.get("concept"):
                out.append(finding("warn", "asset", f"{item['item']} is concept footage. Do not present it as the real product."))
        for s in film["shots"]:
            if s["purpose"] == "Show" and not s.get("source"):
                out.append(finding("warn", "claims", f"No source is recorded for “{s['line']}”."))
        if preset["kind"] == "video":
            if media.first_frame_spread(ex["video"]) < 4:
                out.append(finding("warn", "asset", "The first frame looks blank. Viewers see it before the video plays."))
            if len(film["shots"][0]["line"].split()) > 14:
                out.append(finding("warn", "asset", "The opening line is long. Most viewers will not finish reading it."))
            zone = presets.safe_zone(preset, ex["aspect"])
            y = film["captions"].get("y") or media.CAPTION_Y
            if zone and film["captions"]["on"] and y + media.CAPTION_HALF > zone["y"] + zone["h"] + 0.001:
                out.append(finding("warn", "asset", f"Burned-in captions sit where {preset['label']} may place its own buttons and text. Move them up in the editor.", zone["source"]))
        elif film["captions"]["on"]:
            out.append(finding("warn", "asset", "Burned-in captions will be frozen mid-sentence on these pictures. Turn captions off and export again."))
        n = len(media.slides(ex))
        if preset["kind"] == "carousel" and not presets.limit(preset, "slides_min") <= n <= presets.limit(preset, "slides_max"):
            out.append(finding("block", "asset", f"This video has {n} shots, which does not fit a carousel."))
        return out, "\n".join(" ".join((s["line"], s["scene"].get("label", ""), s["scene"].get("headline", ""), s["scene"].get("cta", ""))) for s in film["shots"])

    def _clashes(self, pid: str, doc: dict[str, Any], at: datetime | None) -> list[dict[str, str]]:
        out, me = [], (presets.DATA["presets"][doc["preset"]]["platform"], doc["account"]["handle"].lower())
        for r in self.store.all("SELECT id,doc FROM cmp_posts WHERE id<>?", pid):
            other = json.loads(r["doc"])
            if (presets.DATA["presets"][other["preset"]]["platform"], other["account"]["handle"].lower()) != me or not me[1]:
                continue
            if doc["export_id"] and other["export_id"] == doc["export_id"] and other["preset"] == doc["preset"]:
                out.append(finding("warn", "asset", "Another post already uses this video on this account."))
            there = self._when(other)
            if at and there and abs(at - there) < timedelta(minutes=30):
                out.append(finding("warn", "schedule", "Another post goes to this account within 30 minutes of this one."))
        return out

    def _check_paid(self, row: dict[str, Any], c: dict[str, Any]) -> list[dict[str, str]]:
        raw = row["doc"]["paid"]
        if not raw:
            return []
        paid = model.Paid.model_validate(raw)
        if paid.currency != c["budget"]["currency"]:
            return [finding("block", "currency", f"The campaign budget is in {c['budget']['currency']}, and this plan is in {paid.currency}.")]
        out, used = [], paid.exposure()
        if paid.starts < self.today():
            out.append(finding("block", "dates", "The paid dates have already started."))
        for r in self.store.all("SELECT doc FROM cmp_posts WHERE campaign_id=? AND id<>?", row["campaign_id"], row["id"]):
            if other := json.loads(r["doc"])["paid"]:
                used += model.Paid.model_validate(other).exposure()
        if used > Decimal(c["budget"]["total"]):
            out.append(finding("block", "total_exposure", f"All paid plans together come to {used} {paid.currency}. The campaign budget is {c['budget']['total']}."))
        return out

    # approval
    def snapshot(self, pid: str) -> dict[str, Any]:
        """The exact things an approval covers, read from the files and records as they are now."""
        row = self._row(pid)
        doc, c = row["doc"], self.campaign(row["campaign_id"])["doc"]
        try:
            video = media.export(self.store, doc["export_id"])["sha256"] if doc["export_id"] else None
        except (KeyError, PermissionError):
            video = None
        at = self._when(doc)
        linked = self.store.one("SELECT page_id,page_name,instagram_id FROM cmp_accounts WHERE id=?", doc["account"]["connected_id"] or "") or {}
        snap = {
            "account": {"platform": presets.DATA["presets"][doc["preset"]]["platform"], **doc["account"], **linked},
            "asset": {"export": doc["export_id"], "sha256": video, "cover_at": doc["cover_at"]},
            "copy": {k: doc[k] for k in ("title", "caption", "hashtags", "alt_text")},
            "destination": {"preset": doc["preset"], "link": doc["link"], "share_to_feed": doc["share_to_feed"]},
            "schedule": {**doc["when"], "utc": at.isoformat()} if at else None,
            "audience": doc["audience"],
            "terms": {k: c[k] for k in ("offer", "offer_ends", "landing_page", "geography", "proof", "testimonials")} | {"reviews": doc["reviews"]},
        }
        if doc["paid"]:
            p = doc["paid"]
            snap.update(audience={"organic": doc["audience"], "paid": p["audience"], "special_categories": p["special_categories"]}, currency=p["currency"],
                        caps={"daily": p["daily_cap"], "lifetime": p["lifetime_cap"]}, dates={"starts": p["starts"], "ends": p["ends"]},
                        total_exposure=str(model.Paid.model_validate(p).exposure()))
        return snap

    def ask(self, pid: str) -> dict[str, Any]:
        """Put a post in the approval queue and return exactly what the approver must see."""
        if self._row(pid)["state"] in DONE:
            raise Conflict("This post has already gone out.")
        report = self.check(pid)
        if not report["ready"]:
            raise ValueError(next(f["text"] for f in report["findings"] if f["level"] == "block"))
        with self.store.tx() as db:
            db.execute("UPDATE cmp_posts SET state='waiting',updated=? WHERE id=?", (self.stamp(), pid))
            self.log(db, pid, "Sent for approval")
        return self.review_sheet(pid)

    def review_sheet(self, pid: str) -> dict[str, Any]:
        snap = self.snapshot(pid)
        return {"post": self.post(pid), "snapshot": snap, "fingerprint": digest(snap), "confirm": list(PAID if "currency" in snap else ORGANIC), "check": self.check(pid)}

    def approve(self, pid: str, *, fingerprint: str, approver: str, confirmed: list[str]) -> dict[str, Any]:
        """Approve exactly what was on screen. A stale screen, a skipped item or a failed check is refused."""
        row = self._row(pid)
        if row["state"] != "waiting":
            raise Conflict("Send this post for approval first.")
        if not approver.strip():
            raise ValueError("Say who is approving.")
        report, snap = self.check(pid), self.snapshot(pid)
        if digest(snap) != fingerprint:
            raise Conflict("This post changed after you opened it. Look at it again before approving.")
        if missing := [NAMES[k] for k in (PAID if "currency" in snap else ORGANIC) if k not in confirmed]:
            raise ValueError("Confirm " + ", ".join(missing) + " before approving.")
        if not report["ready"]:
            raise ValueError(next(f["text"] for f in report["findings"] if f["level"] == "block"))
        with self.store.tx() as db:
            if db.execute("SELECT revision FROM cmp_posts WHERE id=?", (pid,)).fetchone()[0] != row["revision"]:
                raise Conflict("This post changed after you opened it. Look at it again before approving.")
            db.execute("UPDATE cmp_approvals SET void_at=?,void_reason='Approved again' WHERE post_id=? AND void_at IS NULL", (self.stamp(), pid))
            db.execute("INSERT INTO cmp_approvals(id,post_id,fingerprint,snapshot,approver,at) VALUES(?,?,?,?,?,?)",
                       ("apr_" + uuid.uuid4().hex[:12], pid, fingerprint, json.dumps(snap), approver.strip()[:120], self.stamp()))
            self.log(db, pid, "Approved", approver.strip())
        return self.post(pid)

    def withdraw(self, pid: str, reason: str = "Withdrawn") -> dict[str, Any]:
        self._row(pid)
        with self.store.tx() as db:
            db.execute("UPDATE cmp_approvals SET void_at=?,void_reason=? WHERE post_id=? AND void_at IS NULL", (self.stamp(), reason[:300], pid))
            db.execute("UPDATE cmp_posts SET state='draft' WHERE id=? AND state='waiting'", (pid,))
            self.log(db, pid, "Approval withdrawn", reason)
        return self.post(pid)

    def approval(self, pid: str) -> dict[str, Any] | None:
        """The live approval, or None. Compares it with the post and files as they are now, and voids it on any difference."""
        row = self.store.one("SELECT * FROM cmp_approvals WHERE post_id=? AND void_at IS NULL", pid)
        if not row:
            return None
        if self._row(pid)["state"] not in DONE:
            snap, was = self.snapshot(pid), json.loads(row["snapshot"])
            if digest(snap) != row["fingerprint"]:
                changed = [NAMES[k] for k in NAMES if snap.get(k) != was.get(k)]
                reason = "Changed after approval: " + (", ".join(changed) or "the post")
                with self.store.tx() as db:
                    db.execute("UPDATE cmp_approvals SET void_at=?,void_reason=? WHERE id=?", (self.stamp(), reason, row["id"]))
                    db.execute("UPDATE cmp_posts SET state='draft' WHERE id=?", (pid,))
                    self.log(db, pid, "Approval withdrawn", reason)
                return None
        return {"id": row["id"], "approver": row["approver"], "at": row["at"], "fingerprint": row["fingerprint"]}

    def mark_posted(self, pid: str, url: str, by: str) -> dict[str, Any]:
        """Record that a person uploaded the kit themselves."""
        if not self.approval(pid) or self._row(pid)["state"] in DONE:
            raise Conflict("Only an approved post that has not gone out can be marked as posted.")
        if url and not presets.official(url):
            raise ValueError("Paste the post's address on the platform.")
        with self.store.tx() as db:
            db.execute("UPDATE cmp_posts SET state='posted_by_hand',updated=? WHERE id=?", (self.stamp(), pid))
            self.log(db, pid, "Posted by hand", f"{by} {url}".strip())
        return self.post(pid)

    # calendar
    def calendar(self, start: str, end: str, tz: str, campaign_id: str | None = None) -> dict[str, Any]:
        """Posts between two dates in the viewer's time zone, grouped by day, plus drafts with no time."""
        z, days, loose = when.zone(tz), {}, []
        for r in self.store.all("SELECT p.id FROM cmp_posts p JOIN cmp_campaigns c ON c.id=p.campaign_id WHERE c.archived=0"):
            p = self.post(r["id"])
            if campaign_id and p["campaign_id"] != campaign_id:
                continue
            item = {k: p[k] for k in ("id", "campaign_id", "state", "missed", "utc")} | {k: p["doc"][k] for k in ("preset", "variant_id", "folder", "account")}
            if not p["utc"]:
                loose.append(item)
                continue
            local = datetime.fromisoformat(p["utc"]).astimezone(z)
            if start <= local.date().isoformat() <= end:
                days.setdefault(local.date().isoformat(), []).append({**item, "time": f"{local:%H:%M}"})
        return {"timezone": tz, "days": [{"date": d, "posts": sorted(days[d], key=lambda x: x["utc"])} for d in sorted(days)], "unscheduled": loose}

    def queue(self) -> list[dict[str, Any]]:
        """Posts waiting for a decision, soonest first."""
        waiting = [self.post(r["id"]) for r in self.store.all("SELECT id FROM cmp_posts WHERE state='waiting'")]
        return sorted((p for p in waiting if p["state"] == "waiting"), key=lambda p: p["utc"] or "9")
