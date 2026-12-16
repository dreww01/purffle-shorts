"""Story series layout: a 3:2 picture over a blurred copy of itself, a title card and a Part label."""
import json

from PIL import Image

from purffle_shorts import layouts, overlays, render
from purffle_shorts import media as M
from purffle_shorts.config import Settings
from purffle_shorts.layouts import LAYOUTS, SeriesPlan, get_layout
from purffle_shorts.media import MediaItem
from purffle_shorts.script import Script, load_script

from .conftest import needs_ffmpeg


def _script(**kw):
    d = {"topic": "t", "title": "T", "hook_text": "h", "description": "d",
         "scenes": [{"narration": "n", "search_query": "q", "image_prompt": "p"}], **kw}
    return Script.from_dict(d)


def test_script_keeps_series_title_and_part():
    s = _script(series_title="The Last Pharmacy", part=3)
    assert (s.series_title, s.part) == ("The Last Pharmacy", 3)
    assert _script().series_title == ""


def test_layout_is_a_switch_in_the_env(monkeypatch, caplog):
    assert Settings.from_env().layout == "full"
    monkeypatch.setenv("LAYOUT", "Series")
    assert Settings.from_env().layout == "series"
    assert get_layout("nope") is LAYOUTS["full"] and "Unknown LAYOUT" in caplog.text


def test_full_layout_ignores_series_scripts():
    base = Settings()
    assert get_layout("full").settings_for(base, _script(series_title="The Last Pharmacy", part=3)) is base


def test_series_layout_settings():
    series = get_layout("series")
    s = series.settings_for(Settings(), _script(series_title="The Last Pharmacy", part=3))
    assert (s.series_title, s.series_part) == ("The Last Pharmacy", 3)
    assert s.caption_y > 0 and not s.hook_overlay
    s = series.settings_for(Settings(), _script())  # no series fields: the title, no Part label
    assert (s.series_title, s.series_part) == ("T", 0)


def test_label_card_is_white_rounded_and_wraps(tmp_path):
    short = overlays.series_label_png(Settings(), "Part 3", tmp_path / "a.png", size_ratio=0.07)
    long = overlays.series_label_png(Settings(), "The Last Pharmacy: Day 1 After The Fall Of Everything",
                                     tmp_path / "b.png", size_ratio=0.07)
    a, b = Image.open(short), Image.open(long)
    assert a.mode == "RGBA" and a.getpixel((0, 0))[3] == 0          # rounded corner is see-through
    assert a.getpixel((a.width // 2, 4))[:3] == (255, 255, 255)     # white box
    assert b.height > a.height * 1.6 and b.width <= Settings().width  # long titles wrap, never wider than the frame


def test_series_pictures_are_landscape(monkeypatch, tmp_path):
    sizes = []

    def fake(prompt, dest, key, model, orientation="portrait", *rest):
        sizes.append(orientation)
        dest.write_bytes(b"x")
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    v = M.Visuals(Settings(visual_sources=["openai-images"], image_api_key="k", layout="series"))
    v.for_scene(0, "q", "p", "n", 3.0, tmp_path)
    assert sizes == ["landscape"]


def _graph(monkeypatch, tmp_path, assets):
    runs = []
    monkeypatch.setattr(render.ffmpeg, "run", lambda args, label="": runs.append(args))
    img = tmp_path / "a.png"
    img.write_bytes(b"x")
    render.prepare_segment(MediaItem("openai-images", "1", "image", "", path=img), 3.0, 0,
                           Settings(layout="series", series_title="S", series_part=1), tmp_path,
                           (assets, SeriesPlan(200, 450, 1200, 1400, [])))
    args = runs[0]
    return args, args[args.index("-filter_complex") + 1]


def test_series_segment_blurs_the_background_and_places_the_cards(monkeypatch, tmp_path):
    cards = (tmp_path / "title.png", tmp_path / "part.png", None)
    args, graph = _graph(monkeypatch, tmp_path, cards)
    assert "gblur" in graph and graph.count("overlay") == 3
    assert "overlay=0:450" in graph and "overlay=(W-w)/2:200" in graph and "overlay=(W-w)/2:1200" in graph
    assert "s=1080x720" in graph and str(cards[0]) in args and str(cards[1]) in args


def test_series_segment_without_a_part_has_no_label(monkeypatch, tmp_path):
    args, graph = _graph(monkeypatch, tmp_path, (tmp_path / "title.png", None, None))
    assert graph.count("overlay") == 2 and "[3:v]" not in graph


def test_loaded_script_files_keep_series_title_and_part(tmp_path):
    import json

    from purffle_shorts.script import load_script
    f = tmp_path / "part3.json"
    f.write_text(json.dumps({"title": "T", "series_title": "  The Last Pharmacy ", "part": "3",
                             "scenes": [{"narration": "n"}]}))
    s = load_script(f, Settings())
    assert (s.series_title, s.part) == ("The Last Pharmacy", 3)
    f.write_text(json.dumps({"title": "T", "part": "x", "scenes": [{"narration": "n"}]}))
    assert load_script(f, Settings()).part == 0


LONG = "Trapped In A Hospital Morgue When The Dead Woke Up"


def test_title_card_shrinks_to_two_lines(tmp_path):
    s = Settings()
    one = Image.open(overlays.series_label_png(s, "Short", tmp_path / "a.png", size_ratio=0.064, max_lines=2))
    two = Image.open(overlays.series_label_png(s, LONG, tmp_path / "b.png", size_ratio=0.064, max_lines=2))
    assert two.height <= one.height * 2 + 2   # never a third line


def _stacked(boxes):
    return all(a[2] <= b[1] for a, b in zip(boxes, boxes[1:]))


def test_series_plan_stacks_without_overlap_and_never_stops():
    from purffle_shorts.layouts import SeriesLayout
    for title in ("Short", LONG, " ".join(["Endless"] * 40)):  # the last is far too long: cut, not an error
        plan = SeriesLayout().plan(Settings(layout="series", series_title=title, series_part=12))
        assert [b[0] for b in plan.boxes] == ["watermark", "title", "picture", "part", "captions"]
        assert _stacked(plan.boxes) and plan.boxes[-1][2] <= Settings().height * 0.84


def test_captions_follow_the_measured_layout():
    s = get_layout("series").settings_for(Settings(), _script(series_title="S", part=2))
    caps = get_layout("series").plan(s).boxes[-1]
    assert abs(overlays.caption_center(s) * s.height - (caps[1] + caps[2]) / 2) <= 1
    assert overlays.caption_center(Settings(caption_position="lower")) == 0.68


def test_series_layout_has_no_end_banner():
    s = get_layout("series").settings_for(Settings(), _script(series_title="S", part=2))
    assert s.end_cta == ""


def test_captions_are_a_switch_in_the_env(monkeypatch):
    assert Settings.from_env().captions
    monkeypatch.setenv("CAPTIONS", "off")
    assert not Settings.from_env().captions


def test_captions_off_draws_no_captions(tmp_path):
    from purffle_shorts.timing import Chunk, Word
    chunks = [Chunk([Word("the", 0.0, 0.4), Word("dead", 0.4, 0.9)], 0.0, 0.9)]
    (tmp_path / "on").mkdir(), (tmp_path / "off").mkdir()  # the pipeline makes its work folder first
    on = overlays.build_overlays(Settings(), chunks, 1.0, "", tmp_path / "on")
    off = overlays.build_overlays(Settings(captions=False), chunks, 1.0, "", tmp_path / "off")
    assert on.captions is not None and off.captions is None


def test_series_plan_saves_no_room_for_captions_when_they_are_off():
    from purffle_shorts.layouts import SeriesLayout
    plan = SeriesLayout().plan(Settings(layout="series", series_title="S", series_part=4, captions=False))
    assert [b[0] for b in plan.boxes] == ["watermark", "title", "picture", "part"]


def _sticker(path, size=(900, 300)):
    Image.new("RGBA", size, (200, 30, 30, 255)).save(path)
    return str(path)


def test_watermark_image_is_a_switch_in_the_env(monkeypatch):
    assert Settings.from_env().watermark_image == ""
    monkeypatch.setenv("WATERMARK_IMAGE", "media/brand/sticker.png")
    assert Settings.from_env().watermark_image == "media/brand/sticker.png"


def test_watermark_sticker_replaces_the_text(tmp_path):
    s = Settings(watermark_image=_sticker(tmp_path / "sticker.png"))
    plan = overlays.build_overlays(s, [], 1.0, "", tmp_path)
    png, y = plan.watermark
    assert Image.open(png).size == (overlays.sticker_width(s), overlays.sticker_width(s) // 3)
    assert y == int(s.height * 0.045)


def test_missing_watermark_sticker_falls_back_to_the_text(tmp_path, caplog):
    s = Settings(watermark="it gets worse", watermark_image=str(tmp_path / "nope.png"))
    plan = overlays.build_overlays(s, [], 1.0, "", tmp_path)
    assert plan.watermark is not None and "WATERMARK_IMAGE" in caplog.text
    assert Image.open(plan.watermark[0]).width < overlays.sticker_width(s)


def _story(tmp_path, sticker_size=(900, 300), title=LONG, **kw):
    s = Settings(layout="series", captions=False, watermark_image=_sticker(tmp_path / "st.png", sticker_size),
                 **kw)
    return get_layout("series").settings_for(s, _script(series_title=title, part=4))


def test_everything_sits_inside_tiktoks_safe_zone_and_is_centred(tmp_path):
    from purffle_shorts.layouts import SAFE_ZONE
    for title in ("Short", LONG, " ".join(["Endless"] * 40)):
        s = Settings(layout="series", captions=False, watermark_image=_sticker(tmp_path / "st.png"))
        s = get_layout("series").settings_for(s, _script(series_title=title, part=12))
        plan = get_layout("series").plan(s)
        top, _, bottom, _ = SAFE_ZONE.px(s)
        assert [b[0] for b in plan.boxes] == ["watermark", "title", "picture", "part"]
        assert _stacked(plan.boxes) and plan.boxes[0][1] >= top and plan.boxes[-1][2] <= bottom
        assert abs((plan.boxes[0][1] + plan.boxes[-1][2]) / 2 - (top + bottom) / 2) <= 1


def test_sticker_size_follows_the_title_card(tmp_path):
    from purffle_shorts.layouts import SAFE_ZONE
    layout = get_layout("series")
    widths = {}
    for title in ("Short", "Bite", LONG):
        for size in ((900, 300), (600, 600), (300, 900)):  # wide, square, tall stickers
            s = _story(tmp_path, size, title=title)
            plan = layout.plan(s)
            top, _, bottom, _ = SAFE_ZONE.px(s)
            (_, wm_top, wm_bottom), (_, t_top, t_bottom) = plan.boxes[0], plan.boxes[1]
            # balanced: never wider or taller than the title card it sits on (the 25% floor aside)
            assert plan.watermark_width <= max(plan.title_width * 0.75, s.width * 0.25) + 1
            assert wm_bottom - wm_top <= (t_bottom - t_top) * 0.6 + 1 or plan.watermark_width <= s.width * 0.25 + 1
            assert wm_top >= top and plan.boxes[-1][2] <= bottom and _stacked(plan.boxes)
            if size == (900, 300):
                widths[title] = plan.watermark_width
    assert widths[LONG] > widths["Short"]  # a bigger title card gets a bigger sticker
    assert widths["Short"] >= int(s.width * 0.25)  # short titles still get a readable one


def test_sticker_is_drawn_where_the_layout_put_it(tmp_path):
    s = _story(tmp_path)
    plan = get_layout("series").plan(s)
    drawn = overlays.build_overlays(s, [], 1.0, "", tmp_path)
    assert drawn.watermark[1] == plan.boxes[0][1]
    assert Image.open(drawn.watermark[0]).width == plan.watermark_width


def test_text_watermark_also_stays_below_tiktoks_tabs(tmp_path):
    from purffle_shorts.layouts import SAFE_ZONE
    s = get_layout("series").settings_for(Settings(layout="series", captions=False, watermark="it gets worse"),
                                          _script(series_title="S", part=4))
    drawn = overlays.build_overlays(s, [], 1.0, "", tmp_path)
    assert drawn.watermark[1] >= SAFE_ZONE.px(s)[0]


def _red_box(path):
    """Bounding box of the red pixels (the see-through test sticker) in a rendered frame."""
    im = Image.open(path).convert("RGB")
    px = [(x, y) for y in range(0, im.height, 2) for x in range(0, im.width, 2)
          if (lambda p: p[0] > 90 and p[0] > 2.5 * max(p[1], p[2], 1))(im.getpixel((x, y)))]
    xs, ys = [p[0] for p in px], [p[1] for p in px]
    return min(xs), min(ys), max(xs), max(ys)


def test_tiny_mark_stays_put_within_a_scene_switches_corners_between_scenes_and_avoids_buttons(tmp_path):
    import subprocess

    from purffle_shorts.layouts import SAFE_ZONE, picture_height
    s = _story(tmp_path, watermark="none")  # sticker as the only red thing: no text watermark
    layout = get_layout("series")
    assets = layout.prepare(s, tmp_path)
    plan = assets[1]
    img = tmp_path / "scene.png"
    Image.new("RGB", (1536, 1024), (20, 20, 20)).save(img)
    _, right, _, left = SAFE_ZONE.px(s)
    pic_top, pic_bottom = plan.picture_y, plan.picture_y + picture_height(s)
    boxes = []
    for idx, scene in ((0, 0), (1, 0), (2, 1)):  # two shots of scene 1, then scene 2
        out = tmp_path / f"seg{idx}.mp4"
        layout.segment(img, 2, s, assets, out, ["-c:v", "libx264", "-pix_fmt", "yuv420p"], "", idx, scene)
        frame = tmp_path / f"f{idx}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-frames:v", "1", str(frame)], check=True)
        boxes.append(_red_box(frame))
    (x0, y0, x1, y1), same, (u0, v0, u1, v1) = boxes
    assert pic_top < y0 and y1 < pic_bottom and pic_top < v0 and v1 < pic_bottom  # on the picture
    assert x0 > s.width / 2 and x1 <= s.width - right  # scene 1: lower right, left of the buttons
    assert same == boxes[0]                             # still there on the scene's second shot: no jump
    assert u1 < s.width / 2 and u0 >= left             # scene 2: lower left
    assert x1 - x0 < s.width * 0.2                      # tiny


def test_shots_are_numbered_by_scene():
    assert render.scene_numbers(4, [True, False, True]) == [0, 0, 1, 1]  # joins: same scene as the next shot
    assert render.scene_numbers(3, None) == [0, 1, 2]


def test_story_picks_its_sticker_by_name(tmp_path, monkeypatch, caplog):
    import json

    from purffle_shorts.script import load_script
    (tmp_path / "brand").mkdir()
    forest = _sticker(tmp_path / "brand" / "sticker-forest.png")
    f = tmp_path / "part1.json"
    f.write_text(json.dumps({"title": "T", "series_title": "S", "part": 1, "sticker": " forest ",
                             "scenes": [{"narration": "n"}]}))
    base = Settings(layout="series", media_dir=str(tmp_path), watermark_image="env.png")
    script = load_script(f, base)
    assert script.sticker == "forest"
    assert get_layout("series").settings_for(base, script).watermark_image == forest
    script = _script(series_title="S", part=1, sticker="nope")  # missing: logged, the .env sticker stays
    assert get_layout("series").settings_for(base, script).watermark_image == "env.png"
    assert "sticker" in caplog.text


def test_a_script_file_keeps_its_reference_pictures(settings, tmp_path):
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": [
        {"narration": "First scene words here.", "refs": ["media/refs/a.png", "media/refs/b.png"]},
        {"narration": "Second scene words here."}]}))
    assert [sc.refs for sc in load_script(f, settings).scenes] == [["media/refs/a.png", "media/refs/b.png"], []]


def _band_frame(tmp_path, size, top=(220, 30, 30), rest=(30, 60, 220), sides=None):
    """Render one series scene of a picture whose top fifth is ``top`` (where a head would be) and return
    the picture band of its first frame."""
    from PIL import Image as PImage
    s = Settings(layout="series", series_title="S", series_part=0, resolution=(360, 640), fps=12)
    img = tmp_path / f"pic{size[0]}x{size[1]}.png"
    pic = PImage.new("RGB", size, rest)
    pic.paste(top, (0, 0, size[0], size[1] // 5))
    if sides:  # thin strips at the far left and right, which only a crop removes
        strip = size[0] // 25
        pic.paste(sides, (0, 0, strip, size[1]))
        pic.paste(sides, (size[0] - strip, 0, size[0], size[1]))
    pic.save(img)
    title = tmp_path / "title.png"
    PImage.new("RGBA", (10, 10), (0, 0, 0, 0)).save(title)
    plan = SeriesPlan(20, 200, 500, 560, [])
    out = render.prepare_segment(MediaItem("openai-images", "1", "image", "", path=img), 1.0, 0, s, tmp_path,
                                 ((title, None, None), plan))
    frame = tmp_path / f"frame{size[0]}.png"
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-frames:v", "1", str(frame)], check=True)
    ph = layouts.picture_height(s)
    return PImage.open(frame).convert("RGB").crop((0, 200, 360, 200 + ph))


def _reddish(px):
    return px[0] > 120 and px[2] < 110


@needs_ffmpeg
def test_a_tall_picture_is_shown_whole_so_no_head_is_cut_off(tmp_path):
    band = _band_frame(tmp_path, (1024, 1536))
    w, h = band.size
    assert _reddish(band.getpixel((w // 2, int(h * 0.08))))  # the top of the picture is still on screen


@needs_ffmpeg
def test_a_wide_picture_still_fills_the_band_edge_to_edge(tmp_path):
    band = _band_frame(tmp_path, (1536, 1024), top=(30, 60, 220))
    w, h = band.size
    for x in (2, w - 3):  # no blurred side bars: the picture itself reaches both edges
        r, g, b = band.getpixel((x, h // 2))
        assert b > 150 and r < 90, (x, (r, g, b))


@needs_ffmpeg
def test_a_wider_than_band_picture_is_cropped_at_the_sides_as_before(tmp_path):
    band = _band_frame(tmp_path, (1672, 941), top=(30, 60, 220), sides=(30, 220, 30))
    w, h = band.size
    for x in (2, w - 3):  # the green strips at the picture's far edges are cropped away, as before
        r, g, b = band.getpixel((x, h // 2))
        assert b > 150 and g < 120, (x, (r, g, b))
