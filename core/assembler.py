"""Phase 7: video assembly.

render(project_id, preset=None) builds the final demo video for one preset
and returns (path, duration_s). Timing follows the guide exactly: each clip
runs from its segment's start_s to end_s; when the narration is longer than
the clip the last frame is held; when the clip is more than 1.5 s longer than
the narration the video is sped up (never above 1.5x; the narration audio is
never re-timed); if the clip is still longer, the remaining video plays with
silence. The final length is checked before encoding, and a too-long social_60s
or website_3min raises instead of writing the file.

Card and caption text is drawn with Pillow (no TextClip, no system fonts):
the bundled Inter fonts in assets/fonts/ are used for every text element,
falling back to Pillow's default font with a printed warning when missing.
FFmpeg is taken from PATH, falling back to the copy that MoviePy installs
through imageio-ffmpeg; a clear error is raised when neither exists.
"""
from core.project_lock import locked_project
import re
import shutil
import subprocess
import hashlib
import json
import math
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from moviepy import (
    AudioFileClip,
    CompositeVideoClip,
    ImageClip,
    VideoClip,
    VideoFileClip,
    concatenate_videoclips,
)
from moviepy.video.fx import FadeIn, FadeOut, MultiplySpeed

from core import storage, tts

PRESETS = ("social_60s", "website_3min", "full_walkthrough")
SIZES = {
    "social_60s": (1080, 1080),
    "website_3min": (1280, 720),
    "full_walkthrough": (1280, 720),
}
CARD_SECONDS = {
    "social_60s": (1.5, 2.0),        # shorter cards so social_60s fits 60 s
    "website_3min": (2.5, 3.0),
    "full_walkthrough": (2.5, 3.0),
}
LIMIT_SECONDS = {"social_60s": 60.0, "website_3min": 180.0, "full_walkthrough": None}
BURN_CAPTIONS = {"social_60s": True, "website_3min": True, "full_walkthrough": False}
PRESET_LABELS = {
    "social_60s": "60 seconds",
    "website_3min": "3 minutes",
    "full_walkthrough": "Full walkthrough",
}
CAPTION_WORDS = 10
LEAD_IN_S = tts.LEAD_IN_S
FPS = 30
DARK = (16, 20, 24)
MAX_SPEED = 1.5
SPEED_TOLERANCE = 1.5  # clips up to this much longer than the narration are not sped
CAPTION_BOX = (0, 0, 0, 153)  # ~60% opaque dark box behind burned captions

# Framing: recordings sit on a blue-grey gradient canvas with rounded corners
# and a soft shadow; the step tag is a pill fully above the recording and the
# burned captions sit fully below it, so nothing overlaps the recording.
REC_W, REC_H = 896, 504            # website_3min / full_walkthrough (16:9, even)
SOC_REC_W, SOC_REC_H = 1000, 562   # social_60s (as specified)
REC_RADIUS = 16
TAG_FONT_SIZE = 20
TAG_X, TAG_Y = 24, 16
TAG_GAP = 12                 # min space between the tag and the recording
CAPTION_BOTTOM_MARGIN = 16   # min space between the captions and the bottom edge
SOC_CAPTION_GAP = 24         # air gap between the recording and the caption on social
GRADIENT_TOP = (20, 26, 37)
GRADIENT_BOTTOM = (29, 39, 55)
CARD_TOP = (26, 33, 47)
CARD_BOTTOM = (17, 22, 33)
ACCENT = (91, 141, 239)
TAG_WORDS = 4               # words kept from each step instruction on the tag

_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_FONT_NAMES = {"regular": "Inter-Regular.ttf", "semibold": "Inter-SemiBold.ttf"}
_font_cache: dict = {}
_mask_cache: dict = {}


def _font(weight: str, size: int):
    """Inter from assets/fonts/, cached per weight and size; falls back to
    Pillow's default font (with a printed warning) when the file is missing."""
    key = (weight, size)
    if key not in _font_cache:
        path = _FONT_DIR / _FONT_NAMES.get(weight, "Inter-Regular.ttf")
        if path.is_file():
            _font_cache[key] = ImageFont.truetype(str(path), size)
        else:
            print(f"warning: {path.name} not found in assets/fonts/; "
                  "using the bundled default font")
            _font_cache[key] = ImageFont.load_default(size=size)
    return _font_cache[key]


# --------------------------------------------------------------------------
# FFmpeg resolution
# --------------------------------------------------------------------------

def _ffmpeg() -> str:
    """Return an ffmpeg binary: from PATH first, then the copy MoviePy
    installs through imageio-ffmpeg. Raises when neither is available."""
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as err:
        raise RuntimeError(
            "FFmpeg was not found. Install FFmpeg (the README requires "
            "`ffmpeg -version` to work) before building videos."
        ) from err


def _probe_duration(path: Path) -> float:
    """Read a media file's duration from `ffmpeg -i` (no ffprobe needed)."""
    result = subprocess.run(
        [_ffmpeg(), "-i", str(path)], capture_output=True, text=True
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", result.stderr)
    if not match:
        raise RuntimeError(
            f"Could not read the duration of {path.name}: ffmpeg gave no "
            "Duration line."
        )
    hours, minutes, seconds = (float(g) for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds


# --------------------------------------------------------------------------
# Timing rules
# --------------------------------------------------------------------------

def _fit(clip_s: float, audio_s: float) -> tuple[float, float, float]:
    """Return (segment_length, video_speed, hold_s) for one segment.

    - narration longer than the clip: hold the last frame for the difference;
    - clip more than 1.5 s longer than the narration: speed the video up to
      1.5x; if the narration still finishes first, hold its last frame;
      if the sped video is still longer, the tail plays with silence.
    - otherwise the clip plays at normal speed.
    """
    if audio_s > clip_s:
        return audio_s, 1.0, audio_s - clip_s
    gap = clip_s - audio_s
    if gap > SPEED_TOLERANCE:
        sped = clip_s / MAX_SPEED
        if audio_s > sped:
            return audio_s, MAX_SPEED, audio_s - sped
        return sped, MAX_SPEED, 0.0
    return clip_s, 1.0, 0.0


# --------------------------------------------------------------------------
# Pillow drawing (fonts, gradients, cards, tags, captions)
# --------------------------------------------------------------------------

def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int,
               stroke: int = 0) -> list[str]:
    """Greedy word wrap measured with the actual font."""
    lines: list[str] = []
    for raw in text.splitlines() or [""]:
        current = ""
        for word in raw.split():
            candidate = f"{current} {word}".strip()
            box = draw.textbbox((0, 0), candidate, font=font, stroke_width=stroke)
            if current and box[2] - box[0] > max_width:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    return lines or [""]


def _line_height(draw: ImageDraw.ImageDraw, font) -> int:
    box = draw.textbbox((0, 0), "Hg", font=font)
    return int(box[3] - box[1]) + 12


def _gradient_image(width: int, height: int, top, bottom) -> np.ndarray:
    """Vertical gradient from `top` to `bottom` as a numpy RGB frame."""
    rows = np.linspace(0.0, 1.0, height)[:, None, None]
    image = (np.array(top) * (1.0 - rows) + np.array(bottom) * rows).astype(np.uint8)
    return np.repeat(image, width, axis=1)


def _rounded_mask(size: tuple[int, int], radius: int = REC_RADIUS) -> np.ndarray:
    """L-mode alpha mask for a rounded rectangle (cached)."""
    if size not in _mask_cache:
        image = Image.new("L", size, 0)
        ImageDraw.Draw(image).rounded_rectangle(
            (0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255
        )
        _mask_cache[size] = np.asarray(image)
    return _mask_cache[size]


def _drop_shadow(size: tuple[int, int], radius: int, blur: int = 12,
                 alpha: int = 92) -> np.ndarray:
    """Blurred rounded-rect shadow, padded by `blur` so it can be pasted
    directly at the recording's position."""
    width, height = size
    shadow = Image.new("RGBA", (width + 2 * blur, height + 2 * blur), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (blur, blur, blur + width - 1, blur + height - 1),
        radius=radius, fill=(0, 0, 0, alpha),
    )
    return np.asarray(shadow.filter(ImageFilter.GaussianBlur(blur)))


def _frame_canvas(width: int, height: int, rec_w: int, rec_h: int,
                  rec_x: int, rec_y: int) -> np.ndarray:
    """Gradient canvas with the recording's drop shadow pre-placed (RGBA)."""
    canvas = Image.fromarray(_gradient_image(width, height, GRADIENT_TOP,
                                             GRADIENT_BOTTOM)).convert("RGBA")
    shadow = Image.fromarray(_drop_shadow((rec_w, rec_h), REC_RADIUS))
    blur = (shadow.size[0] - rec_w) // 2
    canvas.paste(shadow, (rec_x - blur, rec_y + 10 - blur), shadow)
    return np.asarray(canvas)


def _card_image(main_text: str, width: int, height: int, *, subtitle: str = "",
                main_size: int = 0, accent_width: int = 110) -> np.ndarray:
    """Gradient card: main text in semibold, a thin accent line and an
    optional regular-weight subtitle line, all centred."""
    if not main_size:
        main_size = 64 if width >= 1080 else 52
    canvas = Image.fromarray(_gradient_image(width, height, CARD_TOP, CARD_BOTTOM))
    draw = ImageDraw.Draw(canvas)
    main_font = _font("semibold", main_size)
    sub_font = _font("regular", 26)
    lines = _wrap_text(draw, main_text, main_font, width - 200)
    main_h = _line_height(draw, main_font)
    sub_h = _line_height(draw, sub_font)
    gap = 26
    block_h = main_h * len(lines) + gap + 4
    if subtitle:
        block_h += gap + sub_h
    y = (height - block_h) // 2
    for line in lines:
        box = draw.textbbox((0, 0), line, font=main_font)
        draw.text(((width - (box[2] - box[0])) / 2 - box[0], y), line,
                  fill="white", font=main_font)
        y += main_h
    y += gap
    draw.rounded_rectangle(
        ((width - accent_width) // 2, y, (width + accent_width) // 2, y + 4),
        radius=2, fill=ACCENT,
    )
    y += 4
    if subtitle:
        y += gap
        box = draw.textbbox((0, 0), subtitle, font=sub_font)
        draw.text(((width - (box[2] - box[0])) / 2 - box[0], y), subtitle,
                  fill=(205, 212, 224), font=sub_font)
    return np.asarray(canvas)


_FUNCTION_WORDS = {"the", "a", "an", "into", "for", "to", "in", "of", "on",
                   "at", "with", "and", "or", "from", "by", "as", "up", "out"}
_COMPOUND_PARTICLES = {"in", "up", "out", "on", "off", "over"}


def _short_instruction(instruction: str, max_words: int = TAG_WORDS) -> str:
    """At most `max_words` words of a step instruction, ending on a natural
    content word: a leading article right after the first word is dropped
    ("Click the Website Redesign" -> "Click Website Redesign"), trailing
    function words are dropped (keeping a "Sign in"-style particle), and no
    ellipsis or mid-phrase cut is ever produced."""
    words = (instruction or "").split()[:max_words]
    particle = None
    while words and words[-1].rstrip(" ,.;:").lower() in _FUNCTION_WORDS:
        last = words[-1].rstrip(" ,.;:").lower()
        if particle is None and last in _COMPOUND_PARTICLES:
            particle = words[-1].rstrip(" ,.;:")
        words.pop()
    if not words:
        return ""
    if len(words) >= 2 and words[1].lower() in ("the", "a", "an"):
        words.pop(1)
        if particle:
            words.append(particle)  # "Click Sign in" keeps its particle
    if not words:
        return ""
    last = words[-1].rstrip(" ,.;:")
    return " ".join(words[:-1] + [last])


def _step_tag_height() -> int:
    """Height of the single-line step tag pill at TAG_FONT_SIZE."""
    font = _font("semibold", TAG_FONT_SIZE)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    box = probe.textbbox((0, 0), "Hg", font=font)
    height = int(box[3] - box[1]) + 10 + 2 * 7
    return height + (height % 2)


def _caption_area_height(font_size: int) -> int:
    """Height reserved for a two-line caption at `font_size` (even)."""
    font = _font("semibold", font_size)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    height = _line_height(probe, font) * 2 + 2 * 14
    return height + (height % 2)


def _step_tag(step_num: int, total_steps: int, instruction: str,
              max_width: int = 560) -> tuple[np.ndarray, int, int]:
    """Small rounded pill "Step N of M · short name" (RGBA, even size)."""
    font = _font("semibold", TAG_FONT_SIZE)
    base = f"Step {step_num} of {total_steps}"
    words = _short_instruction(instruction).split()
    short = _short_instruction(instruction)
    while words:
        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        box = probe.textbbox((0, 0), f"{base} · {short}", font=font)
        if box[2] - box[0] <= max_width:
            break
        words.pop()
        short = " ".join(words)
    label = f"{base} · {short}" if short else base
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    box = probe.textbbox((0, 0), label, font=font)
    line_h = int(box[3] - box[1]) + 10
    pad_x, pad_y = 16, 7
    tag_w = (box[2] - box[0]) + 2 * pad_x
    tag_w += tag_w % 2
    tag_h = line_h + 2 * pad_y
    tag_h += tag_h % 2
    image = Image.new("RGBA", (tag_w, tag_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, tag_w - 1, tag_h - 1), radius=tag_h // 2,
                           fill=(15, 20, 28, 205))
    box = draw.textbbox((0, 0), label, font=font)
    draw.text(((tag_w - (box[2] - box[0])) / 2 - box[0],
               (tag_h - (box[3] - box[1])) / 2 - box[1]), label,
              fill="white", font=font)
    return np.asarray(image), tag_w, tag_h


def _caption_image(lines: list[str], font_size: int, pad: int = 14) -> tuple[np.ndarray, int, int]:
    """Caption strip sized to the text: semibold white text on a ~60% opaque
    dark box with rounded corners and no outline. Even width and height."""
    font = _font("semibold", font_size)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    widths = []
    for line in lines:
        box = probe.textbbox((0, 0), line, font=font)
        widths.append(box[2] - box[0])
    line_h = _line_height(probe, font)
    box_w = max(widths) + 2 * pad
    box_h = line_h * len(lines) + 2 * pad
    box_w += box_w % 2  # even output dimensions everywhere
    box_h += box_h % 2
    image = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, box_w - 1, box_h - 1), radius=8, fill=CAPTION_BOX)
    y = pad
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        x = (box_w - (box[2] - box[0])) / 2 - box[0]
        draw.text((x, y), line, font=font, fill="white")
        y += line_h
    return np.asarray(image), box_w, box_h


def _last_sentence(text: str) -> str:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return parts[-1] if parts else text.strip()


# --------------------------------------------------------------------------
# Captions
# --------------------------------------------------------------------------

def _srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _preferred_break(line: list[str]) -> int:
    """How many words the current line may keep when a break is forced:
    the last sentence end first, then the last comma, then any word."""
    for index in range(len(line) - 1, -1, -1):
        if line[index].endswith((".", "!", "?", "…")):
            return index + 1
    for index in range(len(line) - 1, -1, -1):
        if line[index].endswith(","):
            return index + 1
    return len(line)


def _caption_lines(narration: str, font, max_width: int) -> list[str]:
    """Split narration into display lines, keeping every character (breaks
    fall exactly on the whitespace, so punctuation stays attached to the
    word before the break). A line is at most CAPTION_WORDS words and at most
    max_width px wide, measured with the actual font; breaks prefer sentence
    ends, then commas, then plain word breaks."""
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))

    def width_of(text: str) -> int:
        box = probe.textbbox((0, 0), text, font=font)
        return box[2] - box[0]

    words = narration.split()
    lines: list[str] = []
    line: list[str] = []
    for word in words:
        candidate = line + [word]
        too_wide = width_of(" ".join(candidate)) > max_width
        if line and (len(candidate) > CAPTION_WORDS or too_wide):
            keep = _preferred_break(line)
            lines.append(" ".join(line[:keep]))
            line = line[keep:]
        line.append(word)
    if line:
        lines.append(" ".join(line))
    return lines


def _caption_entries(lines: list[str]) -> list[list[str]]:
    """Group display lines into caption blocks of at most two lines; a
    trailing block of one or two words is absorbed into the previous one so a
    caption never stands alone nearly empty."""
    entries: list[list[str]] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            entries.append([lines[index], lines[index + 1]])
            index += 2
        else:
            entries.append([lines[index]])
            index += 1
    if len(entries) >= 2 and len(entries[-1]) == 1 and len(entries[-1][0].split()) <= 2:
        orphan = entries.pop()[0]
        previous = entries[-1]
        if len(previous) == 1:
            previous.append(orphan)
        else:
            first, second = previous
            entries[-1] = [first]
            entries.append([second, orphan])
    return entries


def _build_caption_windows(segments: list[dict], fits: list[dict],
                           title_s: float, font, max_width: int) -> list[dict]:
    """Caption blocks spread evenly across each segment's narration time,
    offset by the title card, starting after the lead-in silence. Each window
    is at most two display lines; the same blocks feed captions.srt."""
    windows: list[dict] = []
    offset = title_s
    for segment, fit in zip(segments, fits):
        entries = _caption_entries(
            _caption_lines(segment.get("narration") or "", font, max_width)
        )
        narration_s = fit["narration_s"]
        n_entries = max(len(entries), 1)
        start = offset + LEAD_IN_S
        for entry in entries:
            end = start + narration_s / n_entries
            windows.append({
                "start": start,
                "end": end,
                "text": "\n".join(entry),
            })
            start = end
        offset += fit["length"]
    return windows


def _write_srt(windows: list[dict], path: Path) -> None:
    lines = []
    for index, window in enumerate(windows, start=1):
        lines.append(str(index))
        lines.append(f"{_srt_time(window['start'])} --> {_srt_time(window['end'])}")
        lines.append(window["text"])
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------

def _hold_to(clip, target: float):
    """Extend a clip to `target` seconds by holding its last frame."""
    clip = clip.with_fps(FPS)
    gap = target - clip.duration
    if gap <= 0.02:
        return clip
    last = clip.get_frame(max(0.0, clip.duration - 1.0 / FPS))
    freeze = ImageClip(last).with_duration(gap).with_fps(FPS)
    return concatenate_videoclips([clip, freeze], method="chain")


def _framed_recording(part, canvas: np.ndarray, x: int, y: int,
                      radius: int = REC_RADIUS):
    """Wrap a segment's clip in the gradient canvas with rounded corners and
    the pre-placed shadow, composited in numpy (MoviePy's own mask compositing
    is unreliable for static images in this version). Returns a full-frame
    clip with the same duration and audio as `part`."""
    rec_h, rec_w = part.h, part.w
    mask = _rounded_mask((rec_w, rec_h), radius)[..., None].astype(np.float32) / 255.0
    rgb = np.asarray(canvas, dtype=np.float32)[..., :3]

    def frame_func(t):
        img = part.get_frame(t).astype(np.float32)
        out = rgb.copy()
        region = out[y:y + rec_h, x:x + rec_w]
        out[y:y + rec_h, x:x + rec_w] = img * mask + region * (1.0 - mask)
        return out.astype(np.uint8)

    framed = VideoClip(frame_func, duration=part.duration).with_fps(FPS)
    if part.audio is not None:
        framed = framed.with_audio(part.audio)  # narration never re-timed
    return framed


def _build_video(project_id: str, preset: str):
    """Build the full timeline for an approved script.

    Returns (base, windows, audio_clips, source): the caller owns closing the
    audio clips and the recording reader after use. Raises ValueError for
    unapproved scripts or an unknown preset, and RuntimeError when the preset
    would exceed its length limit (no file is written in that case), the
    recording is missing, or a caption block would be larger than the frame.
    Media handles are released automatically if the build fails."""
    project = storage.read_project(project_id)
    script = storage.read_script(project_id)
    status = script.get("status")
    if status != "approved":
        raise ValueError(
            f"Script status is {status!r}: approve every segment and set script "
            "status to \"approved\" before building the video."
        )
    segments = script.get("segments") or []
    if not segments:
        raise ValueError(f"Project {project_id!r} script.json has no segments.")
    for segment in segments:
        if not segment.get("approved"):
            raise ValueError(
                f"Segment {segment.get('segment_id')} is not approved: approve "
                "every segment before building the video."
            )
    if preset not in PRESETS:
        raise ValueError(
            f"Unknown preset {preset!r}: choose one of {', '.join(PRESETS)}."
        )
    width, height = SIZES[preset]
    title_s, closing_s = CARD_SECONDS[preset]
    limit_s = LIMIT_SECONDS[preset]

    recording = storage.project_path(project_id) / "recording" / "video.webm"
    if not recording.is_file():
        raise RuntimeError(
            f"No recording found at {recording.relative_to(storage.project_path(project_id))}: "
            "record the demo before building a video."
        )

    last_end = max(float(s.get("end_s", float(s.get("start_s", 0.0)))) for s in segments)
    recording_s = _probe_duration(recording)
    if recording_s + 0.25 < last_end:
        raise RuntimeError(
            f"The recording is {recording_s:.1f}s long but the last step ends at "
            f"{last_end:.1f}s; record the demo again."
        )

    manifest = tts.make_voiceover(project_id)
    audio_s = {entry["segment_id"]: float(entry["duration_s"]) for entry in manifest}

    fits: list[dict] = []
    for segment in segments:
        segment_id = segment["segment_id"]
        if segment_id not in audio_s:
            raise RuntimeError(
                f"Missing voiceover duration for segment {segment_id} in "
                "audio/manifest.json."
            )
        start_s = float(segment.get("start_s", 0.0))
        end_s = float(segment.get("end_s", start_s))
        clip_s = max(end_s - start_s, 0.05)
        length, speed, hold_s = _fit(clip_s, audio_s[segment_id])
        fits.append({
            "segment_id": segment_id, "start_s": start_s, "end_s": end_s,
            "clip_s": clip_s, "audio_s": audio_s[segment_id],
            "narration_s": max(audio_s[segment_id] - LEAD_IN_S, 0.0),
            "length": length, "speed": speed, "hold_s": hold_s,
        })

    total_s = title_s + sum(f["length"] for f in fits) + closing_s
    if limit_s is not None and total_s >= limit_s:
        raise RuntimeError(
            f"The {preset} video would be {total_s:.1f}s long, which is "
            f"{total_s - limit_s:.1f}s over the {limit_s:.0f}s limit. Shorten the "
            "narration or record shorter steps, then try again."
        )

    source = None
    audio_clips: list = []
    try:
        try:
            source = VideoFileClip(str(recording)).without_audio()
        except Exception as err:  # clear error for a broken or unreadable recording
            raise RuntimeError(
                f"Could not open the recording at {recording.name}: {err}"
            ) from err
        title_text = project.get("demo_name") or "Product demo"
        subtitle = (
            f"{str(script.get('audience', '')).replace('_', ' ').title()} · "
            f"{PRESET_LABELS[preset]}"
        )
        closing_text = _last_sentence(segments[-1].get("narration") or "")

        steps_by_id = {}
        try:
            steps_by_id = {
                int(s["step_id"]): s.get("instruction", "")
                for s in storage.read_steps(project_id)
            }
        except (FileNotFoundError, KeyError, TypeError):
            steps_by_id = {}

        clips: list = []
        clips.append(
            ImageClip(_card_image(title_text, width, height, subtitle=subtitle))
            .with_duration(title_s).with_fps(FPS)
            .with_effects([FadeIn(0.3), FadeOut(0.3)])
        )
        tag_y = TAG_Y
        caption_area = None
        rec_top = TAG_Y + _step_tag_height() + TAG_GAP  # tag sits fully above
        if preset == "social_60s":
            rec_w, rec_h, rec_x = SOC_REC_W, SOC_REC_H, (width - SOC_REC_W) // 2
            # the whole group (tag, recording, caption area) is centred
            # vertically, so the recording never jumps between captions
            gap = SOC_CAPTION_GAP
            tag_h = _step_tag_height()
            caption_area = _caption_area_height(40)
            group_h = tag_h + gap + rec_h + gap + caption_area
            group_top = (height - group_h) // 2
            tag_y = group_top
            rec_top = group_top + tag_h + gap
        else:
            rec_w, rec_h, rec_x = REC_W, REC_H, (width - REC_W) // 2
        canvas = _frame_canvas(width, height, rec_w, rec_h, rec_x, rec_top)

        overlays: list = []
        cursor = title_s
        for index, (segment, fit) in enumerate(zip(segments, fits), start=1):
            part = source.subclipped(fit["start_s"], fit["end_s"])
            if fit["speed"] > 1.0:  # speed the video only; narration audio stays as is
                part = part.with_effects([MultiplySpeed(fit["speed"])])
            part = _hold_to(part, fit["length"])
            wav = storage.project_path(project_id) / "audio" / f"seg_{fit['segment_id']:02d}.wav"
            narration = AudioFileClip(str(wav))
            audio_clips.append(narration)
            part = part.with_audio(narration)
            framed = _framed_recording(
                part.resized((rec_w, rec_h)), canvas, rec_x, rec_top,
            )
            clips.append(framed)

            tag, _, _ = _step_tag(
                index, len(segments), steps_by_id.get(segment.get("step_id"), "")
            )
            overlays.append(
                ImageClip(tag)
                .with_start(cursor).with_duration(fit["length"])
                .with_position((TAG_X, tag_y)).with_fps(FPS)
            )
            cursor += fit["length"]

        clips.append(
            ImageClip(_card_image(closing_text, width, height, main_size=48))
            .with_duration(closing_s).with_fps(FPS)
            .with_effects([FadeIn(0.3), FadeOut(0.3)])
        )

        font_size = 40 if preset == "social_60s" else 30
        windows = _build_caption_windows(
            segments, fits, title_s, _font("semibold", font_size), width - 80
        )
        base = concatenate_videoclips(clips, method="chain")

        if BURN_CAPTIONS[preset]:
            for window in windows:
                lines = window["text"].split("\n")
                frame, cap_w, cap_h = _caption_image(lines, font_size)
                if cap_w > width or cap_h > height:
                    raise RuntimeError(
                        f"Caption block {cap_w}x{cap_h} exceeds the {width}x{height} "
                        f"frame: {window['text']!r}"
                    )
                x = (width - cap_w) // 2
                band_top = rec_top + rec_h  # below the framed recording
                if preset == "social_60s":
                    if cap_h > caption_area:
                        raise RuntimeError(
                            f"Caption block {cap_h}px is taller than the "
                            f"{caption_area}px caption area."
                        )
                    y = band_top + SOC_CAPTION_GAP + (caption_area - cap_h) // 2
                else:
                    band = height - CAPTION_BOTTOM_MARGIN - band_top
                    if cap_h > band:
                        raise RuntimeError(
                            f"Caption block {cap_h}px tall does not fit in the "
                            f"{band}px band below the recording."
                        )
                    y = band_top + (band - cap_h) // 2
                overlays.append(
                    ImageClip(frame)
                    .with_duration(window["end"] - window["start"])
                    .with_start(window["start"])
                    .with_position((x, y))
                    .with_fps(FPS)
                )

        if overlays:
            base = CompositeVideoClip([base, *overlays], size=(width, height),
                                      bg_color=DARK)

    except BaseException:
        for clip in audio_clips:  # release media on failure only
            clip.close()
        if source is not None:
            source.close()
        raise
    return base, windows, audio_clips, source


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _probe_output(path: Path) -> float:
    probe = shutil.which('ffprobe')
    if not probe:
        raise RuntimeError('Install FFmpeg including ffprobe and add ffprobe to PATH to validate rendered videos; imageio-ffmpeg alone may not provide ffprobe.')
    result = subprocess.run([probe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f'ffprobe failed: {result.stderr}')
    try:
        data = json.loads(result.stdout)
        kinds = {s.get('codec_type') for s in data['streams']}
        duration = float(data['format']['duration'])
        if not {'video', 'audio'}.issubset(kinds) or not math.isfinite(duration) or duration <= 0:
            raise ValueError('missing streams or invalid duration')
        return duration
    except (AttributeError, KeyError, TypeError, ValueError) as err:
        raise RuntimeError('Invalid encoded video: missing audio/video streams or duration') from err


def verify_render_manifest(output: Path, preset: str) -> bool:
    """Check marker, schema, canonical paths and hashes; legacy outputs are unverified."""
    output = Path(output)
    try:
        if (output / '.render-publishing').exists() or preset not in PRESETS:
            return False
        manifest = json.loads((output / 'render_manifest.json').read_text(encoding='utf-8'))
        if manifest['schema_version'] != 1:
            return False
        entry = manifest['presets'][preset]
        if entry['video'] != f'demo_{preset}.mp4' or entry['captions'] != f'captions_{preset}.srt':
            return False
        if not isinstance(entry['audience'], str) or not entry['audience']:
            return False
        if not re.fullmatch(r'[0-9a-f]{64}', entry['script_sha256']):
            return False
        duration = entry['duration_s']
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
            return False
        return all(_sha(output / entry[k]) == entry[k + '_sha256'] for k in ('video', 'captions')) and not (output / '.render-publishing').exists()
    except (OSError, ValueError, KeyError, TypeError):
        return False


@contextmanager
def _render_lock(output: Path):
    # The persistent lock file is never removed: OS locks are released on crash.
    lock = (output / '.render.lock').open('a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as err:
                raise RuntimeError('A render is already in progress') from err
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as err:
                raise RuntimeError('A render is already in progress') from err
        try:
            yield
        finally:
            if os.name == 'nt':
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    finally:
        lock.close()


def _clear_marker(output: Path, marker: Path):
    # Remove the visible marker atomically before deleting its recovery data.
    # A crash during cleanup then cannot strand a half-deleted journal.
    trash = Path(tempfile.mkdtemp(prefix='.render-cleanup-', dir=output))
    trash.rmdir()
    marker.rename(trash)
    shutil.rmtree(trash, ignore_errors=True)


def _recover(output: Path):
    marker = output / '.render-publishing'
    if not marker.exists():
        return
    journal = json.loads((marker / 'journal.json').read_text(encoding='utf-8'))
    allowed = {'captions.srt', 'render_manifest.json'} | {f'{prefix}_{p}.{ext}' for p in PRESETS for prefix, ext in (('demo', 'mp4'), ('captions', 'srt'))}
    if not isinstance(journal, dict) or not set(journal).issubset(allowed) or not all(type(v) is bool for v in journal.values()):
        raise RuntimeError('Invalid render recovery journal; manual recovery required')
    for name, existed in journal.items():
        target = output / name
        if existed:
            shutil.copyfile(marker / name, target)
        else:
            target.unlink(missing_ok=True)
    _clear_marker(output, marker)


def _publish(output: Path, staged: Path, names: list[str]):
    # Backups and complete journal are prepared before the marker appears.
    backup = Path(tempfile.mkdtemp(prefix='.render-backup-', dir=output))
    marker = output / '.render-publishing'
    try:
        journal = {}
        for name in names:
            target = output / name
            journal[name] = target.exists()
            if journal[name]:
                shutil.copyfile(target, backup / name)
        (backup / 'journal.json').write_text(json.dumps(journal), encoding='utf-8')
        backup.rename(marker)
        try:
            for name in names:
                os.replace(staged / name, output / name)
            _clear_marker(output, marker)
        except BaseException:
            if marker.exists():
                _recover(output)
            raise
    finally:
        if backup.exists():
            shutil.rmtree(backup)


@locked_project
def render(project_id: str, preset: str | None = None) -> tuple[str, float]:
    """Stage, validate and transactionally publish a preset and its captions."""
    if preset is None:
        preset = storage.read_brief(project_id).get('preset')
    if preset not in PRESETS:
        raise ValueError(f"Unknown preset {preset!r}: choose one of {', '.join(PRESETS)}.")
    project = storage.project_path(project_id)
    output = project / 'output'
    output.mkdir(parents=True, exist_ok=True)
    with _render_lock(output):
        _recover(output)
        script_path = project / 'script.json'
        script_bytes = script_path.read_bytes()
        script = json.loads(script_bytes)
        if script.get('status') != 'approved' or not isinstance(script.get('audience'), str) or not script['audience']:
            raise ValueError('An approved script with an audience is required')
        script_hash = hashlib.sha256(script_bytes).hexdigest()
        manifest_path = output / 'render_manifest.json'
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            if manifest.get('schema_version') != 1 or not isinstance(manifest.get('presets'), dict):
                raise RuntimeError('Invalid render manifest')
        else:
            manifest = {'schema_version': 1, 'presets': {}}
        with tempfile.TemporaryDirectory(prefix='.render-stage-', dir=output) as stage_name:
            stage = Path(stage_name)
            video = f'demo_{preset}.mp4'
            captions = f'captions_{preset}.srt'
            base, windows, audio_clips, source = _build_video(project_id, preset)
            try:
                _write_srt(windows, stage / captions)
                if not (stage / captions).read_text(encoding='utf-8').strip():
                    raise RuntimeError('Rendered captions are empty; output not published')
                shutil.copyfile(stage / captions, stage / 'captions.srt')
                base.write_videofile(str(stage / video), fps=FPS, codec='libx264', audio_codec='aac',
                                     preset='veryfast', pixel_format='yuv420p',
                                     temp_audiofile=str(stage / 'temp_audio.m4a'),
                                     ffmpeg_params=['-movflags', '+faststart'], logger=None)
            finally:
                for clip in audio_clips:
                    clip.close()
                if source is not None:
                    source.close()
            duration = _probe_output(stage / video)
            if _sha(script_path) != script_hash:
                raise RuntimeError('Script changed during rendering; output not published')
            manifest['presets'][preset] = {
                'video': video, 'video_sha256': _sha(stage / video),
                'captions': captions, 'captions_sha256': _sha(stage / captions),
                'script_sha256': script_hash, 'audience': script['audience'], 'duration_s': duration,
            }
            (stage / 'render_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            _publish(output, stage, ['captions.srt', video, captions, 'render_manifest.json'])
    return f'output/{video}', round(duration, 2)
