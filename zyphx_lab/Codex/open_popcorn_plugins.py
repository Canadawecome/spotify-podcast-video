"""Open-source effect helpers for the Popcorn Movie / Zyphx hybrid recipe.

The helpers return FFmpeg filter fragments and ASS text. They do not call
After Effects, proprietary plug-ins, or network services. A renderer can use
them after validating the media and the edit plan.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class ReframeSpec:
    width: int = 1080
    height: int = 1920
    zoom: float = 1.08
    x: float = 0.5
    y: float = 0.5


def reframe_9x16(spec: ReframeSpec = ReframeSpec()) -> str:
    """Create a center-safe 9:16 crop with a mild digital punch-in."""
    if spec.width <= 0 or spec.height <= 0:
        raise ValueError("width and height must be positive")
    if not 0.0 <= spec.x <= 1.0 or not 0.0 <= spec.y <= 1.0:
        raise ValueError("focus coordinates must be normalized")
    if not 1.0 <= spec.zoom <= 1.25:
        raise ValueError("zoom must stay between 1.0 and 1.25")
    return (
        f"scale={spec.width}:{spec.height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={spec.width}:{spec.height}:x='clip((iw-{spec.width})*{spec.x},0,iw-{spec.width})':"
        f"y='clip((ih-{spec.height})*{spec.y},0,ih-{spec.height})',"
        f"scale=iw*{spec.zoom}:ih*{spec.zoom}:flags=lanczos,"
        f"crop={spec.width}:{spec.height}:(iw-{spec.width})/2:(ih-{spec.height})/2,setsar=1"
    )


def cinematic_detail(*, contrast: float = 1.05, saturation: float = 1.08,
                     sharpen: float = 0.32) -> str:
    """Approximate cold-steel / teal-orange detail pass with safe sharpening."""
    if not 0.85 <= contrast <= 1.25:
        raise ValueError("contrast is outside the safe range")
    if not 0.85 <= saturation <= 1.35:
        raise ValueError("saturation is outside the safe range")
    if not 0.0 <= sharpen <= 0.8:
        raise ValueError("sharpen is outside the safe range")
    return f"eq=contrast={contrast}:saturation={saturation},unsharp=5:5:{sharpen}:5:5:{sharpen/2:.3f}"


def white_flash(*, frame: int, radius: int = 2, strength: float = 0.08) -> str:
    """Return a one-beat white flash expression for an FFmpeg graph."""
    if frame < 0 or radius < 1 or not 0.0 <= strength <= 0.4:
        raise ValueError("invalid flash parameters")
    return f"eq=brightness={strength}:enable='between(n,{frame-radius},{frame+radius})'"


def karaoke_ass(*, width: int, height: int, lines: Iterable[tuple[float, float, str, bool]],
                font: str = "Arial", size: int | None = None) -> str:
    """Build a compact ASS subtitle track with accent words per line."""
    if width <= 0 or height <= 0:
        raise ValueError("canvas size must be positive")
    size = size or max(28, round(height * 0.044))

    def stamp(seconds: float) -> str:
        if seconds < 0:
            raise ValueError("subtitle time cannot be negative")
        whole = int(seconds)
        centis = round((seconds - whole) * 100)
        if centis == 100:
            whole, centis = whole + 1, 0
        return f"{whole // 3600}:{whole // 60 % 60:02}:{whole % 60:02}.{centis:02}"

    out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}",
        f"PlayResY: {height}", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: Popcorn,{font},{size},&H00FFFFFF,&H00FFFFFF,&H70000000,&H30000000,-1,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]
    for index, (start, end, text, accent) in enumerate(lines):
        color = r"\c&H56D8FF&" if accent else ""
        safe = text.replace("{", "(").replace("}", ")").replace("\n", r"\N")
        if index == 0:
            placement = fr"\an8\pos({width // 2},{round(height * .10)})"
        elif index % 3 == 0:
            placement = fr"\an8\pos({width // 2},{round(height * .10)})"
        else:
            placement = fr"\an2\pos({width // 2},{round(height * .78)})"
        out.append(f"Dialogue: 0,{stamp(start)},{stamp(end)},Popcorn,,0,0,0,,{{{placement}\\fad(35,95){color}}}{safe}")
    return "\n".join(out) + "\n"


def plugin_stack() -> dict[str, list[str]]:
    """Expose the open-source replacement stack for the recipe planner."""
    return {
        "reframe": ["FFmpeg scale/crop", "MediaPipe or YOLO subject tracking", "OpenCV affine pan"],
        "detail": ["Real-ESRGAN-video or SeedVR2", "FFmpeg lanczos", "FFmpeg unsharp", "OpenColorIO"],
        "text": ["ASS/FFmpeg", "Pillow glyph masks", "OpenCV glow"],
        "transition": ["FFmpeg eq flash", "gblur", "zoompan", "I420 motion blur"],
        "audio": ["FFmpeg loudnorm", "sidechaincompress", "librosa onset markers", "local SFX"],
    }

