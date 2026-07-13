#!/usr/bin/env python3
"""
Dynamic incoming-wormhole video renderer — SGC dialing-computer style.

Replicates the Cheyenne Mountain dialing computer look (per the adcox
reference): black screen, pale-steel wireframe gate ring with the 39 glyphs
(real SG-1 glyph font), red V-chevrons that lock one by one, red circuit
traces feeding a right-hand column of glyph boxes, the dialing gate's name in
a thin readout between tick rulers, and the event horizon filling the gate.

Every video is unique: the caller's name, 7-glyph address and message are
burned in.  Pillow frames -> ffmpeg h264 + silent 48 kHz aac (+faststart).
"""
import os, math, shutil, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 24
DUR = 11.0

# gate geometry
CX, CY, R = 430, 330, 260          # gate centre + outer ring radius
RING_W = 46                        # glyph ring band width
N_GLYPHS = 39
CHEV_POS = [0, 40, 80, 120, 160, 200, 240, 280, 320]   # degrees, 0 = top
LOCK_SEQ = [4, 5, 6, 7, 3, 2, 0]   # which chevron lights for lock 1..7 (top last)

# right-hand glyph box column
BOX_X, BOX_W, BOX_H, BOX_GAP, BOX_Y0 = 1052, 150, 78, 10, 46

# palette (sampled from the reference)
STEEL  = (150, 170, 170)
STEEL_D= (90, 105, 105)
RED    = (255, 45, 10)
RED_D  = (120, 24, 8)
WHITE  = (232, 240, 240)
EH_CORE= (205, 232, 255)
EH_MID = (98, 168, 224)
EH_EDGE= (18, 60, 105)

_HERE = os.path.dirname(__file__)
GLYPH_TTF = os.path.join(_HERE, "web", "glyphs", "sg1-glyphs.ttf")
GLYPH_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklm"

def _glyph_font(size):
    try: return ImageFont.truetype(GLYPH_TTF, size)
    except Exception: return ImageFont.load_default()

def _text_font(size):
    import glob as _glob
    candidates = (
        _glob.glob("/usr/share/fonts/**/DejaVuSansMono.ttf", recursive=True)   # Alpine/Debian
        + ["/System/Library/Fonts/Menlo.ttc",                                  # macOS (dev)
           "/System/Library/Fonts/Supplemental/Courier New.ttf"]
        + _glob.glob("/usr/share/fonts/**/*Mono*.ttf", recursive=True))
    for p in candidates:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except Exception: pass
    return ImageFont.load_default()

def _pt(cx, cy, r, deg):
    a = math.radians(deg - 90)
    return (cx + r * math.cos(a), cy + r * math.sin(a))

def _chevron(d, deg, lit):
    """V-shaped chevron marker pointing into the gate."""
    tip   = _pt(CX, CY, R - 14, deg)
    left  = _pt(CX, CY, R + 26, deg - 5.5)
    right = _pt(CX, CY, R + 26, deg + 5.5)
    il    = _pt(CX, CY, R + 22, deg - 3.2)
    ir    = _pt(CX, CY, R + 22, deg + 3.2)
    itip  = _pt(CX, CY, R - 2, deg)
    col = RED if lit else RED_D
    d.polygon([left, tip, right, ir, itip, il], outline=col,
              fill=(RED if lit else None), width=3)

def _frame(t, from_name, addr, message):
    img = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(img)

    n_lock = max(0, min(7, int((t - 1.0) / 0.55) + 1)) if t >= 1.0 else 0
    established = t >= 5.6
    kawoosh = 5.3 <= t < 5.9

    # ---------- event horizon (behind the ring) ----------
    if established or kawoosh:
        rr = int(R - RING_W - 12)
        if kawoosh:
            rr = int(rr * min(1.0, (t - 5.3) / 0.4))
        # smooth radial gradient, core brightest with a slow shimmer
        sh = 0.5 + 0.5 * math.sin(t * 3.0)
        steps = 26
        for k in range(steps, 0, -1):
            frac = k / steps
            q = int(rr * frac)
            mix = (1 - frac) ** 1.4          # 0 edge -> 1 core
            col = tuple(int(EH_EDGE[c] + (EH_CORE[c] - EH_EDGE[c]) * mix
                            * (0.88 + 0.12 * sh)) for c in range(3))
            d.ellipse([CX - q, CY - q, CX + q, CY + q], fill=col)
        # ripple rings drifting outward
        ph = (t * 2.2) % 1.0
        for k in range(3):
            q = int((0.30 + 0.23 * ((ph + k / 3) % 1.0)) * rr)
            d.ellipse([CX - q, CY - q, CX + q, CY + q], outline=EH_MID, width=2)

    # ---------- gate ring ----------
    for rr, w in ((R, 3), (R - RING_W, 2), (R - RING_W - 8, 1)):
        d.ellipse([CX - rr, CY - rr, CX + rr, CY + rr], outline=STEEL, width=w)
    # glyphs around the band
    gf = _glyph_font(26)
    for i in range(N_GLYPHS):
        deg = i * (360 / N_GLYPHS)
        x, y = _pt(CX, CY, R - RING_W / 2, deg)
        ch = GLYPH_CHARS[i]
        lit = established or (i in addr[:n_lock])
        d.text((x, y), ch, font=gf, fill=(WHITE if lit else STEEL_D), anchor="mm")
    # ring tick divisions
    for i in range(N_GLYPHS):
        deg = (i + 0.5) * (360 / N_GLYPHS)
        d.line([_pt(CX, CY, R, deg), _pt(CX, CY, R - RING_W, deg)], fill=STEEL_D, width=1)

    # ---------- chevrons ----------
    for ci, deg in enumerate(CHEV_POS):
        lit = ci in [LOCK_SEQ[k] for k in range(n_lock)]
        _chevron(d, deg, lit)

    # ---------- point of origin watermark (pre-horizon) ----------
    if not (established or kawoosh):
        pf = _glyph_font(120)
        d.text((CX, CY), "A", font=pf, fill=(40, 48, 48), anchor="mm")

    # ---------- right column: locked-glyph boxes + traces ----------
    tf = _text_font(15)
    for k in range(7):
        by = BOX_Y0 + k * (BOX_H + BOX_GAP)
        d.rectangle([BOX_X, by, BOX_X + BOX_W, by + BOX_H], outline=STEEL, width=2)
        if k < n_lock:
            gi = addr[k] if k < len(addr) else 0
            d.text((BOX_X + BOX_W / 2, by + BOX_H / 2 - 4),
                   GLYPH_CHARS[gi], font=_glyph_font(44), fill=WHITE, anchor="mm")
            d.text((BOX_X + 6, by + BOX_H - 14), f"CHEVRON {k+1} LOCKED",
                   font=_text_font(10), fill=RED, anchor="lm")
            # red trace from its chevron to the box — an arc that HUGS the ring
            # (radial stub -> arc around the gate at a staggered radius -> exit
            #  on the right side -> orthogonal run to the box). Never crosses
            #  the gate or the name readout.
            cd = CHEV_POS[LOCK_SEQ[k]]
            Rc = R + 38 + k * 8                            # staggered trace radius
            lane_x = 924 + k * 13                          # vertical lane per box
            exit_deg = 115 if 120 <= cd <= 240 else 50     # bottom chevrons exit lower
            d.line([_pt(CX, CY, R + 24, cd), _pt(CX, CY, Rc, cd)], fill=RED, width=2)
            bbox = [CX - Rc, CY - Rc, CX + Rc, CY + Rc]
            if cd != exit_deg:
                if 120 <= cd <= 240:                       # ccw to 115°
                    d.arc(bbox, exit_deg - 90, cd - 90, fill=RED, width=2)
                else:                                      # cw to 50°
                    d.arc(bbox, cd - 90, exit_deg - 90, fill=RED, width=2)
            ex, ey = _pt(CX, CY, Rc, exit_deg)
            d.line([(ex, ey), (lane_x, ey), (lane_x, by + BOX_H / 2),
                    (BOX_X, by + BOX_H / 2)], fill=RED, width=2)

    # ---------- banner ----------
    if established:
        d.text((30, 24), "INCOMING WORMHOLE — CONNECTION ESTABLISHED",
               font=_text_font(24), fill=EH_CORE, anchor="lm")
    else:
        if int(t * 2.5) % 2 == 0:      # flash
            d.text((30, 24), "⚠ UNSCHEDULED OFF-WORLD ACTIVATION",
                   font=_text_font(24), fill=RED, anchor="lm")

    # ---------- name readout between tick rulers ----------
    ry = 636
    for yy in (ry - 34, ry + 34):
        d.line([(150, yy), (860, yy)], fill=STEEL, width=2)
        for xx in range(150, 861, 18):
            d.line([(xx, yy - (4 if yy < ry else 0)), (xx, yy + (0 if yy < ry else 4))],
                   fill=STEEL, width=1)
    d.text((505, ry), from_name.upper()[:24], font=_text_font(44), fill=STEEL, anchor="mm")

    # ---------- message (after establish) ----------
    if established and message:
        d.text((505, 694), f'"{message[:70]}"', font=_text_font(20), fill=EH_CORE, anchor="mm")

    # dialing address readout under the boxes
    af = _glyph_font(30)
    shown = addr[:n_lock] if not established else addr[:7]
    d.text((BOX_X, 682), "ORIGIN:", font=_text_font(14), fill=STEEL_D, anchor="lm")
    d.text((BOX_X + 70, 682), "".join(GLYPH_CHARS[g] for g in shown),
           font=af, fill=WHITE, anchor="lm")

    return img

SOUND_DIR = os.path.join(_HERE, "web", "sounds")

def _audio_args():
    """Timed soundtrack: klaxon -> 7 chevron locks -> kawoosh -> wormhole hum.
    Returns (extra_inputs, filter_complex, map_args). Falls back to silence if
    the sound files are missing."""
    cues = [("unscheduled.mp3", 0.0, 1.0)]
    cues += [("chevron_in.mp3", 1.0 + k * 0.55, 0.9) for k in range(7)]
    cues += [("gate_open.mp3", 5.3, 1.0), ("gate_travel.mp3", 6.0, 0.55)]
    cues = [(os.path.join(SOUND_DIR, f), t, v) for f, t, v in cues]
    if not all(os.path.exists(f) for f, _, _ in cues):
        return (["-f", "lavfi", "-t", str(DUR), "-i", "anullsrc=r=48000:cl=stereo"],
                None, ["-map", "0:v", "-map", "1:a"])
    inputs, chains = [], []
    for i, (f, t, vol) in enumerate(cues):
        inputs += ["-i", f]
        ms = int(t * 1000)
        chains.append(f"[{i+1}:a]adelay={ms}|{ms},volume={vol}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(cues)))
    fc = (";".join(chains) +
          f";{mix}amix=inputs={len(cues)}:normalize=0,alimiter=limit=0.85:level=disabled,"
          f"atrim=0:{DUR},aresample=48000[aout]")
    return inputs, fc, ["-map", "0:v", "-map", "[aout]"]

def render(out_path, from_name, from_addr, message, glyph_symbols=None):
    addr = [g for g in (from_addr or []) if 0 <= g < N_GLYPHS][:7]
    tmp = tempfile.mkdtemp(prefix="sgvid_")
    try:
        n = int(DUR * FPS)
        for f in range(n):
            _frame(f / FPS, from_name, addr, message).save(os.path.join(tmp, f"f{f:04d}.png"))
        ff = shutil.which("ffmpeg") or "ffmpeg"
        a_in, fc, a_map = _audio_args()
        cmd = [ff, "-y", "-framerate", str(FPS), "-i", os.path.join(tmp, "f%04d.png")] + a_in
        if fc:
            cmd += ["-filter_complex", fc]
        cmd += a_map + ["-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-ar", "48000",
                        "-t", str(DUR), "-movflags", "+faststart", out_path]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    out = render("/tmp/incoming_test.mp4", "Stargate Command",
                 [32, 26, 3, 2, 5, 31, 0], "SG-1 requesting immediate return.", None)
    print("wrote", out)
