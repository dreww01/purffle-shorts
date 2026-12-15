"""Mood music: each scene may name a mood; the music under the voice follows the moods with crossfades."""

import json
import logging
import random
import subprocess

from purffle_shorts import ffmpeg
from purffle_shorts.moods import bed, runs
from purffle_shorts.render import music_for
from purffle_shorts.script import load_script

from .conftest import needs_ffmpeg


def test_runs_merge_scenes_that_share_a_mood():
    moods = [("calm", 0.0), ("calm", 5.0), ("love", 9.0), ("love", 14.0), ("action", 20.0)]
    assert runs(moods, 30.0) == [("calm", 0.0, 9.0), ("love", 9.0, 20.0), ("action", 20.0, 30.0)]


def test_a_blank_mood_keeps_the_mood_before_it():
    moods = [("", 0.0), ("tension", 4.0), ("", 8.0), ("", 12.0), ("grief", 16.0)]
    # the leading blank takes the first mood named, so the music starts with the video
    assert runs(moods, 25.0) == [("tension", 0.0, 16.0), ("grief", 16.0, 25.0)]


def test_no_moods_at_all_means_no_mood_music():
    assert runs([("", 0.0), ("", 5.0)], 10.0) == []
    assert runs([], 10.0) == []


def test_an_unknown_mood_is_logged_and_the_mood_before_it_goes_on(caplog):
    with caplog.at_level(logging.WARNING):
        assert runs([("calm", 0.0), ("jolly", 5.0)], 10.0) == [("calm", 0.0, 10.0)]
    assert "jolly" in caplog.text


def test_a_script_file_keeps_its_moods(settings, tmp_path):
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": [
        {"narration": "First scene words here.", "mood": "love"},
        {"narration": "Second scene words here."},
        {"narration": "Third scene words here.", "mood": "horror"}]}))
    assert [sc.mood for sc in load_script(f, settings).scenes] == ["love", "", "horror"]


def test_merged_scenes_keep_a_mood(settings, tmp_path):
    scenes = [{"narration": f"Scene number {i} has a few words."} for i in range(13)]
    scenes[1]["mood"] = "grief"  # 13 scenes: the two shortest neighbours are merged into 12
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": scenes}))
    loaded = load_script(f, settings).scenes
    assert len(loaded) == 12 and [sc.mood for sc in loaded].count("grief") == 1


def _track(path, amplitude: float, seconds: float = 8.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc='{amplitude}*sin(2*PI*330*t)':s=48000:d={seconds}", str(path)], check=True)
    return path


def _level(path, start: float, end: float, tmp_path) -> float | None:
    piece = tmp_path / f"slice-{start}-{end}.wav"
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-ss", str(start), "-t", str(end - start),
                    "-i", str(path), str(piece)], check=True)
    return ffmpeg.loudness(piece)


@needs_ffmpeg
def test_the_bed_follows_the_moods_with_silence_where_asked(settings, tmp_path):
    lib = tmp_path / "moods"
    _track(lib / "love" / "soft.wav", 0.05)
    _track(lib / "action" / "loud.wav", 0.5)
    out = bed(settings.with_overrides(moods_dir=str(lib)),
              [("love", 0.0, 6.0), ("silence", 6.0, 12.0), ("action", 12.0, 20.0)], 20.0, tmp_path / "bed.wav")
    assert abs(ffmpeg.duration(out) - 20.0) < 0.05
    love, quiet, action = (_level(out, a, b, tmp_path) for a, b in ((1.0, 5.0), (7.5, 10.5), (14.0, 19.0)))
    assert love is not None and action is not None
    assert action - love > 15  # each run plays its own mood's track
    assert quiet is None or quiet < love - 20  # "silence" leaves the music out


@needs_ffmpeg
def test_a_track_shorter_than_its_run_loops(settings, tmp_path):
    lib = tmp_path / "moods"
    _track(lib / "calm" / "short.wav", 0.2, seconds=3.0)
    out = bed(settings.with_overrides(moods_dir=str(lib)), [("calm", 0.0, 12.0)], 12.0, tmp_path / "bed.wav")
    assert _level(out, 8.0, 11.0, tmp_path) is not None


@needs_ffmpeg
def test_a_mood_with_no_tracks_is_logged_and_left_quiet(settings, tmp_path, caplog):
    lib = tmp_path / "moods"
    _track(lib / "calm" / "a.wav", 0.2)
    with caplog.at_level(logging.WARNING):
        out = bed(settings.with_overrides(moods_dir=str(lib)), [("calm", 0.0, 5.0), ("hope", 5.0, 10.0)],
                  10.0, tmp_path / "bed.wav")
    assert "hope" in caplog.text
    assert abs(ffmpeg.duration(out) - 10.0) < 0.05


@needs_ffmpeg
def test_music_for_uses_the_moods_and_otherwise_the_music_folder(settings, tmp_path):
    lib = tmp_path / "moods"
    _track(lib / "calm" / "a.wav", 0.2)
    plain = tmp_path / "music"
    _track(plain / "b.wav", 0.2)
    s = settings.with_overrides(moods_dir=str(lib), music_dir=str(plain), music_volume=0.3)
    assert music_for(s, [("calm", 0.0)], 6.0, tmp_path) == tmp_path / "moods.wav"
    assert music_for(s, [("", 0.0)], 6.0, tmp_path) == plain / "b.wav"
    assert music_for(s, None, 6.0, tmp_path) == plain / "b.wav"
    assert music_for(s.with_overrides(music_volume=0.0), [("calm", 0.0)], 6.0, tmp_path) is None



# ------------------------------------------------------------------------------------- boundaries
def test_mood_names_are_read_whatever_their_case_and_spaces():
    assert runs([(" Love ", 0.0), ("ACTION", 4.0)], 8.0) == [("love", 0.0, 4.0), ("action", 4.0, 8.0)]


def test_a_mood_named_only_on_the_last_scene_covers_the_whole_part():
    assert runs([("", 0.0), ("", 3.0), ("grief", 6.0)], 9.0) == [("grief", 0.0, 9.0)]


def test_silence_is_a_mood_of_its_own():
    assert runs([("calm", 0.0), ("silence", 3.0), ("calm", 6.0)], 9.0) == [
        ("calm", 0.0, 3.0), ("silence", 3.0, 6.0), ("calm", 6.0, 9.0)]


@needs_ffmpeg
def test_runs_shorter_than_the_crossfade_still_give_an_exact_length(settings, tmp_path):
    lib = tmp_path / "moods"
    _track(lib / "calm" / "a.wav", 0.2)
    _track(lib / "action" / "b.wav", 0.3)
    plan = [("calm", 0.0, 0.4), ("action", 0.4, 0.9), ("calm", 0.9, 6.0), ("action", 6.0, 6.0)]
    out = bed(settings.with_overrides(moods_dir=str(lib)), plan, 6.0, tmp_path / "bed.wav")
    assert abs(ffmpeg.duration(out) - 6.0) < 0.05


@needs_ffmpeg
def test_only_silence_gives_a_quiet_bed_of_the_right_length(settings, tmp_path):
    out = bed(settings.with_overrides(moods_dir=str(tmp_path)), [("silence", 0.0, 5.0)], 5.0, tmp_path / "b.wav")
    assert abs(ffmpeg.duration(out) - 5.0) < 0.05 and ffmpeg.loudness(out) is None


@needs_ffmpeg
def test_no_moods_folder_at_all_gives_a_quiet_bed_and_a_warning(settings, tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        out = bed(settings.with_overrides(moods_dir=str(tmp_path / "nowhere")), [("love", 0.0, 4.0)], 4.0,
                  tmp_path / "b.wav")
    assert "love" in caplog.text and abs(ffmpeg.duration(out) - 4.0) < 0.05


def test_files_that_are_not_music_are_never_picked(settings, tmp_path):
    from purffle_shorts.moods import tracks
    d = tmp_path / "calm"
    d.mkdir()
    for name in ("a.ogg", "b.MP3", "README.md", ".DS_Store", "cover.png"):
        (d / name).write_bytes(b"x")
    (d / "sub").mkdir()
    assert [p.name for p in tracks(settings.with_overrides(moods_dir=str(tmp_path)), "calm")] == ["a.ogg", "b.MP3"]


@needs_ffmpeg
def test_a_mood_that_comes_back_gets_another_track(settings, tmp_path, monkeypatch):
    lib = tmp_path / "moods"
    _track(lib / "calm" / "a.wav", 0.2)
    _track(lib / "calm" / "b.wav", 0.2)
    _track(lib / "love" / "c.wav", 0.2)
    offered, chosen = [], []

    def choice(xs):
        offered.append([p.name for p in xs])
        chosen.append(xs[0].name)
        return xs[0]
    monkeypatch.setattr(random, "choice", choice)
    bed(settings.with_overrides(moods_dir=str(lib)), [("calm", 0, 3), ("love", 3, 6), ("calm", 6, 9)], 9.0,
        tmp_path / "b.wav")
    assert chosen[0] == "a.wav" and offered[2] == ["b.wav"] and chosen[2] == "b.wav"


@needs_ffmpeg
def test_the_render_plays_the_moods_at_the_scene_times(settings, tmp_path, monkeypatch):
    from purffle_shorts import moods
    from purffle_shorts.pipeline import Studio
    seen = []
    real = moods.bed
    monkeypatch.setattr(moods, "bed", lambda s, plan, total, dest: seen.append((plan, total)) or real(s, plan, total, dest))
    lib = tmp_path / "moods"
    _track(lib / "love" / "a.wav", 0.2)
    _track(lib / "horror" / "b.wav", 0.2)
    f = tmp_path / "part.json"
    f.write_text(json.dumps({"title": "T", "style": "story", "scenes": [
        {"narration": "She smiled at me across the room.", "mood": "love"},
        {"narration": "Then the lights went out.", "mood": "horror"}]}))
    s = settings.with_overrides(tts_engine="silent", resolution=(360, 640), fps=24, music_volume=0.3,
                                moods_dir=str(lib))
    r = Studio(s).make(script_file=f)
    assert r.ok, r.error
    [(plan, total)] = seen
    assert [m for m, _, _ in plan] == ["love", "horror"]
    assert plan[0][1] == 0.0 and 0 < plan[1][1] < total and plan[-1][2] == total
