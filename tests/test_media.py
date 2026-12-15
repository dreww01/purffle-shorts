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
