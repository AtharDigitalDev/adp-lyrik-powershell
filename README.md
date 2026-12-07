# ADP Lyrik PowerShell

Standalone skill: cinematic 9:16 lyric videos in an authentic 3D Windows PowerShell terminal (royal-blue `#012456`, yellow cmdlets, cyan strings, `WARNING:` / `Write-Error` blocks, optional `Write-Progress` banner).

Extracted 7 Dec 2026 from the merged ADP Lyrik V2 skill (variant `windows-powershell`).

## Install

```bash
pip install -r requirements.txt   # Pillow, numpy, opencv-python-headless, scipy
```

Requires `ffmpeg` / `ffprobe` on PATH.

## Use

```bash
python3 scripts/render_powershell.py \
  --spec assets/example_windows_powershell.json \
  --audio song.mp4 \
  --resolution fhd --fps 60 \
  --output output.mp4 \
  --contact-sheet preview.png
```

`--resolution hd|fhd|4k`, `--width`/`--height`, `--fps`, and `--duration <sec>` (no audio) override the defaults (FHD 1080×1920 @ 60fps).

## Files

- `SKILL.md` — skill instructions (spec format, workflow).
- `scripts/render_powershell.py` — standalone CLI entry point.
- `scripts/render_windows_cli.py` — renderer (copy of `render_v2_windows_cli.py`; also contains the unused CMD renderer).
- `assets/example_windows_powershell.json` — example timeline spec.
- `requirements.txt` — Python dependencies.
