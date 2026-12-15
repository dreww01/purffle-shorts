"""A story's cast file: every character and important prop described once, with a reference sheet (a PNG)
for each, linked to the scenes that show them.

cast.json::

    {"style": "Dark cinematic cartoon, ... no gore.",
     "characters": {"danny": {"kind": "character", "look": "Danny is ..."},
                    "bag": {"kind": "prop", "look": "The bag is ...", "with": ["danny"]},
                    "crowd": {"look": "City people are ...", "sheet": false}}}

A prop (or person) can have a ``state`` ("zipped shut on Danny's back"); a scene changes it with
``"states": {"bag": "open on the desk"}``, and the new state carries on into every later scene of the part
until a scene changes it again. Each scene's prompt says the current state of everyone in it.

A scene lists who is in it (``"characters": ["danny", "bag"]``) and says only what happens in its
``image_prompt``. ``apply`` turns that into the picture prompt (the looks of everyone in the scene, then
``Scene: <what happens>.``, then the style) and attaches their sheets, so every picture of a character is
drawn from the same words and the same picture. Sheets live in ``sheets/<id>.png`` beside the cast file;
a missing one is made by the image model before the scene pictures, drawn in the style of the cast's first
sheet. A scene naming someone not in the cast raises CastError before anything is made.

Sheets are kept 7 days after their last use: each render with a cast file marks every existing sheet of
its cast as used (its file date), then deletes any ``<story>/sheets/*.png`` beside it (in the same stories
folder) not used for 7 days. A deleted sheet is made again the next time its story renders. A render
without a cast file deletes nothing."""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from . import media
from .config import Settings

log = logging.getLogger(__name__)

SHEET_VIEWS = ("A character reference sheet in exactly the same cartoon style as the reference picture: round white "
               "head, black dot eyes, thin black stick arms and legs, clean bold outlines. Plain light grey background, "
               "no scenery, no text, no labels, no numbers. Three views side by side: front, side, back. Full body, "
               "standing.")
SHEET_PROP = ("A prop reference sheet in exactly the same cartoon style as the reference picture, clean bold outlines, "
              "plain light grey background, no person, no text, no labels. Show the prop from the front, from the "
              "side and opened if it opens.")
FIRST_STYLE = ("Cartoon style: round white heads, black dot eyes, thin black stick arms and legs, clean bold outlines, "
               "flat colours.")


SHEET_DAYS = 7  # a sheet not used for this many days is deleted


class CastError(ValueError):
    """The script and its cast file do not fit together (the render stops before anything is made)."""


def _load(path: Path) -> tuple[str, dict[str, dict]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CastError(f"Cannot read the cast file {path}: {e}") from e
    chars = {str(k).strip().lower(): v for k, v in (data.get("characters") or {}).items() if isinstance(v, dict)}
    if not chars:
        raise CastError(f"The cast file {path} has no characters")
    return str(data.get("style") or "").strip(), chars


def sheet_path(cast_file: Path, cid: str) -> Path:
    return cast_file.parent / "sheets" / f"{cid}.png"


def _has_sheet(entry: dict) -> bool:
    """``"sheet": false``: a look only, no picture (a crowd of extras, the weather)."""
    return entry.get("sheet", True) is not False


def _make_sheet(settings: Settings, cast_file: Path, cid: str, entry: dict, chars: dict[str, dict]) -> None:
    dest = sheet_path(cast_file, cid)
    first = next((sheet_path(cast_file, k) for k, e in chars.items()
                  if _has_sheet(e) and sheet_path(cast_file, k).exists()), None)
    refs = [first] if first else []
    for other in entry.get("with") or []:
        p = sheet_path(cast_file, str(other).strip().lower())
        if p.exists() and p not in refs:
            refs.append(p)
    look = str(entry.get("look") or "").strip()
    views = SHEET_PROP if entry.get("kind") == "prop" else SHEET_VIEWS
    prompt = f"{look} {views}" if refs else f"{look} {views} {FIRST_STYLE}"
    if not settings.image_api_key:
        raise CastError(f"The sheet for {cid!r} is missing and no image key is set (IMAGE_API_KEY) to make it")
    dest.parent.mkdir(parents=True, exist_ok=True)
    log.info("Making the reference sheet for %s (%d reference picture(s))", cid, len(refs))
    media.openai_image(prompt, dest, settings.image_api_key, settings.image_model, "landscape",
                       settings.image_base_url, settings.image_quality, settings.image_retries,
                       settings.image_retry_seconds, refs)


def apply(settings: Settings, script) -> list[tuple[str, list[str]]]:
    """(picture prompt, reference pictures) per scene. With a cast_file: check every scene's characters
    against it, make any missing sheet, and build each prompt from the looks; the script itself is not
    changed, so its script.json can be rendered again. Without one: the scenes' own prompts and refs."""
    if not script.cast_file:
        return [(sc.image_prompt, list(sc.refs)) for sc in script.scenes]
    cast_file = Path(script.cast_file)
    style, chars = _load(cast_file)
    wrong = [f"scene {i} names {c!r}" for i, sc in enumerate(script.scenes, 1)
             for c in [*sc.characters, *sc.states] if c.strip().lower() not in chars]
    if wrong:
        raise CastError(f"{'; '.join(wrong)}, but {cast_file} only has: {', '.join(chars)}. "
                        "Use one of those names, or add the new one to the cast file.")
    _keep_used_sheets(cast_file, chars)
    for cid, entry in chars.items():  # cast order: the first sheet sets the style of the rest
        if _has_sheet(entry) and not sheet_path(cast_file, cid).exists():
            _make_sheet(settings, cast_file, cid, entry, chars)
    now = {cid: str(e.get("state") or "").strip().rstrip(".") for cid, e in chars.items()}
    out = []
    for sc in script.scenes:
        now.update({k.strip().lower(): v for k, v in sc.states.items()})  # carried on until changed again
        ids = list(dict.fromkeys(c.strip().lower() for c in sc.characters))
        looks = " ".join(str(chars[c].get("look") or "").strip() for c in ids)
        states = " ".join(f"{_name(c, chars[c])} is {now[c]}." for c in ids if now[c])
        action = f"Scene: {sc.image_prompt.strip().rstrip('.')}."
        out.append((" ".join(x for x in (looks, states, action, style) if x),
                    [str(sheet_path(cast_file, c)) for c in ids if _has_sheet(chars[c])]))
    return out


def _keep_used_sheets(cast_file: Path, chars: dict[str, dict]) -> None:
    """Mark this cast's sheets as used now, then delete every story's sheet not used for SHEET_DAYS.
    A sheet that cannot be deleted is logged and left; the render goes on."""
    for cid in chars:
        p = sheet_path(cast_file, cid)
        if p.exists():
            os.utime(p)
    cutoff = time.time() - SHEET_DAYS * 24 * 3600
    for p in cast_file.parent.parent.glob("*/sheets/*.png"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
                log.info("Deleted the reference sheet %s (not used for %d days)", p, SHEET_DAYS)
        except OSError as e:
            log.warning("Could not delete the old reference sheet %s: %s", p, e)


def _name(cid: str, entry: dict) -> str:
    """How a state sentence names the entry: its ``name``, else "The <id>" for a prop, "<Id>" for a person."""
    return str(entry.get("name") or (f"The {cid}" if entry.get("kind") == "prop" else cid.capitalize()))
