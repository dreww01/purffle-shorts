"""Mood music: a scene may name a mood (Scene.mood), and the music under the voice follows the moods.

Scenes in a row with the same mood share one track; when the mood changes, the old track fades out
while the new one fades in (CROSSFADE seconds). A blank mood keeps the mood before it. "silence" leaves
the music out. The tracks live in MOODS_DIR, one folder per mood (see moods/README.md)."""

from __future__ import annotations

import logging
import random
from pathlib import Path

from . import ffmpeg
from .config import Settings

log = logging.getLogger(__name__)

MOODS = ("calm", "love", "unease", "tension", "action", "horror", "grief", "hope", "mystery", "resolve",
         "silence")
CROSSFADE = 2.0   # seconds two moods overlap
EDGE = 1.5        # fade at the very start and end of the video
TRACK_EXT = {".ogg", ".opus", ".mp3", ".wav", ".m4a", ".flac"}


def runs(moods: list[tuple[str, float]], total: float) -> list[tuple[str, float, float]]:
    """(mood, scene start) per scene -> (mood, start, end) per run of scenes with the same mood.
    Leading blanks take the first mood named, so the music starts with the video. No mood named: []."""
    named: list[tuple[str, float]] = []
    for mood, start in moods:
        mood = (mood or "").strip().lower()
        if mood and mood not in MOODS:
            log.warning("Unknown mood %r (known: %s): the mood before it goes on", mood, ", ".join(MOODS))
            mood = ""
        if not mood:
            continue
        if not named:
            start = 0.0
        if not named or named[-1][0] != mood:
            named.append((mood, start))
    return [(m, s, named[i + 1][1] if i + 1 < len(named) else total) for i, (m, s) in enumerate(named)]


def tracks(settings: Settings, mood: str) -> list[Path]:
    d = Path(settings.moods_dir) / mood
    return sorted(p for p in d.iterdir() if p.suffix.lower() in TRACK_EXT) if d.is_dir() else []


def bed(settings: Settings, plan: list[tuple[str, float, float]], total: float, dest: Path) -> Path:
    """One music track, exactly ``total`` seconds long, playing each run's mood in its time with
    crossfades between them. Each run picks one of its mood's tracks at random, a different one when the
    mood comes back. Tracks shorter than their run loop."""
    inputs: list[str] = []
    graph: list[str] = []
    labels: list[str] = []
    used: set[Path] = set()   # a mood that comes back gets another of its tracks, when it has one
    for mood, start, end in plan:
        if mood == "silence":
            continue
        choices = tracks(settings, mood)
        if not choices:
            log.warning("No tracks for mood %r in %s: that part has no music", mood, settings.moods_dir)
            continue
        pick = random.choice([t for t in choices if t not in used] or choices)
        used.add(pick)
        a = max(0.0, start - CROSSFADE / 2)
        b = min(total, end + CROSSFADE / 2)
        dur = b - a
        fade_in = EDGE if start <= 0 else CROSSFADE
        fade_out = EDGE if end >= total else CROSSFADE
        k = len(labels)
        inputs += ["-stream_loop", "-1", "-i", str(pick.resolve())]
        graph.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={min(fade_in, dur / 2):.3f},"
                     f"afade=t=out:st={max(0.0, dur - fade_out):.3f}:d={min(fade_out, dur / 2):.3f},"
                     f"adelay={int(a * 1000)}:all=1[m{k}]")
        labels.append(f"m{k}")
        log.info("Mood %s %.1f-%.1fs: %s", mood, start, end, pick.name)
    if not labels:
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        graph.append("[0:a]anull[m0]")
        labels = ["m0"]
    graph.append("".join(f"[{x}]" for x in labels)
                 + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0,"
                 f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[bed]")
    ffmpeg.run([*inputs, "-filter_complex", ";".join(graph), "-map", "[bed]", "-c:a", "pcm_s16le",
                str(Path(dest).resolve())], label="mood music")
    return Path(dest)
