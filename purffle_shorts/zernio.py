"""Scheduling TikTok posts through Zernio (zernio.com), which holds the TikTok sign-in and publishes each
post at its time:

    python -m purffle_shorts schedule FOLDER... --start 2026-12-16T12:00 --every 2h

Each rendered video (its output folder) is uploaded once and scheduled once, at start, start + every,
start + 2 x every... in the order given. The caption is the video's title and description from its
metadata.json (the script's hashtags included, "#shorts" left out). Videos go out public, with TikTok's
AI-generated label when SYNTHETIC_MEDIA is on (the default).

Set ZERNIO_API_KEY. ZERNIO_ACCOUNT_ID picks the TikTok account; without it the one connected TikTok
account is used. The result (scheduled with the post id, failed with the reason, or cancelled) is kept in
the video's metadata.json under "zernio".

A day is all or nothing, so a story never goes out with a part missing:
- Before anything is sent, every video is checked (check()): short.mp4 and metadata.json are there, the
  title is set, the length is within the limits (90 to 120 seconds unless changed), and no scene fell back
  to a plain background. One problem and nothing is sent.
- A busy Zernio (HTTP 408, 409, 429, 5xx, or a network error) is asked again, up to 5 tries with a wait
  that doubles from 5 seconds. A refusal (any other 4xx) is not asked again.
- If one video still fails, the posts of that day that were already scheduled are deleted (cancelled) and
  the later videos are not sent. A post that is already published can't be deleted: that is reported.

A scheduled video is never sent again, and every post request carries an Idempotency-Key, so a retry after
a lost answer returns the first post instead of making a second one. A cancelled video gets a new key, so
the next try makes a new post instead of getting the deleted one back.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import requests

from .config import Settings
from .crosspost import caption
from .utils import http, redact, with_retries

log = logging.getLogger("purffle")

API = "https://api.zernio.com/v2"
TRIES = 5
FIRST_WAIT = 5.0
MIN_SECONDS, MAX_SECONDS = 90.0, 120.0


class ZernioError(Exception):
    pass


class ZernioBusy(ZernioError):
    """A temporary answer (rate limit, server error): worth asking again."""


def times(start: datetime, count: int, every: timedelta) -> list[datetime]:
    return [start + every * i for i in range(count)]


def _headers(s: Settings, key: str = "") -> dict:
    h = {"Authorization": f"Bearer {s.zernio_api_key}"}
    if key:
        h["Idempotency-Key"] = key
    return h


def _check(resp: requests.Response, what: str) -> dict:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400:
        err = data.get("error") if isinstance(data, dict) else None
        msg = (err.get("message") if isinstance(err, dict) else err) or resp.text[:300]
        busy = resp.status_code in (408, 409, 429) or resp.status_code >= 500
        raise (ZernioBusy if busy else ZernioError)(f"{what}: HTTP {resp.status_code}: {msg}")
    return data if isinstance(data, dict) else {}


def _call(send, what: str) -> dict:
    """send() makes one request; a busy answer or a network error is tried again, up to TRIES times."""
    return with_retries(lambda: _check(send(), what), attempts=TRIES, base_delay=FIRST_WAIT, label=what,
                        retry_on=(ZernioBusy, requests.RequestException))


def account_id(s: Settings) -> str:
    """ZERNIO_ACCOUNT_ID, or the only connected TikTok account."""
    if s.zernio_account_id:
        return s.zernio_account_id
    data = _call(lambda: http().get(f"{API}/accounts", headers=_headers(s), timeout=30,
                                    params={"platform": "tiktok", "status": "connected"}), "Zernio accounts")
    tiktok = [a for a in data.get("data") or [] if a.get("platform") == "tiktok"]
    if not tiktok:
        raise ZernioError("No connected TikTok account in Zernio: connect one in its dashboard")
    if len(tiktok) > 1:
        names = ", ".join(f"{a.get('username')} ({a.get('id')})" for a in tiktok)
        raise ZernioError(f"Several TikTok accounts in Zernio, set ZERNIO_ACCOUNT_ID to one of: {names}")
    return str(tiktok[0]["id"])


def _upload(s: Settings, video: Path, key: str) -> str:
    """Upload the video to Zernio's storage; returns its public URL."""
    up = _call(lambda: http().post(f"{API}/media/uploads", headers=_headers(s, key + "-media"), timeout=60,
                                   json={"filename": f"{video.parent.name}.mp4", "contentType": "video/mp4",
                                         "size": video.stat().st_size}), "Zernio upload")

    def put():
        with video.open("rb") as f:
            return http().put(up["uploadUrl"], data=f, headers={"Content-Type": "video/mp4"}, timeout=600)

    _call(put, "Zernio upload (storage)")
    done = _call(lambda: http().post(f"{API}/media/uploads/{up['id']}/complete", headers=_headers(s),
                                     timeout=60), "Zernio upload")
    return str(done.get("url") or up["url"])


def _meta(folder: Path) -> dict:
    return json.loads((folder / "metadata.json").read_text())


def _save(folder: Path, result: dict) -> None:
    meta = _meta(folder)
    meta["zernio"] = result
    (folder / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def schedule(s: Settings, folder: Path, when: datetime, account: str = "") -> dict:
    """Upload one rendered video and schedule its TikTok post at ``when`` (timezone-aware)."""
    meta = _meta(folder)
    prev = meta.get("zernio") or {}
    if prev.get("status") == "scheduled":
        return prev
    at = when.isoformat()
    rnd = int(prev.get("round") or 0)  # goes up by one with each cancel, so a new try gets a new key
    key = "purffle-" + hashlib.sha1(f"{folder.name}|{at}{f'|{rnd}' if rnd else ''}".encode()).hexdigest()[:24]
    try:
        acc = account or account_id(s)
        url = _upload(s, folder / "short.mp4", key)
        body = {"content": caption(meta, "tiktok"), "scheduledFor": at,
                "mediaItems": [{"type": "video", "url": url}],
                "platforms": [{"platform": "tiktok", "accountId": acc, "platformOptions": {
                    "privacyLevel": "PUBLIC_TO_EVERYONE", "allowComment": True, "allowDuet": True,
                    "allowStitch": True, "contentPreviewConfirmed": True, "expressConsentGiven": True,
                    "videoMadeWithAi": s.synthetic_media}}]}
        post = _call(lambda: http().post(f"{API}/posts", headers=_headers(s, key), json=body, timeout=60),
                     "Zernio post")
        result = {"status": "scheduled", "id": str(post.get("id") or ""), "at": at}
    except (ZernioError, requests.RequestException, KeyError, OSError) as e:
        result = {"status": "failed", "error": _clean(s, e), "at": at}
        log.warning("Zernio: %s not scheduled: %s", folder.name, result["error"])
    if rnd:
        result["round"] = rnd
    _save(folder, result)
    return result


def _clean(s: Settings, e: Exception) -> str:
    return redact(e).replace(s.zernio_api_key or "\0", "***")


def cancel(s: Settings, folder: Path) -> dict:
    """Delete the video's scheduled post. Its record becomes "cancelled"; if Zernio refuses (a post that is
    already published, for one), the record stays "scheduled" with the reason in "cancel_error"."""
    rec = dict(_meta(folder).get("zernio") or {})
    if rec.get("status") != "scheduled" or not rec.get("id"):
        return rec
    try:
        _call(lambda: http().delete(f"{API}/posts/{rec['id']}", headers=_headers(s), timeout=60), "Zernio cancel")
        rec = {"status": "cancelled", "id": rec["id"], "at": rec.get("at", ""),
               "round": int(rec.get("round") or 0) + 1}
    except (ZernioError, requests.RequestException) as e:
        rec["cancel_error"] = _clean(s, e)
        log.warning("Zernio: could not cancel %s: %s", folder.name, rec["cancel_error"])
    _save(folder, rec)
    return rec


def check(folders: list[Path], min_seconds: float = MIN_SECONDS, max_seconds: float = MAX_SECONDS) -> dict:
    """{folder: what is wrong} for every video that must not be posted. Empty when the day is ready."""
    problems: dict[Path, str] = {}
    for folder in folders:
        if not (folder / "short.mp4").is_file():
            problems[folder] = "no short.mp4"
            continue
        try:
            meta = _meta(folder)
        except (OSError, ValueError):
            problems[folder] = "no readable metadata.json"
            continue
        wrong = []
        if not (meta.get("title") or "").strip():
            wrong.append("no title")
        seconds = float(meta.get("duration") or 0)
        if not min_seconds <= seconds <= max_seconds:
            wrong.append(f"{seconds:.0f}s long (allowed {min_seconds:.0f} to {max_seconds:.0f})")
        plain = sorted({int(v["id"].rsplit("-", 1)[-1]) + 1 for v in meta.get("visuals") or []
                        if v.get("kind") == "generated" and str(v.get("id", "")).rsplit("-", 1)[-1].isdigit()})
        if plain:
            wrong.append("no picture for " + ", ".join(f"scene {n}" for n in plain))
        if wrong:
            problems[folder] = "; ".join(wrong)
    return problems


def schedule_all(s: Settings, folders: list[Path], start: datetime, every: timedelta,
                 min_seconds: float = MIN_SECONDS, max_seconds: float = MAX_SECONDS) -> list[dict]:
    """Schedule the day's videos one ``every`` apart from ``start``, all or nothing: returns [] without
    sending anything when check() finds a problem, and cancels the day's scheduled posts when one fails."""
    if check(folders, min_seconds, max_seconds):
        return []
    try:
        acc = account_id(s)
    except (ZernioError, requests.RequestException):
        acc = ""  # the first video tries again and records why it failed
    when = times(start, len(folders), every)
    results: list[dict] = []
    for folder, at in zip(folders, when):
        r = schedule(s, folder, at, acc)
        results.append(r)
        if r["status"] != "scheduled":
            break
    if len(results) == len(folders) and results[-1]["status"] == "scheduled":
        return results
    failed = len(results) - 1
    out = []
    for i, (folder, at) in enumerate(zip(folders, when)):
        if i == failed:
            out.append(results[i])
            continue
        rec = cancel(s, folder)
        out.append(rec if rec.get("status") in ("scheduled", "cancelled") else
                   {"status": "not sent", "at": at.isoformat()})
    return out
