# Zyphx Lab

Portable open-source recipe bundle for movie and short-form edits inspired by the public Zyphx and Popcorn Movie tutorials.

## What is included

- `Codex/style_engine.py` ranks edit recipes from scene metadata.
- `Codex/open_popcorn_plugins.py` provides reusable FFmpeg/ASS helpers for 9:16 reframing, cinematic detail, white flash and karaoke captions.
- `Codex/open_popcorn_render.py` renders one local video with the open recipe.
- `Dữ liệu/edit_style_recipes.json` stores the recipe catalog.
- `Dữ liệu/zyphx_longform_index.json` stores the 50-video long-form tutorial index.
- `notes/` stores the research audit and test notes.

## Requirements

- Python 3.11 or newer
- FFmpeg and FFprobe available on `PATH`
- A local video file you own or have permission to edit
- A local WAV/MP3 audio bed you own or have permission to use

No Adobe, Topaz, Sapphire or commercial preset is required for this bundle.

## Run the recipe planner

```powershell
python zyphx_lab/Codex/style_engine.py --scene-json '{"title":"action highlight","tags":["pov","story highlight","reframe 9:16","impact","neon subtitle"]}' --limit 5
```

## Render one open-source test

```powershell
python zyphx_lab/Codex/open_popcorn_render.py `
  C:\path\to\source.mp4 `
  C:\path\to\audio-bed.wav `
  C:\path\to\output.mp4 `
  --workdir C:\path\to\render-work
```

The renderer outputs 2160×3840 H.264 with ASS captions and local FFmpeg effects. It does not download sources or execute third-party project files.

## Tests

```powershell
python -m pytest -q zyphx_lab/Codex
```

## Rights

Research links are references only. Do not download or republish third-party footage without a license. The repository intentionally excludes local videos, Discord downloads, commercial presets, Topaz models, and AE project files.
