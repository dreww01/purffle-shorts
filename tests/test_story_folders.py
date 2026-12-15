"""Story parts land in one folder per story: the parts' videos on top by name, each part's files below."""

import json

import pytest

from purffle_shorts import pipeline as P
from purffle_shorts.script import Script

from .conftest import needs_ffmpeg


def _part(tmp_path, part=1, series="I Delivered The End Of The World", words="The courier rode into the city."):
    f = tmp_path / f"part{part}.json"
    f.write_text(json.dumps({"title": f"{series} (Part {part})", "series_title": series, "part": part,
                             "style": "story", "scenes": [{"narration": words}, {"narration": "Then the lift stopped."}]}))
    return f


def _studio(settings, tmp_path):
    s = settings.with_overrides(tts_engine="silent", resolution=(360, 640), fps=24, music_volume=0.0,
                                visual_sources=["local"], media_dir=str(tmp_path / "none"),
                                output_dir=str(tmp_path / "out"))
    return P.Studio(s), tmp_path / "out"


def test_story_folder_names_drop_what_a_folder_cannot_hold():
    assert P.story_folder_name("Who Opened It? / Night: 1") == "Who Opened It Night 1"
    assert P.story_folder_name("  ...  ") == "story"


def test_each_part_has_one_place_and_one_readable_name(tmp_path):
    s = Script(topic="t", title="X (Part 3)", hook_text="", description="", scenes=[], series_title="X", part=3)
    assert P.part_folder(tmp_path, s) == tmp_path / "X" / "parts" / "part-03"
    assert P.part_folder(tmp_path, s, "es") == tmp_path / "X" / "parts" / "part-03-es"
    assert P.part_link(tmp_path / "X" / "parts" / "part-03") == tmp_path / "X" / "Part 3.mp4"
    assert P.part_link(tmp_path / "X" / "parts" / "part-03-es") == tmp_path / "X" / "Part 3 (es).mp4"
    assert P.part_link(tmp_path / "20261216-000457_x") is None
    plain = Script(topic="t", title="X", hook_text="", description="", scenes=[], part=3)  # no series title: not a story
    assert P.part_folder(tmp_path, plain) is None


@needs_ffmpeg
def test_a_story_part_lands_in_its_story_folder_with_its_video_on_top(settings, tmp_path):
    studio, out = _studio(settings, tmp_path)
    r = studio.make(script_file=_part(tmp_path))
    assert r.ok, r.error
    story = out / "I Delivered The End Of The World"
    assert r.folder == story / "parts" / "part-01"
    assert {"short.mp4", "metadata.json", "captions.srt", "cover.jpg", "script.json"} <= {
        p.name for p in r.folder.iterdir()}
    assert (story / "Part 1.mp4").samefile(r.folder / "short.mp4")  # one file, two names: no extra space
    rec = studio.history.get(r.record_id)
    assert (rec["folder"], rec["video_path"]) == (str(r.folder), str(r.folder / "short.mp4"))


@needs_ffmpeg
def test_rendering_a_part_again_replaces_it(settings, tmp_path):
    studio, out = _studio(settings, tmp_path)
    first = studio.make(script_file=_part(tmp_path))
    again = studio.make(script_file=_part(tmp_path, words="A different first line, so a different video."))
    assert first.ok and again.ok, again.error
    story = out / "I Delivered The End Of The World"
    assert again.folder == story / "parts" / "part-01"
    assert [p.name for p in (story / "parts").iterdir()] == ["part-01"]
    assert (story / "Part 1.mp4").samefile(again.folder / "short.mp4")
    assert "different first line" in (again.folder / "script.json").read_text()


@needs_ffmpeg
def test_a_failed_render_keeps_the_part_that_was_there(settings, tmp_path, monkeypatch):
    studio, out = _studio(settings, tmp_path)
    good = studio.make(script_file=_part(tmp_path))
    before = (good.folder / "short.mp4").read_bytes()

    def broken(*a, **k):
        raise RuntimeError("ffmpeg broke")
    monkeypatch.setattr(P, "render_video", broken)
    bad = studio.make(script_file=_part(tmp_path, words="This one never finishes."))
    assert not bad.ok
    story = out / "I Delivered The End Of The World"
    assert bad.folder == story / "parts" / "part-01-new"  # kept to look at, like any failed video
    assert (story / "parts" / "part-01" / "short.mp4").read_bytes() == before
    assert (story / "Part 1.mp4").samefile(story / "parts" / "part-01" / "short.mp4")
    (bad.folder / "left-from-the-failed-try.png").write_bytes(b"old")
    monkeypatch.undo()
    fixed = studio.make(script_file=_part(tmp_path, words="This one does finish."))
    assert fixed.ok, fixed.error
    assert sorted(p.name for p in (story / "parts").iterdir()) == ["part-01"]  # the failed try is cleared
    assert not list(story.rglob("left-from-the-failed-try.png"))  # and none of its files reach the new part


@needs_ffmpeg
def test_parts_of_one_story_share_its_folder(settings, tmp_path):
    studio, out = _studio(settings, tmp_path)
    assert studio.make(script_file=_part(tmp_path, 1)).ok
    assert studio.make(script_file=_part(tmp_path, 2)).ok
    story = out / "I Delivered The End Of The World"
    assert sorted(p.name for p in story.iterdir()) == ["Part 1.mp4", "Part 2.mp4", "parts"]


@needs_ffmpeg
def test_a_video_that_is_not_a_story_part_keeps_its_dated_folder(settings, tmp_path):
    studio, out = _studio(settings, tmp_path)
    f = tmp_path / "one.json"
    f.write_text(json.dumps({"title": "Ten Facts", "style": "story", "scenes": [{"narration": "One fact here."}]}))
    r = studio.make(script_file=f)
    assert r.ok, r.error
    assert r.folder.parent == out.resolve() and r.folder.name.endswith("_ten-facts")


@needs_ffmpeg
def test_deleting_a_part_from_the_library_removes_its_video_on_top(settings, tmp_path):
    studio, out = _studio(settings, tmp_path)
    r = studio.make(script_file=_part(tmp_path))
    assert studio.delete(r.record_id)
    story = out / "I Delivered The End Of The World"
    assert not r.folder.exists() and not (story / "Part 1.mp4").exists()


@pytest.mark.parametrize("name", ["Part 1.mp4", "parts"])
def test_story_names_are_never_mistaken_for_parts(tmp_path, name):
    assert P.part_link(tmp_path / name) is None
