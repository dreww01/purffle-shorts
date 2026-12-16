"""Video layouts: how each scene's frame is built. LAYOUT in .env picks one by name.

To add a layout, subclass Layout, override the hooks it needs and register an instance in LAYOUTS. Every
hook has a default that keeps the standard full-frame behaviour, so a layout only says what it changes.
"""
from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from . import ffmpeg
from .config import Settings
from .overlays import series_label_png, sticker_size

if TYPE_CHECKING:
    from .script import Script

log = logging.getLogger(__name__)



@dataclass(frozen=True)
class SafeZone:
    """Where TikTok's own interface covers the video, in pixels of a 1080x1920 frame: the For You tabs and
    the notch at the top, the like / comment / share buttons on the right, and the account name, post
    caption and music line at the bottom. TikTok publishes no numbers; top and right are the strictest
    published guides use (220, 150). Bottom is 320: the strictest (440) leaves no room for a sticker, a
    two-line title, the picture and the Part label together."""
    top: int = 220
    right: int = 150
    bottom: int = 320
    left: int = 60

    def px(self, s: Settings) -> tuple[int, int, int, int]:
        """(first free row, width of the right strip, last free row, width of the left strip) for s."""
        return (round(self.top * s.height / 1920), round(self.right * s.width / 1080),
                s.height - round(self.bottom * s.height / 1920), round(self.left * s.width / 1080))


SAFE_ZONE = SafeZone()



class Layout:
    name = "full"

    def settings_for(self, s: Settings, script: Script) -> Settings:
        """Settings for one video, once its script is known."""
        return s

    def picture_orientation(self, s: Settings) -> str:
        """The shape to ask an AI image model for."""
        return s.orientation

    def prepare(self, s: Settings, work: Path) -> Any:
        """Drawn once per video and handed to every segment() call (cards, overlays...)."""
        return None

    def segment(self, image: Path, frames: int, s: Settings, assets: Any, out: Path, enc: list[str],
                grade: str, idx: int, scene: int) -> Path | None:
        """Build one picture shot (idx: the shot, scene: the scene it belongs to). None: use the standard
        full-frame picture with Ken Burns."""
        return None


@dataclass(frozen=True)
class SeriesPlan:
    title_y: int
    picture_y: int
    part_y: int
    caption_y: int                       # centre line of the captions
    boxes: list[tuple[str, int, int]]    # (name, top, bottom) of every part, top to bottom
    watermark_width: int = 0             # width the sticker is drawn at (0: no sticker)
    title_width: int = 0                 # width of the title card the sticker is sized from


class SeriesLayout(Layout):
    """A story told in parts: the 3:2 picture at full width over a blurred, darkened copy of itself, a
    title card above it and a "Part N" label under it, captions under the label. The title card shows the
    script's series_title (or its title); the Part label only appears when the script sets part.

    The parts are stacked top to bottom from their measured sizes, so they cannot overlap: a long title
    shrinks to two lines (and is cut with an ellipsis past that), and the captions follow the Part label.

    With CAPTIONS off, the watermark (the WATERMARK_IMAGE sticker, or the text) joins the stack above the
    title, and the whole stack is centred inside TikTok's safe zone (SAFE_ZONE). The sticker is sized from
    the title card it sits on, so it stays in balance with any title: at most 75% of the card's width and
    60% of its height, never under 25% of the frame width, and smaller (down to 3% of the frame height)
    when the stack would not fit the safe zone. A tiny copy of the sticker sits on the picture's lower corner, left of TikTok's buttons,
    switching corners scene by scene (never within a scene: its shots keep one smooth movement), so no single
    crop of the picture removes it. A script's `sticker`
    names its own sticker ({MEDIA_DIR}/brand/sticker-<name>.png, or a path).
    Nothing here stops a run; a layout that still leaves the safe zone is only logged."""

    name = "series"
    TOP, GAP, TITLE_GAP = 0.105, 0.018, 0.033  # fractions of the frame height
    STICKER_OF_TITLE_W, STICKER_OF_TITLE_H = 0.75, 0.6  # sticker size, as a share of the title card
    STICKER_MIN_WIDTH = 0.25                             # of the frame width
    MARK_WIDTH, MARK_OPACITY = 0.157, 0.65            # the tiny mark on the picture

    def settings_for(self, s: Settings, script: Script) -> Settings:
        # No end banner: each part ends on its cliffhanger, and the banner would cover the picture.
        s = replace(_story_sticker(s, script), series_title=script.series_title or script.title,
                    series_part=script.part, hook_overlay=False, end_cta="")
        plan = self.plan(s)
        s = replace(s, caption_y=plan.caption_y / s.height)
        if not s.captions and plan.boxes[0][0] == "watermark":
            s = replace(s, watermark_y=plan.boxes[0][1], watermark_width=plan.watermark_width)
        return s

    def picture_orientation(self, s: Settings) -> str:
        return "landscape"

    def _cards(self, s: Settings, folder: Path) -> tuple[Path, Path | None]:
        title = series_label_png(s, s.series_title, folder / "series_title.png", size_ratio=0.064, max_lines=2)
        part = (series_label_png(s, f"Part {s.series_part}", folder / "series_part.png", size_ratio=0.056)
                if s.series_part else None)
        return title, part

    def _sticker(self, s: Settings, room: int, title: tuple[int, int]) -> tuple[int, int]:
        """(width, height) of the watermark above the title: the sticker sized from the title card (width,
        height) and fitted into room, or the text watermark (width 0). (0, 0) when there is none."""
        if sticker_size(s):
            aw, ah = Image.open(Path(s.watermark_image).expanduser()).size
            # 1. from the title card: as wide as 75% of it, as tall as 60% of it, whichever is smaller
            width = min(int(title[0] * self.STICKER_OF_TITLE_W), int(title[1] * self.STICKER_OF_TITLE_H * aw / ah))
            # 2. never so small it cannot be read (short titles)
            width = max(width, int(s.width * self.STICKER_MIN_WIDTH))
            # 3. the safe zone wins: smaller still when the stack would not fit
            room = max(room, int(s.height * 0.03))
            if round(ah * width / aw) > room:
                width = int(room * aw / ah)
            return max(1, width), max(1, round(ah * width / aw))
        if s.watermark_text:
            return 0, int(s.unit * 0.034 * 1.4) + 8
        return 0, 0

    def plan(self, s: Settings) -> SeriesPlan:
        H, U = s.height, s.unit
        with tempfile.TemporaryDirectory() as tmp:
            title, part = self._cards(s, Path(tmp))
            title_w, title_h = Image.open(title).size
            part_h = Image.open(part).height if part else 0
        gap, title_gap, ph = int(H * self.GAP), int(H * self.TITLE_GAP), picture_height(s)
        zone_top, _, zone_bottom, _ = SAFE_ZONE.px(s)
        if not s.captions:
            return self._centred(s, (title_w, title_h), part_h, gap, title_gap, ph, zone_top, zone_bottom)
        boxes: list[tuple[str, int, int]] = []
        y = int(H * self.TOP)
        if sticker_size(s) or s.watermark_text:
            wm_top = int(H * 0.045)
            size = sticker_size(s)
            wm_bottom = wm_top + size[1] if size else int(H * 0.045 + U * 0.034 * 1.4) + 8
            boxes.append(("watermark", wm_top, wm_bottom))
            y = max(y, wm_bottom + gap)
        title_y = y
        boxes.append(("title", title_y, title_y + title_h))
        picture_y = title_y + title_h + title_gap
        bottom = picture_y + ph
        boxes.append(("picture", picture_y, bottom))
        part_y = bottom + gap
        if part_h:
            boxes.append(("part", part_y, part_y + part_h))
            bottom = part_y + part_h
        cap_half = int((s.caption_fontsize or U * 0.085) * 0.75)
        caption_y = bottom + gap + cap_half
        boxes.append(("captions", caption_y - cap_half, caption_y + cap_half))
        _warn_outside(boxes, zone_bottom)
        return SeriesPlan(title_y, picture_y, part_y, caption_y, boxes)

    def _centred(self, s: Settings, title: tuple[int, int], part_h: int, gap: int, title_gap: int, ph: int,
                 zone_top: int, zone_bottom: int) -> SeriesPlan:
        title_h = title[1]
        stack = title_h + title_gap + ph + (gap + part_h if part_h else 0)
        mark_w, mark_h = self._sticker(s, zone_bottom - zone_top - stack - gap, title)
        block = stack + (mark_h + gap if mark_h else 0)
        y = zone_top + max(0, (zone_bottom - zone_top - block) // 2)
        boxes: list[tuple[str, int, int]] = []
        if mark_h:
            boxes.append(("watermark", y, y + mark_h))
            y += mark_h + gap
        title_y, picture_y = y, y + title_h + title_gap
        part_y = picture_y + ph + gap
        boxes += [("title", title_y, title_y + title_h), ("picture", picture_y, picture_y + ph)]
        if part_h:
            boxes.append(("part", part_y, part_y + part_h))
        _warn_outside(boxes, zone_bottom)
        return SeriesPlan(title_y, picture_y, part_y, part_y + part_h, boxes, mark_w, title[0])

    def prepare(self, s: Settings, work: Path) -> tuple[tuple[Path, Path | None, Path | None], SeriesPlan]:
        return (*self._cards(s, work), self._mark(s, work)), self.plan(s)

    def _mark(self, s: Settings, work: Path) -> Path | None:
        """The tiny, see-through copy of the sticker drawn on the picture. None without a sticker."""
        if s.captions or not sticker_size(s):
            return None
        im = Image.open(Path(s.watermark_image).expanduser()).convert("RGBA")
        width = int(s.width * self.MARK_WIDTH)
        im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
        im.putalpha(im.getchannel("A").point(lambda a: int(a * self.MARK_OPACITY)))
        dest = work / "series_mark.png"
        im.save(dest)
        return dest

    def mark_position(self, s: Settings, plan: SeriesPlan, size: tuple[int, int], scene: int) -> tuple[int, int]:
        """Lower right of the picture (left of TikTok's buttons) in even scenes, lower left in odd ones."""
        _, right, _, left = SAFE_ZONE.px(s)
        margin = int(s.width * 0.015)
        y = plan.picture_y + picture_height(s) - margin - size[1]
        x = s.width - right - margin - size[0] if scene % 2 == 0 else left + margin
        return x, y

    def segment(self, image: Path, frames: int, s: Settings,
                assets: tuple[tuple[Path, Path | None, Path | None], SeriesPlan],
                out: Path, enc: list[str], grade: str, idx: int, scene: int) -> Path:
        W, H, F = s.width, s.height, s.fps
        (title, part, mark), plan = assets
        ph = picture_height(s)
        zoom = f"min(1+0.06*on/{frames},1.06)"
        try:
            with Image.open(image) as im:
                narrow = im.width * ph < W * im.height  # narrower than the band: cropping would cut off the top
        except OSError:  # not a picture PIL reads: crop as before, and ffmpeg reports the real problem
            narrow = False
        if narrow:  # shown whole and centred, over a blurred copy of itself that fills the band
            fill = (f"[0:v]split[p0][p1];[p0]scale={2 * W}:{2 * ph}:force_original_aspect_ratio=increase,"
                    f"crop={2 * W}:{2 * ph},gblur=sigma=30,eq=brightness=-0.16[pb];"
                    f"[p1]scale={2 * W}:{2 * ph}:force_original_aspect_ratio=decrease[pf];"
                    f"[pb][pf]overlay=(W-w)/2:(H-h)/2,")
        else:
            fill = f"[0:v]scale={2 * W}:{2 * ph}:force_original_aspect_ratio=increase,crop={2 * W}:{2 * ph},"
        graph = (f"{fill}"
                 f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{ph}:fps={F},"
                 f"setsar=1{grade}[pic];"
                 f"[1:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=38,"
                 f"eq=brightness=-0.16:saturation=0.85,fps={F},setsar=1[bg];"
                 f"[bg][pic]overlay=0:{plan.picture_y}[a];"
                 f"[a][2:v]overlay=(W-w)/2:{plan.title_y}")
        still = ["-loop", "1", "-framerate", str(F)]
        inputs = ["-i", str(image), *still, "-i", str(image), *still, "-i", str(title)]
        n = 3
        if part:
            graph += f"[b];[b][{n}:v]overlay=(W-w)/2:{plan.part_y}"
            inputs += [*still, "-i", str(part)]
            n += 1
        if mark:
            x, y = self.mark_position(s, plan, Image.open(mark).size, scene)
            graph += f"[c];[c][{n}:v]overlay={x}:{y}"
            inputs += [*still, "-i", str(mark)]
        ffmpeg.run([*inputs, "-filter_complex", graph + ",format=yuv420p", *enc, "-frames:v", str(frames),
                    str(out)], label=f"segment {idx} ({self.name})")
        return out


def _warn_outside(boxes: list[tuple[str, int, int]], zone_bottom: int) -> None:
    late = [name for name, _, end in boxes if end > zone_bottom]
    if late:
        log.warning("Series layout: %s reach TikTok's bottom text area (below %dpx)", ", ".join(late), zone_bottom)


def _story_sticker(s: Settings, script: Script) -> Settings:
    """The script's own sticker, by name ({MEDIA_DIR}/brand/sticker-<name>.png) or path. Missing: logged,
    and WATERMARK_IMAGE stays."""
    name = script.sticker
    if not name:
        return s
    path = Path(name).expanduser()
    if not path.suffix:
        path = Path(s.media_dir) / "brand" / f"sticker-{name}.png"
    if path.is_file():
        return replace(s, watermark_image=str(path))
    log.warning("Story sticker '%s' not found (%s); keeping WATERMARK_IMAGE", name, path)
    return s


def picture_height(s: Settings) -> int:
    """The series picture: full width, 3:2, an even number of pixels (the encoder needs it)."""
    return round(s.width * 2 / 3 / 2) * 2


LAYOUTS: dict[str, Layout] = {layout.name: layout for layout in (Layout(), SeriesLayout())}


def get_layout(name: str) -> Layout:
    layout = LAYOUTS.get(name)
    if layout is None:
        log.warning("Unknown LAYOUT '%s' (have: %s); using full", name, ", ".join(LAYOUTS))
        return LAYOUTS["full"]
    return layout
