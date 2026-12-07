import os
import math
import subprocess
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter


def _load_font(paths, size):
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _save_contact_sheet(sample_frames, contact_sheet):
    if not contact_sheet or not sample_frames:
        return
    cw, ch = 360, 640
    sheet = np.zeros((ch * 3, cw * 3, 3), dtype=np.uint8)
    for i, k in enumerate(sorted(sample_frames.keys())[:9]):
        st, fr = sample_frames[k]
        thumb = cv2.resize(fr, (cw, ch), interpolation=cv2.INTER_AREA)
        cv2.putText(thumb, f"t={st:.1f}s", (14, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        r_idx, c_idx = divmod(i, 3)
        sheet[r_idx * ch:(r_idx + 1) * ch, c_idx * cw:(c_idx + 1) * cw] = thumb
    cv2.imwrite(contact_sheet, sheet)


def _project_3d_bgr(comp_bgr, cam_x, cam_y, zoom, yaw_deg, pitch_deg, roll_deg, out_w, out_h, bg_bgr=(6, 10, 18)):
    ed_h, ed_w = comp_bgr.shape[:2]
    scale = out_w / 1080.0
    f = 1950.0 * scale
    z_eff = zoom * scale
    yaw, pitch, roll = map(math.radians, (yaw_deg, pitch_deg, roll_deg))
    rx = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    rz = np.array([[math.cos(roll), -math.sin(roll), 0], [math.sin(roll), math.cos(roll), 0], [0, 0, 1]])
    rot = rz @ ry @ rx
    src = np.array([[0, 0], [ed_w, 0], [ed_w, ed_h], [0, ed_h]], dtype=np.float32)
    dst = []
    for x, y in src:
        pr = rot @ np.array([(x - cam_x) * z_eff, (y - cam_y) * z_eff, 0.0])
        z = pr[2] + f
        dst.append([(pr[0] * f / z) + out_w * 0.5, (pr[1] * f / z) + out_h * 0.49])
    M = cv2.getPerspectiveTransform(src, np.array(dst, dtype=np.float32))
    return cv2.warpPerspective(
        comp_bgr, M, (out_w, out_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=bg_bgr,
    )


class _SpringCam:
    """Critically-damped 2nd-order spring camera for zero-jerk silky 60/120fps cinema dolly motion."""
    def __init__(self, x, y, zoom, yaw, pitch, roll):
        self.val = np.array([x, y, zoom, yaw, pitch, roll], dtype=np.float64)
        self.vel = np.zeros(6, dtype=np.float64)

    def step(self, target, dt, omega=4.2):
        # Critically damped harmonic oscillator: zeta = 1.0 -> zero overshoot, zero jerk!
        tgt = np.array(target, dtype=np.float64)
        diff = self.val - tgt
        exp_t = math.exp(-omega * dt)
        new_diff = (diff + (self.vel + omega * diff) * dt) * exp_t
        self.vel = (self.vel - omega * (self.vel + omega * diff) * dt) * exp_t
        self.val = tgt + new_diff
        return self.val


def _draw_win_titlebar(d, ed_w, title_text, icon_bg, icon_fg, icon_txt, f_ui, f_ic, bar_bg=(242, 244, 248, 255), text_col=(24, 28, 36, 255)):
    d.rounded_rectangle([0, 0, ed_w - 1, 52], radius=10, fill=bar_bg)
    d.rectangle([0, 32, ed_w - 1, 52], fill=bar_bg)
    d.rounded_rectangle([18, 12, 52, 40], radius=5, fill=icon_bg)
    d.text((24, 16), icon_txt, font=f_ic, fill=icon_fg)
    d.text((66, 15), title_text, font=f_ui, fill=text_col)
    c_line = (60, 66, 76, 235) if sum(bar_bg[:3]) > 400 else (210, 216, 226, 235)
    d.line([(ed_w - 156, 27), (ed_w - 138, 27)], fill=c_line, width=2)
    d.rectangle([ed_w - 104, 18, ed_w - 86, 34], outline=c_line, width=2)
    d.line([(ed_w - 48, 18), (ed_w - 32, 34)], fill=c_line, width=2)
    d.line([(ed_w - 32, 18), (ed_w - 48, 34)], fill=c_line, width=2)


def _ease_io(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


def _render_console_core(
    spec, audio_path, out_mp4, contact_sheet, out_w, out_h, fps, duration,
    syn_map, base_img, bg_void_bgr, y0, line_h, f_code, f_hdr,
    act_fill, act_bar, cursor_style="block", scanlines=False,
    prog_spec=None, cam_mirror=1.0
):
    ed_w, ed_h = base_img.size
    char_w = f_code.getlength("M")
    wide_outro_start = float(spec.get("wide_outro_start", max(0.0, duration - 2.3)))

    # Parse prefix_tokens (appear cleanly right before vocal) + lyric tokens (type in exact vocal sync!)
    parsed = []
    for item in spec.get("lines", []):
        pref = [(ch, syn_map.get(k, syn_map.get("out", (235, 240, 248)))) for txt, k in item.get("prefix_tokens", []) for ch in txt]
        body = [(ch, syn_map.get(k, syn_map.get("out", (235, 240, 248)))) for txt, k in item.get("tokens", []) for ch in txt]
        t0 = float(item["start"])
        t1 = float(item["end"])
        pref_t = float(item.get("prefix_start", max(0.0, t0 - 0.18)))
        st = item.get("style", "normal")
        parsed.append((pref, body, pref_t, t0, t1, st))

    # Cache static blurred inactive rows by (idx, blur_bucket) for blazing-fast TRUE 60/120fps rendering!
    row_cache = {}

    def get_completed_row(idx, pref, body, st, blur_r):
        key = (idx, int(round(blur_r * 2)))
        if key in row_cache:
            return row_cache[key]
        row = Image.new("RGBA", (ed_w, line_h + 10), (0, 0, 0, 0))
        rd = ImageDraw.Draw(row, "RGBA")
        if st == "err":
            rd.rectangle([28, 2, ed_w - 32, line_h - 2], fill=(12, 14, 22, 220))
        cx = 36
        for ch, col in pref + body:
            rd.text((cx, 6), ch, font=f_code, fill=col + (245,))
            cx += char_w
        if blur_r > 0.2:
            row = row.filter(ImageFilter.GaussianBlur(radius=blur_r))
        row_cache[key] = row
        return row

    def render_frame_canvas(t, is_wide=False):
        img = base_img.copy()
        d = ImageDraw.Draw(img, "RGBA")

        active_idx = -1
        cur_x, cur_y = 36.0, float(y0)
        line_mid_x = ed_w * 0.42

        for idx, (pref, body, pref_t, t0, t1, st) in enumerate(parsed):
            if t < pref_t:
                continue
            active_idx = idx
            n_pref = len(pref)
            n_body = len(body)
            if t < t0:
                n_vis = 0
            elif t >= t1:
                n_vis = n_body
            else:
                # Smooth ease-out vocal-locked character progression
                prog = (t - t0) / max(1e-4, t1 - t0)
                n_vis = min(n_body, int(prog * n_body) + 1)
            cur_x = 36.0 + (n_pref + n_vis) * char_w
            cur_y = float(y0 + idx * line_h)
            total_w = (n_pref + n_body) * char_w
            # Calm horizontal anchor centered on the lyric portion (not whipping from col 0 to col 70!)
            lyric_start_x = 36.0 + n_pref * char_w
            lyric_mid_x = lyric_start_x + (n_body * char_w) * 0.48
            line_mid_x = min(ed_w * 0.56, max(ed_w * 0.34, lyric_mid_x * 0.65 + cur_x * 0.35))

        for idx, (pref, body, pref_t, t0, t1, st) in enumerate(parsed):
            if t < pref_t:
                continue
            y = y0 + idx * line_h
            if y > ed_h - 40:
                continue
            is_act = (idx == active_idx)
            dist = abs(idx - active_idx)

            if not is_act and t >= t1:
                blur_r = 0.0 if is_wide else min(3.6, dist * 1.1)
                row = get_completed_row(idx, pref, body, st, blur_r)
                img.alpha_composite(row, (0, int(y - 4)))
            else:
                row = Image.new("RGBA", (ed_w, line_h + 10), (0, 0, 0, 0))
                rd = ImageDraw.Draw(row, "RGBA")
                if st == "err":
                    rd.rectangle([28, 2, ed_w - 32, line_h - 2], fill=(12, 14, 22, 232))
                    if is_act:
                        rd.rectangle([28, 2, 34, line_h - 2], fill=(255, 92, 92, 255))
                elif is_act:
                    rd.rectangle([28, 2, ed_w - 32, line_h - 2], fill=act_fill)
                    rd.rectangle([28, 2, 34, line_h - 2], fill=act_bar)

                cx = 36
                for ch, col in pref:
                    rd.text((cx, 6), ch, font=f_code, fill=col + (255,))
                    cx += char_w
                n_body = len(body)
                if t >= t0:
                    n_vis = n_body if t >= t1 else min(n_body, int(((t - t0) / max(1e-4, t1 - t0)) * n_body) + 1)
                    for ci in range(n_vis):
                        rd.text((cx, 6), body[ci][0], font=f_code, fill=body[ci][1] + (255,))
                        cx += char_w
                img.alpha_composite(row, (0, int(y - 4)))

        # Crisp cursor at active position (smooth breathing opacity instead of harsh on/off blink while typing)
        if active_idx >= 0:
            c_alpha = int(175 + 80 * math.sin(t * 7.5))
            if cursor_style == "block":
                d.rectangle([cur_x + 2, cur_y + 4, cur_x + 17, cur_y + 37], fill=(245, 248, 255, c_alpha))
            else:
                d.rectangle([cur_x + 2, cur_y + 33, cur_x + 20, cur_y + 39], fill=(235, 248, 238, c_alpha))

        if prog_spec and float(prog_spec["start"]) <= t <= float(prog_spec["end"]):
            p0, p1 = float(prog_spec["start"]), float(prog_spec["end"])
            pct = min(1.0, max(0.0, (t - p0) / max(0.2, p1 - p0)))
            bx0, by0, bx1, by1 = 36, 62, ed_w - 36, 166
            d.rectangle([bx0, by0, bx1, by1], fill=(0, 128, 128, 242), outline=(249, 241, 165, 235), width=2)
            d.text((bx0 + 20, by0 + 14), prog_spec.get("title", "Analyzing Memory..."), font=f_code, fill=(249, 241, 165, 255))
            bars = int(pct * 34)
            bar_str = "[" + ("o" * bars) + (" " * (34 - bars)) + f"] {int(pct * 100):3d}%  " + prog_spec.get("status", "Checking status")
            d.text((bx0 + 20, by0 + 58), bar_str, font=f_hdr, fill=(255, 255, 255, 250))

        return cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2BGR), line_mid_x, cur_y

    total_frames = int(math.ceil(duration * fps))
    dt = 1.0 / max(1.0, float(fps))
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{out_w}x{out_h}", "-r", str(fps), "-i", "-",
    ]
    if audio_path:
        cmd += ["-i", audio_path, "-map", "0:v:0", "-map", "1:a:0", "-t", f"{duration:.2f}"]
    else:
        cmd += ["-t", f"{duration:.2f}"]
    cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p"]
    if audio_path:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-af", f"afade=t=out:st={max(0.0, duration - 1.0):.2f}:d=1.0"]
    cmd.append(out_mp4)

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    cam = _SpringCam(ed_w * 0.46, ed_h * 0.34, 0.68, -9.0 * cam_mirror, 10.0, -3.5 * cam_mirror)

    sample_times = [duration * p for p in (0.03, 0.14, 0.27, 0.41, 0.55, 0.69, 0.82, 0.92, 0.97)]
    sample_indices = {min(total_frames - 1, int(st * fps)): st for st in sample_times}
    sample_frames = {}

    scan = None
    if scanlines:
        scan = np.ones((out_h, 1, 1), dtype=np.float32)
        scan[::3, 0, 0] = 0.92

    for f_idx in range(total_frames):
        t = f_idx / fps
        is_wide = (t >= wide_outro_start)

        # TRUE 60/120 FPS canvas update every single frame (fast because inactive rows are cached!)
        comp_bgr, line_mid_x, cur_y = render_frame_canvas(t, is_wide=is_wide)

        if t < 1.2:
            e = _ease_io(t / 1.2)
            tx = ed_w * 0.46 * (1 - e) + line_mid_x * e
            ty = ed_h * 0.34 * (1 - e) + (cur_y + 18) * e
            tz = 0.68 * (1 - e) + 1.18 * e
            tyaw = (-9.0 * (1 - e) + 4.0 * e) * cam_mirror
            tpitch = 10.0 * (1 - e) + 5.5 * e
            troll = (-3.5 * (1 - e) - 1.8 * e) * cam_mirror
            omega = 3.8
        elif not is_wide:
            # Calm, steady cinema dolly locked smoothly to the vocal line center (ZERO frantic chasing!)
            tx = line_mid_x
            ty = cur_y + 16.0
            tz = 1.20 + 0.04 * math.sin(t * 0.55)
            tyaw = (4.5 * math.sin(t * 0.32)) * cam_mirror
            tpitch = 5.5 + 1.8 * math.cos(t * 0.28)
            troll = (-2.0 + 1.2 * math.sin(t * 0.25)) * cam_mirror
            omega = 3.2
        else:
            tx, ty, tz = ed_w * 0.50, ed_h * 0.49, 0.69
            tyaw, tpitch, troll = -6.0 * cam_mirror, 8.0, -3.0 * cam_mirror
            omega = 2.6

        cx, cy, cz, cyaw, cpitch, croll = cam.step((tx, ty, tz, tyaw, tpitch, troll), dt, omega=omega)
        frame = _project_3d_bgr(comp_bgr, cx, cy, cz, cyaw, cpitch, croll, out_w, out_h, bg_bgr=bg_void_bgr)

        if scan is not None:
            frame = (frame.astype(np.float32) * scan).astype(np.uint8)
        if t >= duration - 1.0:
            frame = (frame.astype(np.float32) * max(0.0, (duration - t) / 1.0)).astype(np.uint8)

        proc.stdin.write(frame.tobytes())
        if f_idx in sample_indices:
            sample_frames[f_idx] = (sample_indices[f_idx], frame.copy())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    _save_contact_sheet(sample_frames, contact_sheet)


# ==============================================================================
# STYLE 10: WINDOWS POWERSHELL (Royal-Blue #012456 3D Terminal — True 60fps)
# ==============================================================================
PS_SYN = {
    "prompt": (235, 240, 248),
    "cmd": (249, 241, 165),
    "param": (186, 198, 214),
    "str": (97, 214, 214),
    "out": (236, 242, 250),
    "warn": (252, 211, 77),
    "err": (255, 92, 92),
    "ok": (74, 222, 128),
}


def render_windows_powershell(spec, audio_path, out_mp4, contact_sheet, out_w=1080, out_h=1920, fps=60, duration=34.8):
    mono_r = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"]
    mono_b = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"]
    sans_r = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]

    ed_w, ed_h = 1520, 1140
    f_code = _load_font(mono_b, 31)
    f_hdr = _load_font(mono_r, 23)
    f_ui = _load_font(sans_r, 20)
    f_ic = _load_font(mono_b, 17)

    win_title = spec.get("window_title", "Administrator: Windows PowerShell")
    base = Image.new("RGBA", (ed_w, ed_h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(base, "RGBA")
    bd.rounded_rectangle([0, 0, ed_w - 1, ed_h - 1], radius=10, fill=(1, 36, 86, 255), outline=(86, 148, 224, 210), width=2)
    _draw_win_titlebar(bd, ed_w, win_title, (1, 36, 86, 255), (255, 255, 255, 255), ">_", f_ui, f_ic)
    bd.text((34, 72), "Windows PowerShell", font=f_hdr, fill=(228, 236, 248, 240))
    bd.text((34, 102), "Copyright (C) Microsoft Corporation. All rights reserved.", font=f_hdr, fill=(192, 208, 230, 220))
    bd.text((34, 134), "Install the latest PowerShell for new features and improvements! https://aka.ms/PSWindows", font=f_hdr, fill=(150, 178, 215, 200))

    _render_console_core(
        spec, audio_path, out_mp4, contact_sheet, out_w, out_h, fps, duration,
        syn_map=PS_SYN, base_img=base, bg_void_bgr=(24, 12, 4), y0=186, line_h=48,
        f_code=f_code, f_hdr=f_hdr,
        act_fill=(18, 68, 136, 135), act_bar=(249, 241, 165, 255),
        cursor_style="block", scanlines=False,
        prog_spec=spec.get("progress_banner"), cam_mirror=1.0,
    )


# ==============================================================================
# STYLE 11: WINDOWS CMD (Retro Jet-Black cmd.exe Console — True 60fps)
# ==============================================================================
CMD_SYN = {
    "prompt": (204, 204, 204),
    "cmd": (242, 242, 242),
    "lyric": (22, 232, 118),
    "warn": (249, 241, 165),
    "err": (255, 86, 86),
    "dim": (132, 136, 144),
}


def render_windows_cmd(spec, audio_path, out_mp4, contact_sheet, out_w=1080, out_h=1920, fps=60, duration=34.8):
    mono_r = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"]
    mono_b = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"]
    sans_r = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]

    ed_w, ed_h = 1520, 1140
    f_code = _load_font(mono_b, 32)
    f_hdr = _load_font(mono_r, 23)
    f_ui = _load_font(sans_r, 20)
    f_ic = _load_font(mono_b, 15)

    win_title = spec.get("window_title", "C:\\Windows\\system32\\cmd.exe")
    base = Image.new("RGBA", (ed_w, ed_h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(base, "RGBA")
    bd.rounded_rectangle([0, 0, ed_w - 1, ed_h - 1], radius=8, fill=(12, 12, 12, 255), outline=(120, 124, 132, 210), width=2)
    _draw_win_titlebar(bd, ed_w, win_title, (12, 12, 12, 255), (235, 235, 235, 255), "C:\\", f_ui, f_ic, bar_bg=(32, 34, 38, 255), text_col=(232, 236, 242, 255))
    bd.text((34, 72), "Microsoft Windows [Version 10.0.22631.4317]", font=f_hdr, fill=(196, 200, 206, 235))
    bd.text((34, 102), "(c) Microsoft Corporation. All rights reserved.", font=f_hdr, fill=(168, 172, 178, 220))

    _render_console_core(
        spec, audio_path, out_mp4, contact_sheet, out_w, out_h, fps, duration,
        syn_map=CMD_SYN, base_img=base, bg_void_bgr=(4, 4, 4), y0=156, line_h=48,
        f_code=f_code, f_hdr=f_hdr,
        act_fill=(22, 34, 26, 130), act_bar=(22, 232, 118, 255),
        cursor_style="underscore", scanlines=True,
        prog_spec=None, cam_mirror=-1.0,
    )
