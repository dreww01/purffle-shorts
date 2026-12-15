import pytest

from purffle_shorts import media as M
from purffle_shorts.config import Settings


class R:
    def __init__(self, data, status=200):
        self.status_code, self._d, self.text = status, data, ""

    def json(self):
        return self._d


class S:
    def __init__(self, data):
        self.data, self.params = data, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.params.append(params)
        return R(self.data)


def test_pexels_file_choice_prefers_1080_not_4k():
    files = [
        {"link": "u4k", "width": 2160, "height": 3840, "file_type": "video/mp4"},
        {"link": "u1080", "width": 1080, "height": 1920, "file_type": "video/mp4"},
        {"link": "u720", "width": 720, "height": 1280, "file_type": "video/mp4"},
        {"link": "", "width": 1080, "height": 1920},
        {"link": "hls", "width": None, "height": None},
    ]
    assert M._pexels_pick_file(files, prefer_4k=False)["link"] == "u1080"
    assert M._pexels_pick_file(files, prefer_4k=True)["link"] == "u4k"
    assert M._pexels_pick_file(files[2:3], False)["link"] == "u720"


def test_pexels_videos_parse(monkeypatch):
    data = {"videos": [{"id": 7, "duration": 12, "user": {"name": "Ann"},
                        "video_files": [{"link": "a", "width": 1080, "height": 1920, "file_type": "video/mp4"}]}]}
    sess = S(data)
    monkeypatch.setattr(M, "http", lambda: sess)
    items = M.pexels_videos("octopus", "key")
    assert items[0].key == "pexels:7" and items[0].portrait and items[0].duration == 12
    assert sess.params[0]["orientation"] == "portrait"


def test_pixabay_prefers_medium(monkeypatch):
    data = {"hits": [{"id": 3, "duration": 9, "user": "bob", "videos": {
        "large": {"url": "L", "width": 3840, "height": 2160},
        "medium": {"url": "Md", "width": 1920, "height": 1080},
        "small": {"url": "", "width": 0, "height": 0}}}]}
    monkeypatch.setattr(M, "http", lambda: S(data))
    assert M.pixabay_videos("x", "k")[0].url == "Md"
    assert M.pixabay_videos("x", "k", prefer_4k=True)[0].url == "L"


def test_claim_skips_used_media():
    v = M.Visuals(Settings(), used_keys={"pexels:1"})
    a = M.MediaItem("pexels", "1", "video", width=1080, height=1920, duration=10)
    b = M.MediaItem("pexels", "2", "video", width=1920, height=1080, duration=10)
    assert v._claim([a, b], 5).key == "pexels:2"
    assert v._claim([a, b], 5) is None


def test_simplify_query():
    assert M.simplify_query("The octopus in the deep ocean") == "octopus deep"


def test_no_footage_falls_back_to_generated(tmp_path):
    v = M.Visuals(Settings(visual_sources=["local"], media_dir=str(tmp_path / "none")))
    item = v.for_scene(0, "octopus", "octopus", "sea", 3.0, tmp_path)
    assert item.kind == "generated"


def test_pollinations_payment_required_stops_asking(monkeypatch, tmp_path, caplog):
    calls = []

    def refuse(prompt, dest, width, height, key=""):
        calls.append(key)
        raise M.PermanentError("download https://image.pollinations.ai/...: HTTP 402 — {}")
    monkeypatch.setattr(M, "pollinations_image", refuse)
    v = M.Visuals(Settings(visual_sources=["pollinations"], pollinations_api_key="pk_x"))
    items = [v.for_scene(i, "cat", "a cat", "cats", 3.0, tmp_path) for i in range(4)]
    assert calls == ["pk_x"] and all(i.kind == "generated" for i in items)
    assert "POLLINATIONS_API_KEY" in caplog.text and caplog.text.count("refused") == 1


def test_pexels_items_carry_description_and_rank(monkeypatch):
    data = {"videos": [
        {"id": 1, "duration": 9, "url": "https://www.pexels.com/video/city-traffic-at-night-111/",
         "video_files": [{"link": "a", "width": 1080, "height": 1920, "file_type": "video/mp4"}]},
        {"id": 2, "duration": 9, "url": "https://www.pexels.com/video/an-octopus-swimming-in-the-sea-222/",
         "video_files": [{"link": "b", "width": 1080, "height": 1920, "file_type": "video/mp4"}]}]}
    monkeypatch.setattr(M, "http", lambda: S(data))
    a, b = M.pexels_videos("octopus", "key")
    assert (a.rank, b.rank) == (0, 1)
    assert b.text == "an octopus swimming in the sea"


def test_relevance_matches_word_forms():
    item = M.MediaItem("pexels", "1", "video", text="octopuses swimming near a coral reef")
    assert M.relevance(item, "octopus swims") == 1.0
    assert M.relevance(item, "octopus city") == 0.5
    assert M.relevance(M.MediaItem("local", "x", "video"), "anything") == 0.5  # no description: neutral


def test_claim_prefers_the_clip_that_shows_the_scene(monkeypatch):
    monkeypatch.setattr(M.random, "uniform", lambda a, b: 0.0)
    v = M.Visuals(Settings())
    # The search engine ranked an unrelated clip first; the matching one should still win.
    off = M.MediaItem("pexels", "1", "video", width=1080, height=1920, duration=10, rank=0,
                      text="woman walking in a park")
    on = M.MediaItem("pexels", "2", "video", width=1080, height=1920, duration=10, rank=3,
                     text="octopus camouflage on coral reef")
    assert v._claim([off, on], 5, "octopus camouflage").key == "pexels:2"
    # With equal descriptions the search ranking decides.
    first = M.MediaItem("pexels", "3", "video", width=1080, height=1920, duration=10, rank=0, text="ocean waves")
    later = M.MediaItem("pexels", "4", "video", width=1080, height=1920, duration=10, rank=9, text="ocean waves")
    assert v._claim([later, first], 5, "ocean waves").key == "pexels:3"


class P:
    """Records one images POST and answers with a base64 picture."""

    def __init__(self):
        self.calls = []

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append((url, json, headers))
        return R({"data": [{"b64_json": "aGVsbG8="}]})


def test_openai_image_goes_to_the_configured_base_url(monkeypatch, tmp_path):
    sess = P()
    monkeypatch.setattr(M, "http", lambda: sess)
    dest = M.openai_image("a trench", tmp_path / "a.png", "k1", "gemini-3.1-flash-image",
                          base_url="https://proxy.example/v1/")
    url, body, headers = sess.calls[0]
    assert url == "https://proxy.example/v1/images/generations"
    assert body["model"] == "gemini-3.1-flash-image" and headers["Authorization"] == "Bearer k1"
    assert dest.read_bytes() == b"hello"


def test_image_settings_default_to_openai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    s = Settings.from_env()
    assert s.image_base_url == "https://api.openai.com/v1" and s.image_api_key == "sk-openai"
    monkeypatch.setenv("IMAGE_BASE_URL", "https://proxy.example/v1")
    monkeypatch.setenv("IMAGE_API_KEY", "k-proxy")
    s = Settings.from_env()
    assert s.image_base_url == "https://proxy.example/v1" and s.image_api_key == "k-proxy"


def test_ai_images_use_the_image_key_without_an_openai_key(monkeypatch, tmp_path):
    sess = P()
    monkeypatch.setattr(M, "http", lambda: sess)
    v = M.Visuals(Settings(visual_sources=["openai-images"], image_api_key="k-proxy",
                           image_base_url="https://proxy.example/v1", image_model="gemini-3.1-flash-image"))
    item = v.for_scene(0, "trench", "a trench", "war", 3.0, tmp_path)
    assert item.kind == "image" and sess.calls[0][0] == "https://proxy.example/v1/images/generations"
    assert sess.calls[0][2]["Authorization"] == "Bearer k-proxy"


def test_image_quality_is_configurable(monkeypatch, tmp_path):
    sess = P()
    monkeypatch.setattr(M, "http", lambda: sess)
    M.openai_image("a trench", tmp_path / "a.png", "k", "gpt-image-2", quality="high")
    assert sess.calls[0][1]["quality"] == "high"
    assert Settings.from_env().image_quality == "medium"
    monkeypatch.setenv("IMAGE_QUALITY", "high")
    assert Settings.from_env().image_quality == "high"


def test_ken_burns_is_a_gentle_centred_zoom_in(monkeypatch, tmp_path):
    from purffle_shorts import render
    from purffle_shorts.media import MediaItem
    filters = []
    monkeypatch.setattr(render.ffmpeg, "run", lambda args, label="": filters.append(args[args.index("-vf") + 1]))
    img = tmp_path / "a.png"
    img.write_bytes(b"x")
    for i in range(12):  # the old motion was picked at random, so try many times
        render.prepare_segment(MediaItem("openai-images", str(i), "image", "", path=img), 3.0, i, Settings(), tmp_path)
    assert all("1.08" in f and "1.16" not in f and "x='iw/2-(iw/zoom/2)'" in f for f in filters)


class Flaky:
    """Answers the images POST with the given status codes first, then a picture."""

    def __init__(self, *codes):
        self.codes, self.calls = list(codes), 0

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls += 1
        if self.codes:
            return R({"error": {"message": "busy"}}, status=self.codes.pop(0))
        return R({"data": [{"b64_json": "aGVsbG8="}]})


def _no_sleep(monkeypatch):
    waits = []
    monkeypatch.setattr("purffle_shorts.utils.time.sleep", waits.append)
    monkeypatch.setattr("purffle_shorts.utils.random.uniform", lambda a, b: 0)
    return waits


def test_a_rate_limited_picture_backs_off_and_retries_up_to_the_setting(monkeypatch, tmp_path):
    waits = _no_sleep(monkeypatch)
    sess = Flaky(429, 503, 429, 500)
    monkeypatch.setattr(M, "http", lambda: sess)
    v = M.Visuals(Settings(visual_sources=["openai-images"], image_api_key="k", image_retries=5,
                           image_retry_seconds=30))
    item = v.for_scene(0, "ward", "a ward", "zombies", 3.0, tmp_path)
    assert item.kind == "image" and sess.calls == 5
    assert waits == [30, 60, 120, 240]


def test_picture_retries_stop_at_the_setting_and_a_refusal_is_never_retried(monkeypatch, tmp_path):
    _no_sleep(monkeypatch)
    sess = Flaky(429, 429, 429, 429, 429, 429)
    monkeypatch.setattr(M, "http", lambda: sess)
    s = Settings(visual_sources=["openai-images"], image_api_key="k", image_retries=5)
    assert M.Visuals(s).for_scene(0, "ward", "a ward", "zombies", 3.0, tmp_path).kind == "generated"
    assert sess.calls == 5
    refused = Flaky(400)
    monkeypatch.setattr(M, "http", lambda: refused)
    M.Visuals(s).for_scene(0, "ward", "a ward", "zombies", 3.0, tmp_path)
    assert refused.calls == 1


def test_picture_retry_settings_come_from_env_and_keep_the_old_defaults(monkeypatch):
    s = Settings.from_env()
    assert (s.image_retries, s.image_retry_seconds, s.require_pictures) == (2, 2.0, False)
    monkeypatch.setenv("IMAGE_RETRIES", "5")
    monkeypatch.setenv("IMAGE_RETRY_SECONDS", "30")
    monkeypatch.setenv("REQUIRE_PICTURES", "true")
    s = Settings.from_env()
    assert (s.image_retries, s.image_retry_seconds, s.require_pictures) == (5, 30.0, True)


def test_require_pictures_fails_the_render_and_names_the_scenes_without_a_picture(monkeypatch, tmp_path):
    _no_sleep(monkeypatch)

    class Some:
        def post(self, url, json=None, timeout=None, headers=None):
            if "scene two" in json["prompt"]:
                return R({"error": {"message": "busy"}}, status=503)
            return R({"data": [{"b64_json": "aGVsbG8="}]})

    monkeypatch.setattr(M, "http", lambda: Some())
    jobs = [("a", "scene one", 3.0), ("b", "scene two", 3.0), ("c", "scene three", 3.0)]
    s = Settings(visual_sources=["openai-images"], image_api_key="k", require_pictures=True)
    with pytest.raises(M.MissingPictures, match=r"scene 2\b"):
        M.Visuals(s).for_scenes(jobs, "zombies", tmp_path)
    s.require_pictures = False
    items = M.Visuals(s).for_scenes(jobs, "zombies", tmp_path)
    assert [i.kind for i in items] == ["image", "generated", "image"]


class PE:
    """Records every images POST (JSON or multipart) and answers with a base64 picture."""

    def __init__(self):
        self.calls = []

    def post(self, url, **kw):
        files = [(name, f[0], f[1].read()) for name, f in kw.get("files") or []]
        self.calls.append((url, kw.get("json"), kw.get("data"), files))
        return R({"data": [{"b64_json": "aGVsbG8="}]})


def test_reference_pictures_go_to_the_edits_endpoint(monkeypatch, tmp_path):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    a, b = tmp_path / "danny.png", tmp_path / "bag.png"
    a.write_bytes(b"A")
    b.write_bytes(b"B")
    dest = M.openai_image("danny at the desk", tmp_path / "s.png", "k", "gpt-image-2", "landscape",
                          "https://proxy.example/v1", "high", refs=[a, b])
    url, body, data, files = sess.calls[0]
    assert url == "https://proxy.example/v1/images/edits" and body is None
    assert data["model"] == "gpt-image-2" and data["prompt"] == "danny at the desk"
    assert data["size"] == "1536x1024" and data["quality"] == "high"
    assert [(n, c) for n, _, c in files] == [("image[]", b"A"), ("image[]", b"B")]
    assert dest.read_bytes() == b"hello"


def test_scenes_send_their_reference_pictures(monkeypatch, tmp_path):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    ref = tmp_path / "lou.png"
    ref.write_bytes(b"L")
    v = M.Visuals(Settings(visual_sources=["openai-images"], image_api_key="k", image_base_url="https://p/v1",
                           image_model="gpt-image-2"))
    items = v.for_scenes([("q", "lou at his desk", 3.0, [str(ref)]), ("q", "a street", 3.0, [])], "t", tmp_path)
    assert all(i.kind == "image" for i in items)
    urls = sorted(c[0] for c in sess.calls)
    assert urls == ["https://p/v1/images/edits", "https://p/v1/images/generations"]


def test_a_missing_reference_picture_leaves_the_scene_without_a_picture(monkeypatch, tmp_path):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    s = Settings(visual_sources=["openai-images"], image_api_key="k", require_pictures=True)
    with pytest.raises(M.MissingPictures):
        M.Visuals(s).for_scenes([("q", "p", 3.0, [str(tmp_path / "nope.png")])], "t", tmp_path)
    assert sess.calls == []


class BusyThenOk(PE):
    """Answers with the given status codes first, then a picture."""

    def __init__(self, *codes):
        super().__init__()
        self.codes = list(codes)

    def post(self, url, **kw):
        if self.codes:
            files = [(name, f[0], f[1].read()) for name, f in kw.get("files") or []]
            self.calls.append((url, kw.get("json"), kw.get("data"), files))
            return R({}, status=self.codes.pop(0))
        return super().post(url, **kw)


def _refs(tmp_path):
    a = tmp_path / "danny.png"
    a.write_bytes(b"A")
    return [a]


def test_a_busy_edit_is_asked_again_with_the_same_pictures(monkeypatch, tmp_path):
    sess = BusyThenOk(503, 429)
    monkeypatch.setattr(M, "http", lambda: sess)
    monkeypatch.setattr("purffle_shorts.utils.time.sleep", lambda s: None)
    M.openai_image("p", tmp_path / "s.png", "k", "gpt-image-2", attempts=3, base_delay=0, refs=_refs(tmp_path))
    assert len(sess.calls) == 3
    assert all(files == [("image[]", "danny.png", b"A")] for _, _, _, files in sess.calls)  # never sent empty


def test_a_refused_edit_is_not_asked_again(monkeypatch, tmp_path):
    sess = BusyThenOk(400)
    monkeypatch.setattr(M, "http", lambda: sess)
    with pytest.raises(M.PermanentError):
        M.openai_image("p", tmp_path / "s.png", "k", "gpt-image-2", attempts=3, base_delay=0,
                       refs=_refs(tmp_path))
    assert len(sess.calls) == 1 and not (tmp_path / "s.png").exists()


def test_an_empty_reference_list_draws_from_words(monkeypatch, tmp_path):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    M.openai_image("p", tmp_path / "s.png", "k", "gpt-image-2", refs=[])
    assert sess.calls[0][0].endswith("/images/generations") and sess.calls[0][1]["prompt"] == "p"


def test_an_edit_answered_with_a_link_is_downloaded(monkeypatch, tmp_path):
    class Linked(PE):
        def post(self, url, **kw):
            super().post(url, **kw)
            return R({"data": [{"url": "https://cdn.example/x.png"}]})
    got = []
    monkeypatch.setattr(M, "http", lambda: Linked())
    monkeypatch.setattr(M, "download", lambda url, dest, **k: got.append(url) or dest)
    M.openai_image("p", tmp_path / "s.png", "k", "gpt-image-2", refs=_refs(tmp_path))
    assert got == ["https://cdn.example/x.png"]


def test_a_failed_reference_scene_does_not_stop_the_other_scenes(monkeypatch, tmp_path):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    ok = _refs(tmp_path)[0]
    s = Settings(visual_sources=["openai-images"], image_api_key="k", require_pictures=False)
    items = M.Visuals(s).for_scenes([("q", "a", 3.0, [str(tmp_path / "gone.png")]), ("q", "b", 3.0, [str(ok)])],
                                    "t", tmp_path)
    assert [i.kind for i in items] == ["generated", "image"]  # REQUIRE_PICTURES off: only that scene falls back


def test_a_scene_can_keep_an_earlier_picture(monkeypatch, tmp_path):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    old = tmp_path / "old.png"
    old.write_bytes(b"KEEP")
    out = tmp_path / "media"
    v = M.Visuals(Settings(visual_sources=["openai-images"], image_api_key="k", image_base_url="https://p/v1"))
    items = v.for_scenes([("q", "a", 3.0, [], str(old)), ("q", "b", 3.0, [], "")], "t", out)
    assert [i.kind for i in items] == ["image", "image"]
    assert items[0].path.parent == out and items[0].path.read_bytes() == b"KEEP"  # a copy in this video's folder
    assert len(sess.calls) == 1 and sess.calls[0][1]["prompt"].startswith("b")  # only the other scene is drawn


def test_a_kept_picture_that_is_gone_is_drawn_again(monkeypatch, tmp_path, caplog):
    sess = PE()
    monkeypatch.setattr(M, "http", lambda: sess)
    v = M.Visuals(Settings(visual_sources=["openai-images"], image_api_key="k", image_base_url="https://p/v1"))
    with caplog.at_level("WARNING"):
        [item] = v.for_scenes([("q", "a", 3.0, [], str(tmp_path / "gone.png"))], "t", tmp_path / "media")
    assert item.kind == "image" and len(sess.calls) == 1 and "gone.png" in caplog.text


def _peak_pictures_at_once(monkeypatch, tmp_path, settings, scenes=12):
    import threading
    import time
    lock, now, peak = threading.Lock(), [0], [0]

    def slow(self, i, *a, **k):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.05)
        with lock:
            now[0] -= 1
        return M.MediaItem("openai-images", f"p{i}", "image", path=tmp_path / f"{i}.png")
    monkeypatch.setattr(M.Visuals, "for_scene", slow)
    M.Visuals(settings).for_scenes([("q", "p", 3.0)] * scenes, "t", tmp_path)
    return peak[0]


def test_ai_pictures_are_drawn_two_at_a_time_unless_image_workers_says_more(monkeypatch, tmp_path):
    ai = Settings(visual_sources=["openai-images"], image_api_key="k")
    assert _peak_pictures_at_once(monkeypatch, tmp_path, ai) == 2
    assert _peak_pictures_at_once(monkeypatch, tmp_path, ai.with_overrides(image_workers=6)) == 6


def test_stock_footage_is_still_fetched_six_at_a_time(monkeypatch, tmp_path):
    stock = Settings(visual_sources=["pexels"], image_workers=1)
    assert _peak_pictures_at_once(monkeypatch, tmp_path, stock) == 6


def test_image_workers_comes_from_env_and_is_at_least_one(monkeypatch):
    assert Settings.from_env().image_workers == 2
    monkeypatch.setenv("IMAGE_WORKERS", "6")
    assert Settings.from_env().image_workers == 6
    monkeypatch.setenv("IMAGE_WORKERS", "0")
    assert Settings.from_env().image_workers == 1
