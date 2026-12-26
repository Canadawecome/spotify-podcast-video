import json

from zyphx_short_style import build_short_plan


def test_short_plan_has_five_second_hook_and_outro():
    plan = build_short_plan({"title": "Action", "duration_seconds": 59})
    assert plan["story"][0]["end"] == 5.0
    assert plan["story"][-1]["id"] == "beat_outro"
    assert plan["audio"]["music_gain_db"] == -26


def test_short_plan_is_safe_and_lists_local_sfx():
    plan = build_short_plan({"title": "Mecha"})
    assert plan["safety"]["plugins_executed"] is False
    assert "machine" in plan["audio"]["sfx_roles"]
    assert "S_BlurMoCurves" in plan["effects"]["native_plugin_stack"]["rotational_zoom"]
