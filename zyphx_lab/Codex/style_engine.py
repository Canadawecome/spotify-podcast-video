"""Research recipe engine for the Zyphx Editing Lab.

This module plans an edit from scene metadata. It never opens After Effects,
executes project files, downloads assets, or modifies media. The output is a
portable JSON plan that an adapter can validate before a renderer is invoked.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

HERE = Path(__file__).resolve().parent.parent
RECIPE_PATH = HERE / "Dữ liệu" / "edit_style_recipes.json"


def _load_catalog(path: Path = RECIPE_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("recipes"), dict):
        raise ValueError(f"Invalid recipe catalog: {path}")
    return data


def list_recipes(path: Path = RECIPE_PATH) -> list[dict[str, Any]]:
    """Return recipe summaries, sorted by stable recipe id."""
    catalog = _load_catalog(path)
    return [
        {"id": recipe_id, "label": recipe.get("label", recipe_id),
         "triggers": list(recipe.get("triggers", []))}
        for recipe_id, recipe in sorted(catalog["recipes"].items())
    ]


def _flatten_scene(scene: Mapping[str, Any] | str | Iterable[str]) -> str:
    if isinstance(scene, str):
        return scene.lower()
    if isinstance(scene, Mapping):
        values: list[str] = []
        for key, value in scene.items():
            if isinstance(value, (list, tuple, set)):
                values.extend(str(item) for item in value)
            elif value is not None:
                values.append(str(value))
            values.append(str(key))
        return " ".join(values).lower()
    return " ".join(str(item) for item in scene).lower()


_SYNONYMS = {
    "movement": ("motion", "move", "fight", "action", "camera", "kinetic"),
    "music_marker": ("beat", "rhythm", "drop", "music", "song"),
    "action": ("fight", "impact", "punch", "kick", "chase", "battle"),
    "dialogue": ("dialogue", "speech", "talk", "quote", "conversation", "line"),
    "quote": ("quote", "line", "says", "caption"),
    "headline": ("headline", "title", "hook", "opening text"),
    "subject_isolation": ("isolate", "subject", "person", "character", "cutout"),
    "background_replace": ("background", "replace", "composite", "green screen"),
    "hair_detail": ("hair", "edge", "roto"),
    "map": ("map", "geography", "location"),
    "photo_stack": ("photo", "image stack", "parallax"),
    "documentary": ("documentary", "explainer", "history"),
    "explain": ("explain", "tutorial", "educational"),
    "flat_footage": ("flat", "log", "raw footage", "underexposed"),
    "skin_tone": ("skin", "face", "portrait"),
    "noir": ("noir", "dark", "black and white", "crime"),
    "film_look": ("film", "cinematic", "movie", "cinema"),
    "quiet_scene": ("quiet", "silence", "room tone", "whisper"),
    "impact": ("impact", "hit", "slam", "explosion", "punch"),
    "foley": ("foley", "footstep", "cloth", "door", "prop"),
    "creative_sfx": ("sfx", "whoosh", "rise", "sound effect"),
    "premise": ("premise", "setup", "story", "context"),
    "escalation": ("escalation", "build", "rising", "tension"),
    "reaction": ("reaction", "look", "expression", "crowd"),
    "trailer": ("trailer", "highlight", "teaser", "edit"),
    "opening_headline": ("opening", "intro", "headline", "pov", "first frame"),
    "pov": ("pov", "point of view"),
    "context": ("context", "setup", "caption"),
    "hook": ("hook", "cold open", "first five seconds", "intro"),
    "rotation": ("rotation", "rotational", "spin", "turn"),
    "zoom": ("zoom", "push in", "pull out", "scale"),
    "transition": ("transition", "whip", "swipe", "cut"),
    "text": ("text", "caption", "typography", "subtitle"),
    "glow": ("glow", "shine", "light", "luminous"),
    "dissolve": ("dissolve", "speckle", "particle", "disperse"),
    "comic": ("comic", "halftone", "speech bubble", "panel"),
    "outro": ("outro", "ending", "final montage", "payoff montage"),
    "montage": ("montage", "rapid cuts", "character flashes", "highlight reel"),
    "bass": ("bass", "sub", "low end", "phonk"),
    "popcorn_movie": ("popcorn movie", "movie edit", "marvel", "movie highlight"),
    "pov_header": ("pov", "header", "top bar", "banner"),
    "story_highlight": ("story highlight", "narrative", "story-driven", "compilation", "listicle"),
    "reframe_9x16": ("9:16", "vertical", "reframe", "pan and scan", "pan/scan"),
    "hud_tech": ("hud", "gadget", "armor", "technology", "ui"),
    "neon_subtitle": ("neon", "karaoke", "word-by-word", "glow subtitle"),
    "white_flash": ("white flash", "flash white", "flash transition"),
    "cold_steel": ("cold steel", "teal orange", "teal", "orange", "metallic"),
}


def _trigger_score(trigger: str, text: str) -> int:
    if re.search(r"(?<!\w)" + re.escape(trigger) + r"(?!\w)", text):
        return 3
    return sum(1 for word in _SYNONYMS.get(trigger, ()) if word in text)


def classify_scene(scene: Mapping[str, Any] | str | Iterable[str], *, path: Path = RECIPE_PATH,
                   limit: int = 3) -> list[dict[str, Any]]:
    """Rank recipes for a scene description.

    A scene can be a dict, a plain string, or an iterable of labels. Results
    include a score and matched triggers. Zero-score recipes are omitted unless
    every recipe scores zero, in which case a low-confidence fallback is used.
    """
    text = _flatten_scene(scene)
    catalog = _load_catalog(path)
    ranked: list[dict[str, Any]] = []
    for recipe_id, recipe in catalog["recipes"].items():
        matched = [trigger for trigger in recipe.get("triggers", [])
                   if _trigger_score(trigger, text) > 0]
        score = sum(_trigger_score(trigger, text) for trigger in recipe.get("triggers", []))
        ranked.append({"id": recipe_id, "label": recipe.get("label", recipe_id),
                       "score": score, "matched_triggers": matched})
    ranked.sort(key=lambda item: (-item["score"], item["id"]))
    positive = [item for item in ranked if item["score"] > 0]
    return (positive or ranked[:1])[: max(1, int(limit))]


def build_plan(scene: Mapping[str, Any] | str | Iterable[str], *, path: Path = RECIPE_PATH,
               limit: int = 3) -> dict[str, Any]:
    """Build a deterministic, reviewable plan from ranked recipes."""
    catalog = _load_catalog(path)
    ranked = classify_scene(scene, path=path, limit=limit)
    plans: list[dict[str, Any]] = []
    for item in ranked:
        recipe = catalog["recipes"][item["id"]]
        plans.append({"recipe_id": item["id"], "label": recipe.get("label", item["id"]),
                      "confidence_score": item["score"],
                      "matched_triggers": item["matched_triggers"],
                      "passes": recipe.get("passes", []),
                      "native_ae": recipe.get("native_ae", []),
                      "open_source_equivalents": recipe.get("open_source_equivalents", []),
                      "qc": recipe.get("qc", [])})
    return {"engine": "zyphx-edit-style-engine", "engine_version": "0.1-planner",
            "safety": {"media_written": False, "third_party_code_executed": False,
                       "ae_or_topaz_invoked": False}, "scene": scene, "plans": plans,
            "defaults": catalog.get("defaults", {}), "review_required": True}


def _main() -> int:
    # Windows PowerShell often exposes cp1252. JSON plans contain Vietnamese
    # labels, so make CLI output deterministic and lossless.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Plan an edit from recipe evidence")
    parser.add_argument("--catalog", type=Path, default=RECIPE_PATH)
    parser.add_argument("--list", action="store_true", help="list recipe ids")
    parser.add_argument("--scene-json", help="JSON object/list or plain text scene description")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    if args.list:
        print(json.dumps(list_recipes(args.catalog), ensure_ascii=False, indent=2))
        return 0
    if args.scene_json is None:
        parser.error("--scene-json is required unless --list is used")
    try:
        scene: Any = json.loads(args.scene_json)
    except json.JSONDecodeError:
        scene = args.scene_json
    print(json.dumps(build_plan(scene, path=args.catalog, limit=args.limit),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
