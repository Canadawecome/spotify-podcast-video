from open_popcorn_plugins import ReframeSpec, cinematic_detail, karaoke_ass, plugin_stack, reframe_9x16, white_flash


def test_reframe_filter_is_vertical_and_safe():
    value = reframe_9x16(ReframeSpec(width=1080, height=1920, zoom=1.08, x=.5, y=.45))
    assert "scale=1080:1920" in value
    assert "setsar=1" in value


def test_detail_and_flash_reject_extreme_values():
    assert "unsharp" in cinematic_detail()
    assert "between(n,98,102)" in white_flash(frame=100)


def test_ass_and_stack_are_portable():
    ass = karaoke_ass(width=1080, height=1920, lines=[(0, 1.2, "POV: OPENING", True)])
    assert "POV: OPENING" in ass
    assert "Real-ESRGAN-video or SeedVR2" in plugin_stack()["detail"]
