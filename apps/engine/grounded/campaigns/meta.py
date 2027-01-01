"""The official Instagram and Facebook Page integration, built against Meta's documentation and run only on a simulator.

Live use is off. ``Meta`` refuses any transport that is not simulated, so connecting a real one is a deliberate
code change that needs the founder's approval. There is no function here that can activate an ad.

Documented flow (read 2027-01-01): Facebook Login, long-lived token, Page token, then either an Instagram container
with a resumable upload, or a Page reel in start, upload and finish phases. Tokens never appear in results or errors.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

from grounded.production.store import Conflict

from . import builder, media, model, presets
from .service import Campaigns, digest

LIVE_PUBLISHING = False
GRAPH = "https://graph.facebook.com/v27.0"
UPLOAD = "https://rupload.facebook.com"
DIALOG = "https://www.facebook.com/v27.0/dialog/oauth"
SCOPES = {
    "pages_show_list": "See which Pages you manage", "pages_read_engagement": "Read the Page", "pages_manage_posts": "Publish Reels to the Page",
    "instagram_basic": "See the Instagram account", "instagram_content_publish": "Publish to Instagram", "instagram_manage_insights": "Read Instagram results",
}
NEEDS = {"instagram": {"instagram_basic", "instagram_content_publish", "pages_read_engagement"}, "facebook": {"pages_show_list", "pages_read_engagement", "pages_manage_posts"}}
OBJECTIVE = {"awareness": "OUTCOME_AWARENESS", "traffic": "OUTCOME_TRAFFIC", "engagement": "OUTCOME_ENGAGEMENT", "leads": "OUTCOME_LEADS", "sales": "OUTCOME_SALES"}
GRACE = timedelta(hours=1)
LEASE = timedelta(minutes=5)
TRIES = 3
SCHEMA = """
CREATE TABLE IF NOT EXISTS cmp_oauth(state TEXT PRIMARY KEY, redirect TEXT NOT NULL, expires TEXT NOT NULL);
"""


class PublishingDisabled(PermissionError):
    pass


class MetaError(ValueError):
    def __init__(self, text: str, kind: str):
        super().__init__(text)
        self.kind = kind


class Transport(Protocol):
    simulated: bool

    def call(self, method: str, url: str, params: dict[str, Any], headers: dict[str, str] | None = None, file: Path | None = None) -> tuple[int, Any]:
        """Return the status and decoded body. Raise TimeoutError when the outcome is unknown."""


class Tokens(Protocol):
    """Where tokens live. The studio supplies its encrypted vault; this package never writes a token to disk."""

    def put(self, secret: str) -> str: ...
    def get(self, ref: str) -> str: ...
    def drop(self, ref: str) -> None: ...


class SessionTokens:
    """Keeps tokens in memory until the studio closes."""

    def __init__(self) -> None:
        self._kept: dict[str, str] = {}

    def put(self, secret: str) -> str:
        ref = "tok_" + uuid.uuid4().hex
        self._kept[ref] = secret
        return ref

    def get(self, ref: str) -> str:
        if ref not in self._kept:
            raise MetaError("The sign-in was not kept. Connect the account again.", "token")
        return self._kept[ref]

    def drop(self, ref: str) -> None:
        self._kept.pop(ref, None)


def explain(status: int, body: Any) -> MetaError:
    """Turn a Meta error into one plain sentence and a kind that decides what happens next."""
    err = body.get("error", {}) if isinstance(body, dict) else {}
    code = err.get("code") if isinstance(err, dict) else None
    known = {190: ("The sign-in has expired or was removed. Connect the account again.", "token"), 200: ("Meta says this account has not given permission for that.", "permission"),
             10: ("Meta says this account has not given permission for that.", "permission"), 368: ("Meta has blocked this action for now. Do not try again until you have checked the account.", "blocked"),
             6000: ("Meta could not read the video file.", "media"), 1363040: ("Meta refused the video's shape.", "media"), 1363127: ("Meta refused the video's size in pixels.", "media"),
             1363128: ("Meta refused the video's length.", "media"), 1363129: ("Meta refused the video's frame rate.", "media")}
    for c in (err.get("error_subcode") if isinstance(err, dict) else None, code):
        if c in known:
            return MetaError(*known[c])
    if code in {4, 17, 32, 613, 80004} or status == 429:
        return MetaError("Meta's limit for now has been reached. Wait before trying again.", "rate")
    if status >= 500:
        return MetaError("Meta's service had a problem.", "outage")
    return MetaError(f"Meta refused the request (code {code if isinstance(code, int) else status}).", "request")


class Meta:
    def __init__(self, svc: Campaigns, transport: Transport | None = None, tokens: Tokens | None = None, *, app_id: str = "", app_secret: str = "", redirect: str = ""):
        if transport is not None and getattr(transport, "simulated", False) is not True and not LIVE_PUBLISHING:
            raise PublishingDisabled("Live publishing is off. Only the simulator can be used.")
        self.svc, self.store, self.transport = svc, svc.store, transport
        self.tokens: Tokens = tokens or SessionTokens()
        self.app_id, self._secret, self.redirect = app_id, app_secret, redirect
        with self.store.lock:
            self.store.db.executescript(SCHEMA)
            self.store.db.commit()

    def _call(self, method: str, url: str, params: dict[str, Any], headers: dict[str, str] | None = None, file: Path | None = None) -> Any:
        if self.transport is None:
            raise PublishingDisabled("Live publishing is off. Use the upload kit instead.")
        status, body = self.transport.call(method, url, params, headers, file)
        if status >= 400 or isinstance(body, dict) and "error" in body:
            raise explain(status, body)
        return body

    def _ask(self, method: str, url: str, params: dict[str, Any]) -> Any:
        """For calls where no answer simply means try again."""
        try:
            return self._call(method, url, params)
        except TimeoutError:
            raise MetaError("Meta did not answer. Try again in a minute.", "outage") from None

    def _at(self, seconds: Any) -> str | None:
        return (self.svc.now() + timedelta(seconds=int(seconds))).isoformat() if seconds else None

    # connection
    def readiness(self) -> dict[str, Any]:
        """Each step between here and real publishing, and exactly which one is missing."""
        acc = self.accounts()
        live = [a for a in acc if a["state"] == "connected"]
        steps = [
            ("account", "Have an Instagram professional account (business or creator) linked to a Facebook Page", None),
            ("identity", "Turn on two-factor sign-in, and finish Page Publishing Authorization if Meta asks for it", None),
            ("app", "Create a Meta Business-type app and add its app ID and secret in Settings", bool(self.app_id and self._secret)),
            ("redirect", "Add the studio's return address to the app's allowed addresses", bool(self.redirect) or None),
            ("connect", "Connect the account and grant every listed permission", bool(live) and all(not a["missing"] for a in live)),
            ("review", "Pass Meta App Review and Business Verification, only if people without a role on the app will use it", None),
            ("live", "Approve switching on live publishing. It is off in this version", LIVE_PUBLISHING),
        ]
        out = [{"id": i, "text": t, "state": {True: "done", False: "missing", None: "cannot check from here"}[d]} for i, t, d in steps]
        return {"live": LIVE_PUBLISHING, "mode": "off" if self.transport is None else "simulator", "steps": out, "next": next((s["text"] for s in out if s["state"] == "missing"), ""),
                "permissions": SCOPES, "accounts": acc, "fallback": "Upload kits work without any of this."}

    def begin(self) -> dict[str, str]:
        if not (self.app_id and self._secret and self.redirect):
            raise MetaError("Add the Meta app ID, secret and return address first.", "setup")
        state = secrets.token_urlsafe(32)
        with self.store.tx() as db:
            db.execute("DELETE FROM cmp_oauth WHERE expires<?", (self.svc.now().isoformat(),))
            db.execute("INSERT INTO cmp_oauth VALUES(?,?,?)", (hashlib.sha256(state.encode()).hexdigest(), self.redirect, self._at(600)))
        return {"url": DIALOG + "?" + urlencode({"client_id": self.app_id, "redirect_uri": self.redirect, "state": state, "response_type": "code", "scope": ",".join(SCOPES)}), "state": state}

    def finish(self, query: dict[str, str]) -> list[dict[str, Any]]:
        """Handle the return from Meta once. Saves one record per Page and hands back no tokens."""
        key = hashlib.sha256(query.get("state", "").encode()).hexdigest()
        with self.store.tx() as db:
            row = db.execute("SELECT * FROM cmp_oauth WHERE state=?", (key,)).fetchone()
            db.execute("DELETE FROM cmp_oauth WHERE state=?", (key,))
        if not row or datetime.fromisoformat(row["expires"]) < self.svc.now():
            raise MetaError("This sign-in link was already used or has expired. Start again.", "state")
        if query.get("error") or not query.get("code"):
            raise MetaError("The connection was cancelled. Nothing was saved.", "cancelled")
        short = self._ask("GET", f"{GRAPH}/oauth/access_token", {"client_id": self.app_id, "client_secret": self._secret, "redirect_uri": row["redirect"], "code": query["code"]})
        long = self._exchange(short["access_token"])
        token = long["access_token"]
        user = self._ask("GET", f"{GRAPH}/me", {"fields": "id", "access_token": token})["id"]
        granted = self._granted(user, token)
        pages = self._ask("GET", f"{GRAPH}/me/accounts", {"fields": "id,name,access_token,instagram_business_account", "access_token": token})["data"]
        if not pages:
            raise MetaError("No Facebook Page was shared. Connect again and choose the Page linked to your Instagram account.", "permission")
        made = []
        for p in pages:
            aid = "acc_" + p["id"]
            old = self.store.one("SELECT user_token,page_token FROM cmp_accounts WHERE id=?", aid)
            values = (aid, p["id"], p["name"][:200], (p.get("instagram_business_account") or {}).get("id", ""), user, json.dumps(sorted(granted)), self.tokens.put(token),
                      self.tokens.put(p["access_token"]), self._at(long.get("expires_in")), "connected", int(self.transport.simulated), self.svc.stamp())
            with self.store.tx() as db:
                db.execute("INSERT OR REPLACE INTO cmp_accounts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", values)
            for ref in (old or {}).values():
                self.tokens.drop(ref)
            made.append(aid)
        return [a for a in self.accounts() if a["id"] in made]

    def _exchange(self, token: str) -> dict[str, Any]:
        return self._ask("GET", f"{GRAPH}/oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": self.app_id, "client_secret": self._secret, "fb_exchange_token": token})

    def _granted(self, user: str, token: str) -> set[str]:
        return {p["permission"] for p in self._ask("GET", f"{GRAPH}/{user}/permissions", {"access_token": token})["data"] if p["status"] == "granted"}

    def accounts(self) -> list[dict[str, Any]]:
        out = []
        for a in self.store.all("SELECT * FROM cmp_accounts ORDER BY page_name"):
            scopes = set(json.loads(a["scopes"]))
            left = (datetime.fromisoformat(a["expires"]) - self.svc.now()).days if a["expires"] else None
            state = "expired" if a["state"] == "connected" and left is not None and left < 0 else a["state"]
            out.append({"id": a["id"], "page": a["page_name"], "instagram_id": a["instagram_id"], "state": state, "days_left": left, "renew_soon": left is not None and left <= 10,
                        "missing": {k: sorted(v - scopes) for k, v in NEEDS.items() if v - scopes}, "simulated": bool(a["simulated"])})
        return out

    def _account(self, aid: str | None) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM cmp_accounts WHERE id=?", aid or "")
        if not row:
            raise MetaError("Choose a connected account for this post.", "setup")
        return row

    def renew(self, aid: str) -> dict[str, Any]:
        """Exchange the token again while it still works. An expired one needs a fresh sign-in."""
        a = self._account(aid)
        try:
            new = self._exchange(self.tokens.get(a["user_token"]))
            granted = self._granted(a["user_id"], new["access_token"])
        except MetaError as exc:
            if exc.kind == "token":
                self._mark(aid, "expired")
            raise
        ref = self.tokens.put(new["access_token"])
        with self.store.tx() as db:
            db.execute("UPDATE cmp_accounts SET user_token=?,expires=?,scopes=?,state='connected' WHERE id=?", (ref, self._at(new.get("expires_in")), json.dumps(sorted(granted)), aid))
        self.tokens.drop(a["user_token"])
        return next(x for x in self.accounts() if x["id"] == aid)

    def _mark(self, aid: str, state: str) -> None:
        with self.store.tx() as db:
            db.execute("UPDATE cmp_accounts SET state=? WHERE id=?", (state, aid))

    def disconnect(self, aid: str) -> dict[str, Any]:
        """Forget this sign-in here and ask Meta to remove the app. That covers every Page the same person connected."""
        a = self._account(aid)
        try:
            gone = self._call("DELETE", f"{GRAPH}/{a['user_id']}/permissions", {"access_token": self.tokens.get(a["user_token"])}) in (True, {"success": True})
        except (MetaError, TimeoutError, PublishingDisabled):
            gone = False
        for r in self.store.all("SELECT id,user_token,page_token FROM cmp_accounts WHERE user_id=?", a["user_id"]):
            self.tokens.drop(r["user_token"])
            self.tokens.drop(r["page_token"])
            with self.store.tx() as db:
                db.execute("DELETE FROM cmp_accounts WHERE id=?", (r["id"],))
        return {"forgotten": True, "removed_at_meta": gone, "text": "Disconnected." if gone else "Forgotten here. Meta did not confirm, so also remove the app in your Facebook settings."}

    # publishing
    def _approved(self, pid: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]:
        ok = self.svc.approval(pid)
        if not ok:
            raise MetaError("This post is not approved, or it changed after approval.", "approval")
        post = self.svc.post(pid)
        platform = presets.DATA["presets"][post["doc"]["preset"]]["platform"]
        if platform not in NEEDS:
            raise MetaError("Only Instagram and Facebook can be connected so far. Use the upload kit.", "setup")
        acc = self._account(post["doc"]["account"]["connected_id"])
        view = next(a for a in self.accounts() if a["id"] == acc["id"])
        if view["state"] != "connected":
            raise MetaError("The sign-in has expired or was removed. Connect the account again.", "token")
        if view["missing"].get(platform):
            raise MetaError("Permission is missing: " + ", ".join(SCOPES[s] for s in view["missing"][platform]) + ".", "permission")
        if platform == "instagram" and not acc["instagram_id"]:
            raise MetaError("No Instagram professional account is linked to this Page.", "setup")
        if presets.DATA["presets"][post["doc"]["preset"]]["kind"] != "video":
            raise MetaError("Meta only accepts pictures from a public web address, and this studio keeps files on your computer. Use the upload kit.", "setup")
        return post, acc, ok, platform

    def status(self, pid: str) -> dict[str, Any] | None:
        row = self.store.one("SELECT post_id,stage,remote,tries,error,updated FROM cmp_publish WHERE post_id=?", pid)
        return {**row, "simulated": True, "text": "Simulated. Nothing was published."} if row else None

    def _set(self, pid: str, **kw: Any) -> None:
        kw["updated"] = self.svc.stamp()
        with self.store.tx() as db:
            db.execute(f"UPDATE cmp_publish SET {','.join(k + '=?' for k in kw)} WHERE post_id=?", (*kw.values(), pid))

    def prepare(self, pid: str) -> dict[str, Any]:
        """Upload an approved post and stop before publishing, so it can be previewed."""
        return self._advance(pid, False)

    def publish(self, pid: str) -> dict[str, Any]:
        """Take an approved post one step further, and publish once it is ready and due."""
        return self._advance(pid, True)

    def _advance(self, pid: str, go: bool) -> dict[str, Any]:
        post, acc, ok, platform = self._approved(pid)
        due = datetime.fromisoformat(post["utc"])
        if post["state"] == "posted_by_hand":
            raise Conflict("This post was already posted by hand.")
        row = self.store.one("SELECT * FROM cmp_publish WHERE post_id=?", pid)
        if row and row["stage"] == "published":
            return self.status(pid)
        if go and self.svc.now() < due:
            raise MetaError("It is not time to publish this yet.", "schedule")
        if go and self.svc.now() > due + GRACE and not (row and row["stage"] in {"publishing", "unknown"}):
            raise MetaError("The approved time was missed by more than an hour. Choose a new time and approve it again.", "schedule")
        snap = self.svc.snapshot(pid)
        if row and row["fingerprint"] != ok["fingerprint"] and row["stage"] not in {"publishing", "unknown"}:
            row = None  # approved again with changes: start over, because what was prepared is not what was approved
        dup = digest([acc["id"], post["doc"]["preset"], snap["asset"]["sha256"]])
        now, token = self.svc.now(), (self.svc.now() + LEASE).isoformat()
        with self.store.tx() as db:
            if row is None:
                db.execute("DELETE FROM cmp_publish WHERE post_id=? AND fingerprint<>? AND busy_until<?", (pid, ok["fingerprint"], now.isoformat()))
            clash = db.execute("SELECT post_id FROM cmp_publish WHERE duplicate_key=? AND post_id<>? AND (stage IN('publishing','unknown','published') OR busy_until>?)",
                               (dup, pid, now.isoformat())).fetchone()
            if clash:
                raise Conflict("This video was already sent to this account from another post.")
            db.execute("INSERT OR IGNORE INTO cmp_publish(post_id,fingerprint,duplicate_key,stage,updated) VALUES(?,?,?,'start',?)", (pid, ok["fingerprint"], dup, self.svc.stamp()))
            if db.execute("UPDATE cmp_publish SET busy_until=? WHERE post_id=? AND busy_until<?", (token, pid, now.isoformat())).rowcount != 1:
                raise Conflict("This post is already being sent.")
        try:
            if (self.svc.approval(pid) or {}).get("fingerprint") != ok["fingerprint"]:
                raise MetaError("This post is not approved, or it changed after approval.", "approval")
            self._run(pid, acc, post, platform, go)
        finally:
            self._set(pid, busy_until="")
        return self.status(pid)

    def _run(self, pid: str, acc: dict[str, Any], post: dict[str, Any], platform: str, go: bool) -> None:
        step = self._instagram if platform == "instagram" else self._facebook
        for _ in range(8):
            row = self.store.one("SELECT * FROM cmp_publish WHERE post_id=?", pid)
            if row["stage"] in {"failed", "published"} or row["stage"] == "ready" and not go:
                return
            try:
                if not step(row, acc, post):
                    return
            except TimeoutError:
                self._unsure(row, "Meta did not answer.")
                return
            except MetaError as exc:
                sent, risky = row.get("sent"), row["stage"] in {"publishing", "unknown"}
                if exc.kind == "outage":
                    self._unsure(row, str(exc))
                    return
                if exc.kind == "token":
                    self._mark(acc["id"], "expired")
                if sent and exc.kind in {"rate", "token", "permission"}:
                    self._set(pid, stage="ready", sent_at="", error=str(exc))  # a clear refusal: nothing was published
                elif exc.kind in {"rate", "token", "permission"} or risky and not sent and exc.kind != "media":
                    self._set(pid, error=str(exc))
                else:
                    self._set(pid, stage="failed", error=str(exc))
                return

    def _unsure(self, row: dict[str, Any], text: str) -> None:
        """Only the final call can take effect without us knowing. Everything before it is invisible and safe to repeat."""
        if row.get("sent") or row["stage"] in {"publishing", "unknown"}:
            self._set(row["post_id"], stage="unknown", error=text + " Checking before any retry, so it is not posted twice.")
        else:
            self._retry(row, text)

    def _settling(self, row: dict[str, Any]) -> bool:
        """After an unanswered publish, give Meta time to show the result before sending again."""
        return bool(row["sent_at"]) and self.svc.now() - datetime.fromisoformat(row["sent_at"]) < LEASE

    def _retry(self, row: dict[str, Any], text: str) -> None:
        n = row["tries"] + 1
        self._set(row["post_id"], tries=n, error=text, stage="failed" if n >= TRIES else row["stage"])

    def _done(self, pid: str, remote: str) -> bool:
        self._set(pid, stage="published", remote=remote, error="")
        with self.store.tx() as db:
            db.execute("UPDATE cmp_posts SET state='simulated',updated=? WHERE id=?", (self.svc.stamp(), pid))
            self.svc.log(db, pid, "Simulated publishing finished", "Nothing was published.")
        return False

    def _upload(self, row: dict[str, Any], url: str, token: str, post: dict[str, Any]) -> None:
        video = media.export(self.store, post["doc"]["export_id"])["video"]
        self._call("POST", url, {}, {"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(video.stat().st_size)}, video)

    def _words(self, post: dict[str, Any]) -> str:
        return builder.compose(post["doc"]["caption"], post["doc"]["hashtags"])

    def _instagram(self, row: dict[str, Any], acc: dict[str, Any], post: dict[str, Any]) -> bool:
        """One step. Returns True when the next step can run straight away."""
        pid, doc, token, ig = row["post_id"], post["doc"], self.tokens.get(acc["page_token"]), acc["instagram_id"]
        stage = row["stage"]
        if stage == "start":
            params = {"media_type": "STORIES" if doc["preset"] == "instagram_stories" else "REELS", "upload_type": "resumable", "access_token": token}
            if params["media_type"] == "REELS":
                params |= {"caption": self._words(post), "thumb_offset": int(media.cover(media.export(self.store, doc["export_id"]), doc["cover_at"]) * 1000), "share_to_feed": "true" if doc["share_to_feed"] else "false"}
            got = self._call("POST", f"{GRAPH}/{ig}/media", params)
            # the upload address is rebuilt here, so a reply cannot send the token to another host
            self._set(pid, stage="uploading", container=str(got["id"]), upload_url=f"{UPLOAD}/ig-api-upload/v27.0/{got['id']}", error="")
            return True
        if stage == "uploading":
            self._upload(row, row["upload_url"], token, post)
            self._set(pid, stage="processing", error="")
            return True
        code = self._call("GET", f"{GRAPH}/{row['container']}", {"fields": "status_code", "access_token": token})["status_code"]
        if code == "PUBLISHED":
            return self._done(pid, row["remote"] or f"container:{row['container']}")
        if code == "EXPIRED":  # never published, so a new container cannot make a second post
            self._set(pid, stage="start", container="", sent_at="", error="The prepared post expired after 24 hours. Preparing it again.")
            return True
        if code == "ERROR":
            raise MetaError("Instagram could not process the video.", "media")
        if stage == "processing":
            if code == "FINISHED":
                self._set(pid, stage="ready", error="")
                return True
            return False
        if code != "FINISHED" or self._settling(row):
            return False
        quota = self._call("GET", f"{GRAPH}/{ig}/content_publishing_limit", {"fields": "config,quota_usage", "access_token": token})["data"][0]
        if quota["quota_usage"] >= quota.get("config", {}).get("quota_total", 50):
            raise MetaError("This account has reached Instagram's limit for posts sent by apps in 24 hours. Wait before trying again.", "rate")
        self._set(pid, stage="publishing", sent_at=self.svc.stamp(), error="")
        row["sent"] = True
        got = self._call("POST", f"{GRAPH}/{ig}/media_publish", {"creation_id": row["container"], "access_token": token})
        return self._done(pid, str(got["id"]))

    def _facebook(self, row: dict[str, Any], acc: dict[str, Any], post: dict[str, Any]) -> bool:
        pid, token, page = row["post_id"], self.tokens.get(acc["page_token"]), acc["page_id"]
        stage = row["stage"]
        if stage == "start":
            got = self._call("POST", f"{GRAPH}/{page}/video_reels", {"upload_phase": "start", "access_token": token})
            self._set(pid, stage="uploading", container=str(got["video_id"]), upload_url=f"{UPLOAD}/video-upload/v27.0/{got['video_id']}", error="")
            return True
        if stage == "uploading":
            self._upload(row, row["upload_url"], token, post)
            self._set(pid, stage="processing", error="")
            return True
        state = self._call("GET", f"{GRAPH}/{row['container']}", {"fields": "status", "access_token": token})["status"]
        if (state.get("publishing_phase") or {}).get("status") == "complete":
            return self._done(pid, row["container"])
        if any((state.get(p) or {}).get("status") == "error" for p in ("uploading_phase", "processing_phase", "publishing_phase")):
            raise MetaError("Facebook could not process the video.", "media")
        if stage == "processing":
            if (state.get("uploading_phase") or {}).get("status") != "complete":
                return False
            self._set(pid, stage="ready", error="")
            return True
        if stage in {"publishing", "unknown"} and (state.get("publishing_phase") or {}).get("status") != "not_started" or self._settling(row):
            return False
        self._set(pid, stage="publishing", sent_at=self.svc.stamp(), error="")
        row["sent"] = True
        self._call("POST", f"{GRAPH}/{page}/video_reels", {"upload_phase": "finish", "video_id": row["container"], "video_state": "PUBLISHED", "description": self._words(post), "access_token": token})
        return True

    def run_due(self) -> list[dict[str, Any]]:
        """Move every approved, connected post that is due. Safe to call again at any time."""
        out = []
        for r in self.store.all("SELECT id FROM cmp_posts WHERE state NOT IN('posted_by_hand','simulated')"):
            p = self.svc.post(r["id"])
            if p["approval"] and p["doc"]["account"]["connected_id"] and p["utc"] and datetime.fromisoformat(p["utc"]) <= self.svc.now():
                try:
                    out.append(self.publish(r["id"]))
                except (MetaError, Conflict) as exc:
                    out.append({"post_id": r["id"], "stage": "stopped", "error": str(exc), "simulated": True})
        return out

    # paid distribution
    def ad_draft(self, pid: str) -> dict[str, Any]:
        """The paused campaign that an approved paid plan would create. Building it sends nothing."""
        ok, post = self.svc.approval(pid), self.svc.post(pid)
        if not ok or not post["doc"]["paid"]:
            raise MetaError("A paid plan needs its own approval first.", "approval")
        paid, camp = model.Paid.model_validate(post["doc"]["paid"]), self.svc.campaign(post["campaign_id"])
        cap = paid.lifetime_cap if paid.lifetime_cap is not None else paid.daily_cap
        params = {"name": camp["code"], "objective": OBJECTIVE[camp["doc"]["goal"]], "status": "PAUSED", "special_ad_categories": json.dumps(paid.special_categories),
                  "lifetime_budget" if paid.lifetime_cap is not None else "daily_budget": int(cap * Decimal(100))}
        return {"params": params, "currency": paid.currency, "total_exposure": str(paid.exposure()), "starts": paid.starts.isoformat(), "ends": paid.ends.isoformat(),
                "audience": paid.audience, "state": "draft", "text": "Nothing was created. Ads cannot be switched on from this version."}

    def ad_check(self, pid: str, ad_account: str) -> dict[str, Any]:
        """Ask the simulator to validate the paused draft without creating it."""
        draft = self.ad_draft(pid)
        if not ad_account.isdigit():
            raise MetaError("The ad account number contains digits only.", "setup")
        acc = self._account(self.svc.post(pid)["doc"]["account"]["connected_id"])
        self._ask("POST", f"{GRAPH}/act_{ad_account}/campaigns", {**draft["params"], "execution_options": '["validate_only"]', "access_token": self.tokens.get(acc["user_token"])})
        return {**draft, "state": "validated on the simulator"}

    def activate(self, *_: Any, **__: Any) -> None:
        raise PublishingDisabled("Ad activation and spending are off in this version.")
