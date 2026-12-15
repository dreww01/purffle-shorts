"""Scheduling TikTok posts through Zernio (zernio.com), with its API faked: one upload and one scheduled
post per video, a time per post, results kept in the video's metadata.json, and no double posts."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from purffle_shorts import cli
from purffle_shorts import zernio as Z
from purffle_shorts.config import Settings

from .test_crosspost import Fake, Resp

API = "https://api.zernio.com/v2"
WAT = timezone(timedelta(hours=1))


class FakeZ(Fake):
    def put(self, url, **kw):
        if hasattr(kw.get("data"), "read"):
            kw["body"] = kw["data"].read()
        return self._answer("PUT", url, **kw)

    def delete(self, url, **kw):
        return self._answer("DELETE", url, **kw)


def _video(tmp_path, n):
    folder = tmp_path / f"20261215-0{n}0000_part-{n}"
    folder.mkdir()
    (folder / "short.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 500)
    (folder / "metadata.json").write_text(json.dumps({
        "title": f"Trapped In The Morgue When The Dead Woke (Part {n}) #shorts",
        "description": f"Part {n}. It gets worse. Fiction.\n\n#shorts #zombie #horrorstory"}))
    return folder


def _answers(n, post_status=201):
    return [("POST", "/v2/media/uploads", Resp({"id": f"up{n}", "uploadUrl": f"https://store/up{n}",
                                                 "url": f"https://cdn/up{n}.mp4", "expiresIn": 3600}, 201)),
            ("PUT", f"https://store/up{n}", Resp(None, 200, " ")),
            ("POST", f"/v2/media/uploads/up{n}/complete", Resp({"url": f"https://cdn/up{n}.mp4"})),
            ("POST", "/v2/posts", Resp({"id": f"post{n}", "status": "scheduled"}, post_status))]


def _ready(folder, seconds=105.0, visuals=None):
    meta = json.loads((folder / "metadata.json").read_text())
    meta["duration"] = seconds
    meta["visuals"] = visuals or [{"source": "openai-images", "id": "scene00_ai.png", "kind": "image"}]
    (folder / "metadata.json").write_text(json.dumps(meta))
    return folder


def _settings(**kw):
    return Settings(zernio_api_key="zk-secret", zernio_account_id="acc1", **kw)


def test_times_are_spaced_from_the_start():
    start = datetime(2026, 12, 16, 12, 0, tzinfo=WAT)
    assert [t.hour for t in Z.times(start, 5, timedelta(hours=2))] == [12, 14, 16, 18, 20]


def test_one_upload_and_one_scheduled_tiktok_post_per_video(tmp_path, monkeypatch):
    folder = _video(tmp_path, 1)
    fake = FakeZ(_answers(1))
    monkeypatch.setattr(Z, "http", lambda: fake)
    when = datetime(2026, 12, 16, 12, 0, tzinfo=WAT)
    out = Z.schedule(_settings(), folder, when)
    assert out == {"status": "scheduled", "id": "post1", "at": "2026-12-16T12:00:00+01:00"}
    (_, _, up), (_, _, put), _, (_, url, post) = fake.calls
    assert up["json"]["contentType"] == "video/mp4" and up["json"]["size"] == (folder / "short.mp4").stat().st_size
    assert put["headers"] == {"Content-Type": "video/mp4"} and put["body"].startswith(b"\x00\x00\x00\x18ftyp")
    body = post["json"]
    assert url == f"{API}/posts" and post["headers"]["Authorization"] == "Bearer zk-secret"
    assert body["scheduledFor"] == "2026-12-16T12:00:00+01:00"
    assert body["mediaItems"] == [{"type": "video", "url": "https://cdn/up1.mp4"}]
    tiktok = body["platforms"][0]
    assert tiktok["platform"] == "tiktok" and tiktok["accountId"] == "acc1"
    opts = tiktok["platformOptions"]
    assert opts["privacyLevel"] == "PUBLIC_TO_EVERYONE" and opts["contentPreviewConfirmed"] is True
    assert opts["expressConsentGiven"] is True and opts["videoMadeWithAi"] is True
    assert opts["allowComment"] and opts["allowDuet"] and opts["allowStitch"]
    # the caption: title and description with the story's hashtags, without "#shorts" (YouTube only)
    assert body["content"].startswith("Trapped In The Morgue When The Dead Woke (Part 1)\n\nPart 1.")
    assert "#zombie #horrorstory" in body["content"] and "#shorts" not in body["content"]
    saved = json.loads((folder / "metadata.json").read_text())["zernio"]
    assert saved == out


def test_a_retry_never_posts_twice(tmp_path, monkeypatch):
    folder = _video(tmp_path, 1)
    when = datetime(2026, 12, 16, 12, 0, tzinfo=WAT)
    fake = FakeZ(_answers(1))
    monkeypatch.setattr(Z, "http", lambda: fake)
    Z.schedule(_settings(), folder, when)
    key = fake.calls[-1][2]["headers"]["Idempotency-Key"]
    again = FakeZ([])  # already scheduled: nothing is sent at all
    monkeypatch.setattr(Z, "http", lambda: again)
    assert Z.schedule(_settings(), folder, when)["id"] == "post1" and again.calls == []
    meta = json.loads((folder / "metadata.json").read_text())
    meta.pop("zernio")  # even if the record is lost, Zernio sees the same key and returns the first post
    (folder / "metadata.json").write_text(json.dumps(meta))
    third = FakeZ(_answers(1, post_status=200))
    monkeypatch.setattr(Z, "http", lambda: third)
    Z.schedule(_settings(), folder, when)
    assert third.calls[-1][2]["headers"]["Idempotency-Key"] == key


def test_the_tiktok_account_is_found_when_not_set(tmp_path, monkeypatch):
    fake = FakeZ([("GET", "/v2/accounts", Resp({"data": [
        {"id": "acc9", "platform": "tiktok", "username": "itgetsworse", "status": "connected"}]}))])
    monkeypatch.setattr(Z, "http", lambda: fake)
    assert Z.account_id(Settings(zernio_api_key="zk")) == "acc9"
    assert "platform=tiktok" in fake.calls[0][1] or fake.calls[0][2]["params"]["platform"] == "tiktok"
    two = FakeZ([("GET", "/v2/accounts", Resp({"data": [
        {"id": "a", "platform": "tiktok", "username": "one", "status": "connected"},
        {"id": "b", "platform": "tiktok", "username": "two", "status": "connected"}]}))])
    monkeypatch.setattr(Z, "http", lambda: two)
    with pytest.raises(Z.ZernioError, match="ZERNIO_ACCOUNT_ID.*one.*two"):
        Z.account_id(Settings(zernio_api_key="zk"))
    none = FakeZ([("GET", "/v2/accounts", Resp({"data": []}))])
    monkeypatch.setattr(Z, "http", lambda: none)
    with pytest.raises(Z.ZernioError, match="No connected TikTok account"):
        Z.account_id(Settings(zernio_api_key="zk"))


def test_the_schedule_command_shows_its_plan_without_posting(tmp_path, monkeypatch, capsys):
    a, b = _ready(_video(tmp_path, 1)), _ready(_video(tmp_path, 2))
    monkeypatch.setenv("ZERNIO_API_KEY", "zk")
    monkeypatch.setattr(Z, "http", lambda: FakeZ([]))  # any request would fail the test
    code = cli.main(["schedule", str(a), str(b), "--start", "2026-12-16T12:00+01:00", "--every", "2h",
                     "--dry-run"])
    out = capsys.readouterr().out
    assert code == 0 and "2026-12-16 12:00" in out and "2026-12-16 14:00" in out and "Part 2" in out
    assert "zernio" not in json.loads((a / "metadata.json").read_text())


def test_zernio_settings_come_from_the_env(monkeypatch):
    monkeypatch.setenv("ZERNIO_API_KEY", "zk")
    monkeypatch.setenv("ZERNIO_ACCOUNT_ID", "acc1")
    s = Settings.from_env()
    assert (s.zernio_api_key, s.zernio_account_id) == ("zk", "acc1")


@pytest.fixture
def no_sleep(monkeypatch):
    waits = []
    monkeypatch.setattr("purffle_shorts.utils.time.sleep", waits.append)
    monkeypatch.setattr("purffle_shorts.utils.random.uniform", lambda a, b: 0)
    return waits


def test_a_busy_zernio_is_asked_again_with_backoff_and_a_refusal_is_not(tmp_path, monkeypatch, no_sleep):
    folder = _video(tmp_path, 1)
    busy = _answers(1)
    busy[3:3] = [("POST", "/v2/posts", Resp({"error": {"message": "slow down"}}, 429)),
                 ("POST", "/v2/posts", Resp({"error": {"message": "oops"}}, 502))]
    fake = FakeZ(busy)
    monkeypatch.setattr(Z, "http", lambda: fake)
    out = Z.schedule(_settings(), folder, datetime(2026, 12, 16, 12, 0, tzinfo=WAT))
    assert out["status"] == "scheduled" and len(no_sleep) == 2
    keys = {c[2]["headers"]["Idempotency-Key"] for c in fake.calls if c[1].endswith("/v2/posts")}
    assert len(keys) == 1  # every try carries the same key, so Zernio makes one post at most
    refused = _answers(2)
    refused[-1] = ("POST", "/v2/posts", Resp({"error": {"message": "bad caption"}}, 400))
    fake2 = FakeZ(refused)
    monkeypatch.setattr(Z, "http", lambda: fake2)
    out = Z.schedule(_settings(), _video(tmp_path, 2), datetime(2026, 12, 16, 14, 0, tzinfo=WAT))
    assert out["status"] == "failed" and sum(c[1].endswith("/v2/posts") for c in fake2.calls) == 1


def test_zernio_gives_up_after_five_tries(tmp_path, monkeypatch, no_sleep):
    folder = _video(tmp_path, 1)
    fake = FakeZ(_answers(1)[:3] + [("POST", "/v2/posts", Resp({"error": {"message": "down"}}, 503))] * 5)
    monkeypatch.setattr(Z, "http", lambda: fake)
    out = Z.schedule(_settings(), folder, datetime(2026, 12, 16, 12, 0, tzinfo=WAT))
    assert out["status"] == "failed" and "down" in out["error"]
    assert sum(c[1].endswith("/v2/posts") for c in fake.calls) == 5


def test_a_day_is_checked_before_anything_is_sent(tmp_path, monkeypatch):
    good = _ready(_video(tmp_path, 1))
    short = _ready(_video(tmp_path, 2), seconds=70)
    long = _ready(_video(tmp_path, 3), seconds=125)
    plain = _ready(_video(tmp_path, 4), visuals=[{"source": "generated", "id": "gradient-3", "kind": "generated"}])
    gone = _ready(_video(tmp_path, 5))
    (gone / "short.mp4").unlink()
    fake = FakeZ([])  # any request would fail the test
    monkeypatch.setattr(Z, "http", lambda: fake)
    problems = Z.check([good, short, long, plain, gone], 90, 120)
    assert set(problems) == {short, long, plain, gone}
    assert "70" in problems[short] and "125" in problems[long]
    assert "scene 4" in problems[plain] and "short.mp4" in problems[gone]
    out = Z.schedule_all(_settings(), [good, short], datetime(2026, 12, 16, 12, 0, tzinfo=WAT),
                         timedelta(hours=2))
    assert out == [] and fake.calls == []
    assert "zernio" not in json.loads((good / "metadata.json").read_text())


def test_one_failed_part_cancels_the_days_scheduled_parts(tmp_path, monkeypatch, no_sleep):
    a, b, c = (_ready(_video(tmp_path, n)) for n in (1, 2, 3))
    bad = _answers(2)
    bad[-1] = ("POST", "/v2/posts", Resp({"error": {"message": "video too long"}}, 400))
    fake = FakeZ(_answers(1) + bad + [("DELETE", "/v2/posts/post1", Resp({"id": "post1", "deleted": True}))])
    monkeypatch.setattr(Z, "http", lambda: fake)
    out = Z.schedule_all(_settings(), [a, b, c], datetime(2026, 12, 16, 12, 0, tzinfo=WAT), timedelta(hours=2))
    assert [r["status"] for r in out] == ["cancelled", "failed", "not sent"]
    assert not any(c[1].startswith(f"{API}/media") and "up3" in str(c) for c in fake.calls)  # Part 3 never sent
    assert json.loads((a / "metadata.json").read_text())["zernio"]["status"] == "cancelled"
    # the next try sends Part 1 again under a new key: the old key would only return the deleted post
    old_key = next(c[2]["headers"]["Idempotency-Key"] for c in fake.calls if c[1].endswith("/v2/posts"))
    again = FakeZ(_answers(1) + _answers(2) + _answers(3))
    monkeypatch.setattr(Z, "http", lambda: again)
    out = Z.schedule_all(_settings(), [a, b, c], datetime(2026, 12, 16, 12, 0, tzinfo=WAT), timedelta(hours=2))
    assert [r["status"] for r in out] == ["scheduled"] * 3
    new_key = next(c[2]["headers"]["Idempotency-Key"] for c in again.calls if c[1].endswith("/v2/posts"))
    assert new_key != old_key


def test_a_part_that_cannot_be_cancelled_is_reported(tmp_path, monkeypatch, no_sleep):
    a, b = _ready(_video(tmp_path, 1)), _ready(_video(tmp_path, 2))
    bad = _answers(2)
    bad[-1] = ("POST", "/v2/posts", Resp({"error": {"message": "nope"}}, 400))
    fake = FakeZ(_answers(1) + bad + [("DELETE", "/v2/posts/post1",
                                       Resp({"error": {"message": "already published"}}, 400))])
    monkeypatch.setattr(Z, "http", lambda: fake)
    out = Z.schedule_all(_settings(), [a, b], datetime(2026, 12, 16, 12, 0, tzinfo=WAT), timedelta(hours=2))
    assert out[0]["status"] == "scheduled" and "already published" in out[0]["cancel_error"]


def test_the_schedule_command_cancels_a_day(tmp_path, monkeypatch, capsys, no_sleep):
    a, b = _ready(_video(tmp_path, 1)), _ready(_video(tmp_path, 2))
    monkeypatch.setenv("ZERNIO_API_KEY", "zk")
    monkeypatch.setenv("ZERNIO_ACCOUNT_ID", "acc1")
    fake = FakeZ(_answers(1) + _answers(2) + [("DELETE", "/v2/posts/post1", Resp({"id": "post1"})),
                                              ("DELETE", "/v2/posts/post2", Resp({"id": "post2"}))])
    monkeypatch.setattr(Z, "http", lambda: fake)
    assert cli.main(["schedule", str(a), str(b), "--start", "2026-12-16T12:00+01:00"]) == 0
    assert cli.main(["schedule", str(a), str(b), "--cancel"]) == 0
    assert [json.loads((f / "metadata.json").read_text())["zernio"]["status"] for f in (a, b)] == ["cancelled"] * 2
    assert "cancelled" in capsys.readouterr().out


def test_the_schedule_command_refuses_a_day_that_fails_the_check(tmp_path, monkeypatch, capsys):
    a, b = _ready(_video(tmp_path, 1)), _ready(_video(tmp_path, 2), seconds=130)
    monkeypatch.setenv("ZERNIO_API_KEY", "zk")
    monkeypatch.setattr(Z, "http", lambda: FakeZ([]))
    assert cli.main(["schedule", str(a), str(b), "--start", "2026-12-16T12:00+01:00"]) == 1
    out = capsys.readouterr()
    assert "130" in out.out + out.err and "Nothing was scheduled" in out.out + out.err
