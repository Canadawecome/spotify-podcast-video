"""Render one Popcorn Movie / Zyphx hybrid test with open helpers."""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from open_popcorn_plugins import ReframeSpec, cinematic_detail, karaoke_ass, reframe_9x16, white_flash


def render(source: Path, audio: Path, output: Path, workdir: Path) -> None:
    workdir.mkdir(parents=True, exist_ok=True)
    ass = workdir / "popcorn_plugin.ass"
    ass.write_text(karaoke_ass(
        width=1080,
        height=1920,
        lines=[
            (0.05, 1.35, "POV: THE OPENING STRIKE", True),
            (1.60, 2.85, "READ THE MOVE", False),
            (3.80, 5.30, "NO ROOM TO RESET", True),
            (6.25, 8.85, "IMPACT MODE", True),
        ],
        size=82,
    ), encoding="utf-8-sig")
    visual = ",".join([
        "fps=25",
        reframe_9x16(ReframeSpec(width=1080, height=1920, zoom=1.08, x=.5, y=.5)),
        cinematic_detail(contrast=1.05, saturation=1.08, sharpen=.32),
        white_flash(frame=50, radius=2, strength=.08),
        white_flash(frame=125, radius=2, strength=.08),
        "ass=popcorn_plugin.ass",
        "scale=2160:3840:flags=lanczos",
        "format=yuv420p",
    ])
    cmd = [
        "ffmpeg", "-y", "-v", "error", "-i", str(source), "-i", str(audio),
        "-filter_complex", f"[0:v]{visual}[v]",
        "-map", "[v]", "-map", "1:a:0", "-af", "volume=6dB,alimiter=limit=0.95:attack=5:release=50",
        "-c:v", "libx264", "-crf", "16", "-preset", "medium",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", str(output),
    ]
    subprocess.run(cmd, cwd=workdir, check=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workdir", type=Path, required=True)
    args = parser.parse_args()
    render(args.source.resolve(), args.audio.resolve(), args.output.resolve(), args.workdir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

