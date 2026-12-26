import json
import subprocess
import sys
from pathlib import Path

import style_engine


def test_catalog_has_research_recipes():
    recipes = style_engine.list_recipes()
    assert len(recipes) >= 15
    assert {item["id"] for item in recipes} >= {"velocity_ramp", "sound_first", "pov_banner"}


def test_action_scene_prefers_velocity_ramp():
    ranked = style_engine.classify_scene({"visual": ["action", "movement"], "audio": "beat drop"})
    assert ranked[0]["id"] == "velocity_ramp"
    assert ranked[0]["score"] > 0


def test_plan_is_reviewable_and_does_not_execute_media():
    plan = style_engine.build_plan({"title": "dialogue quote", "visual": "portrait"})
    assert plan["review_required"] is True
    assert plan["safety"]["media_written"] is False
    assert plan["safety"]["third_party_code_executed"] is False
    assert plan["plans"]
    assert plan["defaults"]["pov_banner"]["enabled"] is True


def test_cli_emits_valid_utf8_json():
    script = Path(__file__).with_name("style_engine.py")
    result = subprocess.run(
        [sys.executable, str(script), "--scene-json", '{"title":"POV action beat"}'],
        check=True, capture_output=True,
    )
    output = json.loads(result.stdout.decode("utf-8"))
    assert output["engine"] == "zyphx-edit-style-engine"
