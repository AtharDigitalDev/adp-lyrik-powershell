---
name: adp-lyrik-powershell
description: ADP Lyrik PowerShell creates cinematic 9:16 vertical lyric videos in an authentic 3D Windows PowerShell terminal (royal-blue #012456, yellow cmdlets, cyan strings, WARNING/Write-Error blocks, optional Write-Progress banner, blinking block cursor) using Python, Pillow, OpenCV, and FFmpeg, synced to audio. Use when the user types "/adplyrik-powershell" or asks for a PowerShell-style lyric video, Windows PowerShell lyric video, or terminal lyric video.
---

# ADP Lyrik PowerShell

Generate vertical (9:16) lyric and poetic storytelling MP4 videos synced to audio in a **classic royal-blue `#012456` 3D Windows PowerShell terminal** (`Administrator: Windows PowerShell`) with yellow cmdlets, silver `-Parameters`, cyan strings, `WARNING:` / `Write-Error` blocks, optional teal `Write-Progress` bar overlay, and blinking block cursor — defaults to **FHD (`1080x1920`) @ 60fps**.

Extracted 7 Dec 2026 from the merged ADP Lyrik V2 skill (`local-adplyrik-v2`, variant `windows-powershell`). The renderer module `scripts/render_windows_cli.py` is a copy of `render_v2_windows_cli.py` from that skill; it also contains the unused `render_windows_cmd` function, which shares the same console core.

## Workflow

### 1. Inspect Audio Timing

- Run `ffprobe` on the input audio/video file to obtain exact duration and map vocal timestamps per line.

### 2. Author the Timeline JSON Spec

Create a JSON spec modeled on `assets/example_windows_powershell.json`:

- `window_title`: window title text (e.g. `"Administrator: Windows PowerShell"`).
- `wide_outro_start`: timestamp where the camera pulls back to the wide shot.
- `progress_banner` (optional): `{ "start", "end", "title", "status" }` — teal `Write-Progress` overlay.
- `lines`: array of lyric lines, each with `prefix_start`, `start`, `end`, `prefix_tokens` (e.g. `[["PS C:\\Amnesia> ", "prompt"], ["Write-Host ", "cmd"]]`) and `tokens` (e.g. `[["\"Tak percaya ini\"", "str"]]`). Token styles: `prompt`, `cmd`, `str`, `out`, `warn`, `err`, `ok`, `param`.

### 3. Render the Video

```bash
python3 scripts/render_powershell.py \
  --spec assets/example_windows_powershell.json \
  --audio song.mp4 \
  --resolution fhd \
  --fps 60 \
  --output output.mp4 \
  --contact-sheet preview.png
```

Use `--resolution hd|fhd|4k`, `--width`/`--height`, or `--fps` to override, or `--duration <sec>` when rendering without an audio track.

### 4. Verify Before Delivering

- Run `ffprobe` on the output MP4 to confirm `h264`/`yuv420p` video and `aac` audio.
- Inspect `preview.png` to confirm text legibility, framing, and alignment.

## Platform Compatibility (Claude, Muse.ai, Gemini)

This skill follows the portable Agent Skills standard (`SKILL.md` + `scripts/` + `assets/` + `requirements.txt`) with zero vendor-locked tool dependencies:

- **Claude Code / Claude**: Place this folder at `.claude/skills/adp-lyrik-powershell/` (project) or `~/.claude/skills/adp-lyrik-powershell/` (global), then invoke `/adplyrik-powershell` or ask naturally. Install dependencies once via `pip install -r requirements.txt` and ensure `ffmpeg` is available.
- **Muse.ai**: Upload the ZIP package or import this skill folder into your Muse.ai agent workspace, then run the bundled Python CLI script in the agent's shell/Python runtime.
- **Gemini & Other Agents**: Upload the ZIP via the Skills Manager or extract into `skills/adp-lyrik-powershell/`.
