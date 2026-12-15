"""Cast file: a story's characters and props written once, a reference sheet for each, linked to every scene."""

import json
from pathlib import Path

import pytest

from purffle_shorts import cast as C
from purffle_shorts import media as M
from purffle_shorts.script import Scene, Script, load_script

from .conftest import needs_ffmpeg

STYLE = "Dark cinematic cartoon, no gore."


def _cast(tmp_path, sheets=("danny", "bag")):
    d = tmp_path / "story"
    (d / "sheets").mkdir(parents=True)
    for name in sheets:
        (d / "sheets" / f"{name}.png").write_bytes(name.encode())
    f = d / "cast.json"
    f.write_text(json.dumps({"style": STYLE, "characters": {
        "danny": {"kind": "character", "look": "Danny wears an orange jacket."},
        "lou": {"kind": "character", "look": "Big Lou has a grey moustache."},
        "bag": {"kind": "prop", "look": "The bag is a wide orange box.", "with": ["danny"]},
    }}))
    return f


def _script(cast_file, *scenes):
    return Script(topic="t", title="T", hook_text="", description="", cast_file=str(cast_file),
                  scenes=[Scene(narration="n", search_query="q", image_prompt=a, characters=c) for a, c in scenes])


def _no_images(monkeypatch):
    calls = []
    monkeypatch.setattr(M, "openai_image", lambda *a, **k: calls.append(a) or a[1])
    return calls


def test_each_scene_gets_its_cast_looks_and_sheets(settings, tmp_path, monkeypatch):
    calls = _no_images(monkeypatch)
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    script = _script(f, ("Danny at the desk", ["Danny", "bag"]), ("an empty street", []))
    one, two = C.apply(settings, script)
    assert one == ("Danny wears an orange jacket. The bag is a wide orange box. "
                   f"Scene: Danny at the desk. {STYLE}",
                   [str(f.parent / "sheets" / "danny.png"), str(f.parent / "sheets" / "bag.png")])
    assert two == (f"Scene: an empty street. {STYLE}", [])
    assert script.scenes[0].image_prompt == "Danny at the desk"  # the script stays as written
    assert calls == []  # every sheet was already there


def test_a_name_not_in_the_cast_stops_before_anything_is_made(settings, tmp_path, monkeypatch):
    calls = _no_images(monkeypatch)
    script = _script(_cast(tmp_path), ("x", ["danny"]), ("y", ["ivy"]))
    with pytest.raises(C.CastError) as e:
        C.apply(settings, script)
    assert "scene 2" in str(e.value) and "ivy" in str(e.value)
    assert "danny, lou, bag" in str(e.value)  # the names it could have used
    assert calls == []


def test_missing_sheets_are_made_in_cast_order_from_the_first_one(settings, tmp_path, monkeypatch):
    made = []

    def fake(prompt, dest, *rest):
        made.append((dest.name, [r.name for r in rest[-1]]))
        dest.write_bytes(b"png")
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    f = _cast(tmp_path, sheets=("danny",))
    C.apply(settings.with_overrides(image_api_key="k"), _script(f, ("x", ["lou", "bag"])))
    # lou copies danny's drawing style; the bag also copies danny, who wears it
    assert made == [("lou.png", ["danny.png"]), ("bag.png", ["danny.png"])]


def test_the_first_sheet_of_a_new_story_is_drawn_from_words(settings, tmp_path, monkeypatch):
    made = []

    def fake(prompt, dest, *rest):
        made.append((dest.name, [r.name for r in rest[-1]], prompt))
        dest.write_bytes(b"png")
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    f = _cast(tmp_path, sheets=())
    C.apply(settings.with_overrides(image_api_key="k"), _script(f, ("x", ["danny"])))
    assert [(a, b) for a, b, _ in made] == [("danny.png", []), ("lou.png", ["danny.png"]),
                                            ("bag.png", ["danny.png"])]
    assert "Danny wears an orange jacket." in made[0][2] and "front, side, back" in made[0][2]


def test_a_script_without_a_cast_file_uses_its_prompts_as_written(settings, monkeypatch):
    _no_images(monkeypatch)
    script = Script(topic="t", title="T", hook_text="", description="",
                    scenes=[Scene(narration="n", search_query="q", image_prompt="as written", refs=["a.png"])])
    assert C.apply(settings, script) == [("as written", ["a.png"])]


def test_a_script_file_keeps_its_cast_links(settings, tmp_path):
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "cast_file": "media/stories/x/cast.json", "scenes": [
        {"narration": "First scene words here.", "characters": ["danny", "bag"]},
        {"narration": "Second scene words here."}]}))
    script = load_script(f, settings)
    assert script.cast_file == "media/stories/x/cast.json"
    assert [sc.characters for sc in script.scenes] == [["danny", "bag"], []]


def test_a_cast_entry_without_a_sheet_adds_only_its_look(settings, tmp_path, monkeypatch):
    calls = _no_images(monkeypatch)
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    data = json.loads(f.read_text())
    data["characters"]["crowd"] = {"look": "City people are plain stick figures.", "sheet": False}
    f.write_text(json.dumps(data))
    [(prompt, refs)] = C.apply(settings, _script(f, ("a busy street", ["danny", "crowd"])))
    assert prompt == f"Danny wears an orange jacket. City people are plain stick figures. Scene: a busy street. {STYLE}"
    assert refs == [str(f.parent / "sheets" / "danny.png")] and calls == []


# ---------------------------------------------------------------------------------------------- edge cases
def test_names_are_matched_whatever_their_case_and_spaces_and_counted_once(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    [(prompt, refs)] = C.apply(settings, _script(f, ("x", [" Danny", "DANNY", "danny "])))
    assert prompt.count("Danny wears an orange jacket.") == 1
    assert refs == [str(f.parent / "sheets" / "danny.png")]


def test_every_wrong_name_is_listed_at_once(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    script = _script(_cast(tmp_path), ("x", ["ivy"]), ("y", ["danny"]), ("z", ["rosie", "bob"]))
    with pytest.raises(C.CastError) as e:
        C.apply(settings, script)
    msg = str(e.value)
    assert "scene 1 names 'ivy'" in msg and "scene 3 names 'rosie'" in msg and "scene 3 names 'bob'" in msg
    assert "scene 2" not in msg


@pytest.mark.parametrize("content", [None, "{not json", json.dumps({"style": "s", "characters": {}}),
                                     json.dumps({"characters": {"danny": "not an entry"}})])
def test_a_missing_or_broken_cast_file_stops_with_its_path(settings, tmp_path, monkeypatch, content):
    calls = _no_images(monkeypatch)
    f = tmp_path / "cast.json"
    if content is not None:
        f.write_text(content)
    with pytest.raises(C.CastError) as e:
        C.apply(settings, _script(f, ("x", [])))
    assert str(f) in str(e.value) and calls == []


def test_a_prompt_ending_in_a_full_stop_gets_only_one(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    [(prompt, _)] = C.apply(settings, _script(f, ("  an empty street.  ", [])))
    assert prompt == f"Scene: an empty street. {STYLE}"


def test_a_cast_without_a_style_ends_on_the_scene(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    data = json.loads(f.read_text())
    del data["style"]
    f.write_text(json.dumps(data))
    [(prompt, _)] = C.apply(settings, _script(f, ("a street", ["lou"])))
    assert prompt == "Big Lou has a grey moustache. Scene: a street."


def test_applying_twice_gives_the_same_prompts(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    script = _script(_cast(tmp_path, sheets=("danny", "lou", "bag")), ("Danny at the desk", ["danny", "bag"]))
    assert C.apply(settings, script) == C.apply(settings, script)


def test_a_missing_sheet_without_an_image_key_stops_before_any_request(settings, tmp_path, monkeypatch):
    calls = _no_images(monkeypatch)
    with pytest.raises(C.CastError) as e:
        C.apply(settings.with_overrides(image_api_key=""), _script(_cast(tmp_path, sheets=("danny",)), ("x", [])))
    assert "'lou'" in str(e.value) and "IMAGE_API_KEY" in str(e.value) and calls == []


def test_a_sheet_the_model_fails_to_make_is_not_left_half_written(settings, tmp_path, monkeypatch):
    def boom(prompt, dest, *rest):
        raise RuntimeError("image API down")
    monkeypatch.setattr(M, "openai_image", boom)
    f = _cast(tmp_path, sheets=("danny",))
    with pytest.raises(RuntimeError):
        C.apply(settings.with_overrides(image_api_key="k"), _script(f, ("x", [])))
    assert not (f.parent / "sheets" / "lou.png").exists()


def test_with_naming_an_unknown_or_unmade_sheet_is_skipped(settings, tmp_path, monkeypatch):
    made = []

    def fake(prompt, dest, *rest):
        made.append((dest.name, [r.name for r in rest[-1]]))
        dest.write_bytes(b"png")
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    f = _cast(tmp_path, sheets=("danny", "lou"))
    data = json.loads(f.read_text())
    data["characters"]["bag"]["with"] = ["nobody", "danny", "danny"]
    f.write_text(json.dumps(data))
    C.apply(settings.with_overrides(image_api_key="k"), _script(f, ("x", [])))
    assert made == [("bag.png", ["danny.png"])]  # danny once, as the style sheet; 'nobody' ignored


def test_look_only_entries_never_become_the_style_sheet(settings, tmp_path, monkeypatch):
    made = []

    def fake(prompt, dest, *rest):
        made.append((dest.name, [r.name for r in rest[-1]]))
        dest.write_bytes(b"png")
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    d = tmp_path / "s"
    d.mkdir()
    f = d / "cast.json"
    f.write_text(json.dumps({"characters": {"crowd": {"look": "People.", "sheet": False},
                                            "ivy": {"look": "Ivy has a yellow helmet."}}}))
    C.apply(settings.with_overrides(image_api_key="k"), _script(f, ("x", ["crowd", "ivy"])))
    assert made == [("ivy.png", [])] and not (d / "sheets" / "crowd.png").exists()


def test_merged_scenes_keep_everyone_in_them(settings, tmp_path):
    scenes = [{"narration": f"Scene number {i} has a few words."} for i in range(13)]
    scenes[0]["characters"] = ["danny"]
    scenes[1]["characters"] = ["lou", "danny"]
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": scenes}))
    assert load_script(f, settings).scenes[0].characters == ["danny", "lou"]


# ---------------------------------------------------------------------------------------- whole render
def _part_file(tmp_path, cast_file, names):
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "cast_file": str(cast_file), "scenes": [
        {"narration": "Danny rode across the city with the case.", "image_prompt": "Danny riding",
         "characters": names[0]},
        {"narration": "Big Lou laughed at the desk.", "image_prompt": "Lou laughing", "characters": names[1]}]}))
    return f


@needs_ffmpeg
def test_a_wrong_name_stops_the_render_before_the_voice_and_makes_no_folder(settings, tmp_path, monkeypatch):
    from purffle_shorts import pipeline, tts
    spoke = []
    monkeypatch.setattr(tts, "synthesize", lambda *a, **k: spoke.append(1))
    monkeypatch.setattr(pipeline.Studio, "_speak", lambda *a, **k: spoke.append(1))
    s = settings.with_overrides(tts_engine="silent", resolution=(360, 640), fps=24, music_volume=0.0)
    r = pipeline.Studio(s).make(script_file=_part_file(tmp_path, _cast(tmp_path), [["danny"], ["ivy"]]))
    assert not r.ok and "ivy" in r.error and "danny, lou, bag" in r.error
    assert spoke == [] and not any(s.out_path.glob("*_t*"))


@needs_ffmpeg
def test_the_render_draws_each_scene_from_its_cast(settings, tmp_path, monkeypatch):
    from PIL import Image

    from purffle_shorts.pipeline import Studio
    asked = []

    def fake(prompt, dest, *rest):
        asked.append((prompt, [Path(r).name for r in rest[-1]]))
        Image.new("RGB", (1536, 1024), (40, 40, 60)).save(dest)
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    s = settings.with_overrides(tts_engine="silent", resolution=(360, 640), fps=24, music_volume=0.0,
                                visual_sources=["openai-images"], image_api_key="k", require_pictures=True)
    r = Studio(s).make(script_file=_part_file(tmp_path, f, [["danny", "bag"], ["lou"]]))
    assert r.ok, r.error
    by_scene = sorted(asked, key=lambda a: "Lou laughing" in a[0])
    assert by_scene[0][1] == ["danny.png", "bag.png"] and "Danny wears an orange jacket." in by_scene[0][0]
    assert by_scene[1][1] == ["lou.png"] and "Big Lou has a grey moustache." in by_scene[1][0]
    saved = json.loads((r.folder / "script.json").read_text())
    assert saved["scenes"][0]["image_prompt"] == "Danny riding"  # saved as written: it renders again the same


def test_a_script_file_keeps_its_kept_pictures(settings, tmp_path):
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": [
        {"narration": "First scene words here.", "picture": "output_videos/x/work/media/scene00_ai.png"},
        {"narration": "Second scene words here."}]}))
    assert [sc.picture for sc in load_script(f, settings).scenes] == ["output_videos/x/work/media/scene00_ai.png", ""]


# ------------------------------------------------------------------------------------- prop states
def _stateful(tmp_path):
    f = _cast(tmp_path, sheets=("danny", "lou", "bag"))
    data = json.loads(f.read_text())
    data["characters"]["bag"]["state"] = "zipped shut on Danny's back"
    f.write_text(json.dumps(data))
    return f


def _scenes(f, *rows):
    script = _script(f, *[(a, c) for a, c, _ in rows])
    for sc, (_, _, states) in zip(script.scenes, rows):
        sc.states = states
    return script


def test_a_prop_starts_in_its_cast_state(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    [(prompt, _)] = C.apply(settings, _scenes(_stateful(tmp_path), ("riding", ["danny", "bag"], {})))
    assert prompt == ("Danny wears an orange jacket. The bag is a wide orange box. "
                      f"The bag is zipped shut on Danny's back. Scene: riding. {STYLE}")


def test_a_changed_state_carries_on_until_the_story_changes_it_again(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    out = C.apply(settings, _scenes(_stateful(tmp_path),
                                    ("riding", ["danny", "bag"], {}),
                                    ("at the desk", ["danny", "bag"], {"bag": "open on the desk"}),
                                    ("a close-up of Lou", ["lou"], {}),
                                    ("in the lift", ["danny", "Bag"], {}),
                                    ("outside", ["danny", "bag"], {"BAG": "zipped shut on Danny's back"})))
    states = [p.split("Scene:")[0] for p, _ in out]
    assert "The bag is zipped shut on Danny's back." in states[0]
    assert "The bag is open on the desk." in states[1]
    assert "bag" not in states[2].lower()           # not in the scene: its state is not mentioned
    assert "The bag is open on the desk." in states[3]  # carried on through the scene without it
    assert "The bag is zipped shut on Danny's back." in states[4]


def test_a_state_for_a_name_not_in_the_cast_stops_before_anything_is_made(settings, tmp_path, monkeypatch):
    calls = _no_images(monkeypatch)
    with pytest.raises(C.CastError) as e:
        C.apply(settings, _scenes(_stateful(tmp_path), ("x", ["danny"], {"mask": "on his face"})))
    assert "scene 1" in str(e.value) and "'mask'" in str(e.value) and calls == []


def test_a_script_file_keeps_its_states(settings, tmp_path):
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": [
        {"narration": "First scene words here.", "states": {"bag": " open on the desk. "}},
        {"narration": "Second scene words here.", "states": "not a mapping"}]}))
    assert [sc.states for sc in load_script(f, settings).scenes] == [{"bag": "open on the desk"}, {}]


def test_merged_scenes_keep_the_later_state(settings, tmp_path):
    scenes = [{"narration": f"Scene number {i} has a few words."} for i in range(13)]
    scenes[0]["states"] = {"bag": "on his back", "case": "in the bag"}
    scenes[1]["states"] = {"case": "on the desk"}
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": scenes}))
    assert load_script(f, settings).scenes[0].states == {"bag": "on his back", "case": "on the desk"}


DAY = 24 * 3600
ALL = ("danny", "lou", "bag")


def _old(path, days):
    """Mark a file as last used ``days`` ago."""
    import os
    import time
    t = time.time() - days * DAY
    os.utime(path, (t, t))


def _other_story(tmp_path, name="other", sheets=("ann",)):
    d = tmp_path / name
    (d / "sheets").mkdir(parents=True)
    for s in sheets:
        (d / "sheets" / f"{s}.png").write_bytes(s.encode())
    return d


def test_a_sheet_unused_for_seven_days_is_deleted_and_a_newer_one_stays(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    f = _cast(tmp_path, ALL)
    other = _other_story(tmp_path, sheets=("stale", "fresh"))
    _old(other / "sheets" / "stale.png", 7.1)
    _old(other / "sheets" / "fresh.png", 6.9)
    C.apply(settings, _script(f, ("x", ["danny"])))
    assert not (other / "sheets" / "stale.png").exists()
    assert (other / "sheets" / "fresh.png").exists()


def test_rendering_a_story_marks_its_sheets_used_so_they_are_kept(settings, tmp_path, monkeypatch):
    import time
    calls = _no_images(monkeypatch)
    f = _cast(tmp_path, ALL)
    old = f.parent / "sheets" / "bag.png"
    _old(old, 30)
    C.apply(settings, _script(f, ("x", ["danny"])))  # the bag is not in any scene, but it is in the cast
    assert old.read_bytes() == b"bag"  # kept, not redrawn
    assert time.time() - old.stat().st_mtime < 60
    assert calls == []


def test_only_sheet_pictures_are_ever_deleted(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    f = _cast(tmp_path, ALL)
    other = _other_story(tmp_path)
    keep = [other / "cast.json", other / "kept-part1" / "scene01.png", other / "sheets" / "notes.txt"]
    for p in keep:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
        _old(p, 30)
    C.apply(settings, _script(f, ("x", ["danny"])))
    assert all(p.exists() for p in keep)


def test_a_sheet_that_cannot_be_deleted_does_not_stop_the_render(settings, tmp_path, monkeypatch, caplog):
    _no_images(monkeypatch)
    f = _cast(tmp_path, ALL)
    other = _other_story(tmp_path)
    _old(other / "sheets" / "ann.png", 30)

    def locked(self, *a, **k):
        raise PermissionError("locked")
    monkeypatch.setattr(Path, "unlink", locked)
    out = C.apply(settings, _script(f, ("x", ["danny"])))
    assert len(out) == 1
    assert "ann.png" in caplog.text


def test_a_deleted_sheet_is_made_again_when_its_story_renders(settings, tmp_path, monkeypatch):
    made = []

    def fake(prompt, dest, *rest):
        made.append(dest.name)
        dest.write_bytes(b"new")
        return dest
    monkeypatch.setattr(M, "openai_image", fake)
    f = _cast(tmp_path, ALL)
    old = f.parent / "sheets" / "bag.png"
    _old(old, 30)
    other = _other_story(tmp_path, "next", ALL)  # another story renders first and clears the old bag sheet
    (other / "cast.json").write_text(f.read_text())
    C.apply(settings, _script(other / "cast.json", ("x", ["danny"])))
    assert not old.exists()
    C.apply(settings.with_overrides(image_api_key="k"), _script(f, ("x", ["bag"])))
    assert made == ["bag.png"] and old.read_bytes() == b"new"


def test_a_script_without_a_cast_file_deletes_nothing(settings, tmp_path, monkeypatch):
    _no_images(monkeypatch)
    other = _other_story(tmp_path)
    _old(other / "sheets" / "ann.png", 30)
    C.apply(settings, Script(topic="t", title="T", hook_text="", description="",
                             scenes=[Scene(narration="n", search_query="q", image_prompt="p")]))
    assert (other / "sheets" / "ann.png").exists()
