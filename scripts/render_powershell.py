#!/usr/bin/env python3
"""Standalone entry point for the ADP Lyrik Windows PowerShell style.

Extracted from the merged ADP Lyrik V2 skill (local-adplyrik-v2, 7 Dec 2026):
renders only the windows-powershell variant. The heavy lifting lives in
render_windows_cli.py (a copy of render_v2_windows_cli.py); this file only
parses CLI arguments the same way the v2 dispatcher did for this variant.
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def probe_duration(media_path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", media_path
    ]).decode().strip())


def main():
    parser = argparse.ArgumentParser(description="ADP Lyrik Windows PowerShell video renderer.")
    parser.add_argument("--spec", required=True, help="Timeline JSON spec path.")
    parser.add_argument("--audio", default=None, help="Audio or video file path.")
    parser.add_argument("--output", required=True, help="Output MP4 path.")
    parser.add_argument("--contact-sheet", default=None, help="Optional 3x3 preview PNG path.")
    parser.add_argument("--fps", type=int, default=60, help="Output frame rate (default: 60).")
    parser.add_argument("--width", type=int, default=None, help="Output width (e.g., 720, 1080, 2160).")
    parser.add_argument("--height", type=int, default=None, help="Output height (e.g., 1280, 1920, 3840).")
    parser.add_argument("--resolution", default="fhd", choices=["hd", "fhd", "4k"],
                        help="Resolution preset for 9:16 vertical video (hd=720x1280, fhd=1080x1920, 4k=2160x3840).")
    parser.add_argument("--duration", type=float, default=None,
                        help="Render duration in seconds (defaults to audio length, or 30.0 without audio).")
    args = parser.parse_args()

    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)

    dur = args.duration if args.duration is not None else (probe_duration(args.audio) if args.audio else 30.0)
    res_map = {"hd": (720, 1280), "fhd": (1080, 1920), "4k": (2160, 3840)}
    rw, rh = res_map.get(args.resolution, (1080, 1920))
    if args.width:
        rw = args.width
    if args.height:
        rh = args.height

    from render_windows_cli import render_windows_powershell
    render_windows_powershell(spec, args.audio, args.output, args.contact_sheet, rw, rh, args.fps, dur)
    print(f"Rendered {args.output} (windows-powershell, {dur:.2f}s @ {args.fps}fps)")


if __name__ == "__main__":
    main()
