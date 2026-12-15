"""Mood music: each scene may name a mood; the music under the voice follows the moods with crossfades."""

import logging
import subprocess

from purffle_shorts import ffmpeg
from purffle_shorts.moods import bed, runs
from purffle_shorts.render import music_for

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
