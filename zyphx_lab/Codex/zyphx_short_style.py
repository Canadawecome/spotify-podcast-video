"""Portable planner for Zyphx-style movie Shorts.

It produces a reviewable plan only. Rendering stays in the existing FFmpeg or
After Effects adapters, and no third-party plugin or network asset is executed.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Mapping


NATIVE_PLUGIN_STACK = {
    "rotational_zoom": ["S_BlurMoCurves", "JerryFlow V2", "CC Wide Time", "Radial Blur"],
    "glow_dissolve_text": ["Animation Composer Ease Scale Randomly 2", "S_TextureWeave", "Trapcode Shine", "Deep Glow 2", "Bevel Alpha", "Turbulent Displace", "S_DissolveSpeckle"],
    "comic_text_box": ["Turbulent Displace", "Drop Shadow", "Track Matte", "Comic Dot PNG"],
}

OPEN_STACK = {
    "rotational_zoom": ["OpenCV affine warp", "custom cubic easing", "ffmpeg zoompan", "I420 motion blur"],
    "glow_dissolve_text": ["Pillow glyph masks", "OpenCV texture weave", "numpy radial light", "particle mask dissolve"],
    "comic_text_box": ["Pillow rectangles", "OpenCV displacement", "SVG mask", "halftone PNG generator"],
}

SFX_ROLES = {
    "machine": ["machine/robotstep.mp3", "machine/hydraulic.mp3", "machine/servo.mp3"],
    "impact": ["impact/powerstop.mp3", "impact/piledriver.mp3", "impact/weight.mp3"],
    "movement": ["whoosh/jetwake.mp3", "whoosh/rushin.mp3", "whoosh/warp.mp3"],
    "power": ["electric/arc.mp3", "electric/magpulse.mp3", "weapon/heavyblast.mp3"],
    "tension": ["tension/dreadbed.mp3", "rise/dreadrise.mp3", "bass/gravity.mp3"],
}


def _num(scene: Mapping[str, Any], key: str, default: float) -> float:
    try:
        return max(1.0, float(scene.get(key, default)))
    except (TypeError, ValueError):
        return default


def build_short_plan(scene: Mapping[str, Any]) -> dict[str, Any]:
    duration = _num(scene, "duration_seconds", 59.0)
    outro = min(6.0, max(4.0, duration * 0.09))
    body_end = max(10.0, duration - outro)
    title = str(scene.get("title", "Movie highlight"))
    return {
        "engine": "zyphx-short-style-planner",
        "version": "0.1",
        "review_required": True,
        "safety": {"media_written": False, "plugins_executed": False, "network_assets_downloaded": False},
        "duration_seconds": duration,
        "story": [
            {"id": "hook", "start": 0.0, "end": min(5.0, body_end), "purpose": "premise in one readable idea", "sound": "dialogue_or_foley_first"},
            {"id": "setup", "start": min(5.0, body_end), "end": round(body_end * 0.55, 3), "purpose": "preserve dialogue and reaction"},
            {"id": "escalation", "start": round(body_end * 0.55, 3), "end": round(body_end, 3), "purpose": "shorter cuts and rising sound"},
            {"id": "beat_outro", "start": round(body_end, 3), "end": duration, "purpose": "4 to 6 second beat montage", "sound": "drop_and_cut_onsets"},
        ],
        "text": {"hook": "short headline or POV", "dialogue": "phrase-level captions", "reaction": "parenthetical caption when needed", "watermark": "ZYPHX in the outro"},
        "audio": {"source_dialogue": True, "music_gain_db": -26, "duck_dialogue_db": -6, "sfx_roles": SFX_ROLES, "target_loudness": -14, "true_peak_db": -1.5},
        "effects": {"native_plugin_stack": NATIVE_PLUGIN_STACK, "open_source_stack": OPEN_STACK},
        "scene": {"title": title, **scene},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan a Zyphx-style Short without rendering")
    parser.add_argument("--scene-json", required=True)
    args = parser.parse_args()
    try:
        scene = json.loads(args.scene_json)
    except json.JSONDecodeError:
        scene = {"title": args.scene_json}
    if not isinstance(scene, Mapping):
        raise SystemExit("scene-json must be an object")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build_short_plan(scene), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
