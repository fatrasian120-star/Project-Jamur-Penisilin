#!/usr/bin/env python3
"""Render YouTube Short animasi cerita (1080x1920, 30 fps, H.264 + AAC).

Karakter kartun 2D di dunia berlapis pseudo-3D (parallax 4 lapis, depth-of-field,
sinar cahaya, vignette), kamera bergerak, transisi crossfade, efek suara sintetis,
musik latar per suasana, dan narasi TTS (edge-tts -> espeak-ng -> tanpa suara).

Pakai:
  python3 render_cerita.py storyboard.json video.mp4 [--suara id-ID-ArdiNeural] [--cepat] [--tanpa-suara]
Butuh: Python 3, Pillow, numpy, ffmpeg. Opsional: edge-tts (online) atau espeak-ng.
"""
import json, math, os, random, shutil, subprocess, sys, tempfile, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 30, 44100
INK = (29, 24, 48)
SHADOW = (88, 70, 150)
HORIZON = 1150
FEET = 1310
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = [os.path.join(HERE, "fonts", "Poppins-Bold.ttf"),
         "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]
INDOOR = ("ruangan", "lab", "rumahsakit", "dapur")
_fc = {}


def font(size):
    size = max(int(size), 8)
    if size not in _fc:
        _fc[size] = next((ImageFont.truetype(p, size) for p in FONTS if os.path.exists(p)),
                         None) or ImageFont.load_default()
    return _fc[size]


def rgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def ease(t):
    t = clamp(t); return t * t * (3 - 2 * t)


def back(t):
    t = clamp(t); return 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2


# ---------------------------------------------------------------- dunia / set
SETS = {  # langit atas, langit horizon, siluet, tanah dekat, tanah jauh
    "kota":       ("#3b3a8f", "#ffb36b", "#6a5fb8", "#c98a6b", "#e6a77a"),
    "desa":       ("#4a4aa0", "#ffc27a", "#7a6cc0", "#c79a5e", "#e8b679"),
    "istana":     ("#3d2f86", "#ffa865", "#7b5bb0", "#d39a6a", "#f0bb85"),
    "laut":       ("#3a4a9c", "#ffbf80", "#6e7fc8", "#3f6fb8", "#7fa6d8"),
    "gurun":      ("#4b3c96", "#ffb070", "#a06aa8", "#e0a060", "#f5c27e"),
    "ruangan":    ("#7a4f7d", "#f2b98a", "#8a5f8f", "#9a6a55", "#b98468"),
    "malam":      ("#141237", "#4a3c8c", "#2e2a66", "#3b3570", "#55498a"),
    "lab":        ("#3e5c6e", "#e9b98a", "#5b6f7a", "#6e4c3a", "#9c7052"),
    "rumahsakit": ("#8fb3ad", "#f6e4c6", "#b9cbc4", "#9fb1ae", "#d3dfdb"),
    "dapur":      ("#e9c9a0", "#f7e2c2", "#d9b48c", "#b07f5c", "#d4a47c"),
}
_bgc = {}


def flask(d, x, y, s, liquid, alpha=255):
    o = dict(outline=INK + (alpha,), width=max(int(6 * s), 2))
    d.polygon([(x - 14 * s, y - 120 * s), (x + 14 * s, y - 120 * s), (x + 14 * s, y - 70 * s),
               (x + 55 * s, y), (x - 55 * s, y), (x - 14 * s, y - 70 * s)], fill=(225, 240, 245, alpha), **o)
    d.polygon([(x - 33 * s, y - 35 * s), (x + 33 * s, y - 35 * s), (x + 52 * s, y - 3 * s), (x - 52 * s, y - 3 * s)],
              fill=liquid + (alpha,))
    d.line([(x - 22 * s, y - 100 * s), (x - 22 * s, y - 60 * s)], fill=(255, 255, 255, alpha), width=max(int(5 * s), 2))


def build_set(name):
    if name in _bgc: return _bgc[name]
    st, sh, sil, gn, gf = [rgb(c) for c in SETS.get(name, SETS["kota"])]
    rnd = random.Random(sum(map(ord, name)))
    FW, NW, GW = W + 260, W + 520, W + 800
    far = Image.new("RGB", (FW, H))
    d = ImageDraw.Draw(far)
    for y in range(HORIZON):
        d.line([(0, y), (FW, y)], fill=mix(st, sh, (y / HORIZON) ** 1.6))
    if name not in INDOOR:
        glow = Image.new("RGBA", (FW, H), (0, 0, 0, 0))
        g = ImageDraw.Draw(glow)
        sx, sy = int(FW * 0.72), HORIZON - 170
        col = (255, 236, 180) if name != "malam" else (235, 235, 255)
        g.ellipse([sx - 330, sy - 330, sx + 330, sy + 330], fill=col + (90,))
        glow = glow.filter(ImageFilter.GaussianBlur(90))
        far.paste(glow, (0, 0), glow)
        d = ImageDraw.Draw(far)
        d.ellipse([sx - 120, sy - 120, sx + 120, sy + 120], fill=col)
        if name == "malam":
            for _ in range(70):
                x, y = rnd.randint(0, FW), rnd.randint(0, HORIZON - 200)
                d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 230))
    far_sil = mix(sil, sh, 0.25)
    if name in ("kota", "malam"):
        x = 0
        while x < FW:
            w, h = rnd.randint(90, 180), rnd.randint(220, 520)
            d.rectangle([x, HORIZON - h, x + w, HORIZON], fill=far_sil); x += w + rnd.randint(0, 20)
    elif name in ("desa", "istana", "laut"):
        pts = [(0, HORIZON)] + [(x, HORIZON - 120 - 90 * math.sin(x / 210 + 1) - 40 * math.sin(x / 77))
                               for x in range(0, FW + 40, 40)] + [(FW, HORIZON)]
        d.polygon(pts, fill=far_sil)
    elif name == "gurun":
        for cx in (200, 760, 1150):
            d.polygon([(cx - 260, HORIZON), (cx, HORIZON - 330), (cx + 260, HORIZON)], fill=far_sil)
    elif name == "ruangan":
        d.rectangle([0, 0, FW, HORIZON], fill=(214, 150, 120))
        for wx in (160, 760):
            d.rectangle([wx, 330, wx + 300, 760], fill=(255, 196, 130), outline=INK, width=10)
            d.line([(wx + 150, 330), (wx + 150, 760)], fill=INK, width=8)
            d.line([(wx, 545), (wx + 300, 545)], fill=INK, width=8)
        d.rectangle([0, HORIZON - 60, FW, HORIZON], fill=(160, 100, 90))
    elif name == "lab":
        for y in range(HORIZON):
            d.line([(0, y), (FW, y)], fill=mix((66, 96, 104), (176, 150, 112), (y / HORIZON) ** 1.3))
        for y in range(700, HORIZON, 60):  # ubin dinding
            d.line([(0, y), (FW, y)], fill=(120, 140, 130), width=3)
        for x in range(0, FW, 60):
            d.line([(x, 700), (x, HORIZON)], fill=(120, 140, 130), width=3)
        d.rectangle([0, 690, FW, 705], fill=(92, 70, 58))
        wx = 720  # jendela besar bercahaya
        d.rectangle([wx, 170, wx + 380, 640], fill=(255, 214, 150), outline=INK, width=12)
        for k in (1, 2):
            d.line([(wx + k * 127, 170), (wx + k * 127, 640)], fill=INK, width=9)
        d.line([(wx, 405), (wx + 380, 405)], fill=INK, width=9)
        for i, sy in enumerate((330, 520)):  # rak botol
            d.rectangle([60, sy, 560, sy + 22], fill=(110, 78, 60), outline=INK, width=6)
            for j, bx in enumerate(range(100, 540, 80)):
                c = [(214, 90, 80), (90, 140, 210), (240, 190, 80), (150, 110, 200), (110, 190, 170)][(i + j) % 5]
                flask(d, bx, sy, 0.62 + 0.12 * ((i + j) % 2), c)
        d.ellipse([600, 120, 700, 220], fill=(250, 240, 220), outline=INK, width=8)
        d.line([(650, 170), (650, 135)], fill=INK, width=6); d.line([(650, 170), (678, 178)], fill=INK, width=6)
    elif name == "rumahsakit":
        for y in range(HORIZON):
            d.line([(0, y), (FW, y)], fill=mix((196, 222, 214), (246, 232, 206), (y / HORIZON) ** 1.2))
        d.rectangle([0, 760, FW, HORIZON], fill=(160, 196, 186))
        d.rectangle([0, 750, FW, 768], fill=(120, 150, 145))
        for wx in (120, 760):
            d.rectangle([wx, 260, wx + 260, 640], fill=(255, 226, 170), outline=INK, width=10)
            d.line([(wx + 130, 260), (wx + 130, 640)], fill=INK, width=8)
        cx = 560
        d.rounded_rectangle([cx - 90, 300, cx + 90, 480], 20, fill=(255, 255, 255), outline=INK, width=8)
        d.rectangle([cx - 22, 330, cx + 22, 450], fill=(220, 60, 60)); d.rectangle([cx - 60, 368, cx + 60, 412], fill=(220, 60, 60))
    elif name == "dapur":
        for y in range(HORIZON):
            d.line([(0, y), (FW, y)], fill=mix((238, 214, 178), (250, 230, 200), y / HORIZON))
        for y in range(700, HORIZON, 55):  # ubin backsplash
            d.line([(0, y), (FW, y)], fill=(214, 190, 160), width=3)
        for x in range(0, FW, 55):
            d.line([(x, 700), (x, HORIZON)], fill=(214, 190, 160), width=3)
        for cx0 in range(20, FW, 250):  # lemari atas
            d.rounded_rectangle([cx0, 230, cx0 + 230, 560], 14, fill=(122, 160, 168), outline=INK, width=9)
            d.rounded_rectangle([cx0 + 100, 470, cx0 + 130, 485], 6, fill=(240, 220, 160), outline=INK, width=4)
        d.rectangle([0, 600, FW, 618], fill=(150, 110, 80))
        for i, bx in enumerate(range(80, FW, 190)):
            c = [(214, 90, 80), (240, 190, 80), (110, 170, 150)][i % 3]
            d.ellipse([bx - 40, 625, bx + 40, 690], fill=c, outline=INK, width=6)
    far = far.filter(ImageFilter.GaussianBlur(2.2))  # depth-of-field: latar jauh sedikit buram

    near = Image.new("RGBA", (NW, H), (0, 0, 0, 0))
    n = ImageDraw.Draw(near)
    for y in range(HORIZON, H):
        n.line([(0, y), (NW, y)], fill=mix(gf, gn, ((y - HORIZON) / (H - HORIZON)) ** 0.8) + (255,))
    if name == "laut":
        for y in range(HORIZON + 20, H, 60):
            n.line([(0, y), (NW, y)], fill=mix(gf, (255, 220, 170), 0.35) + (160,), width=6)
        n.rectangle([0, FEET - 60, NW, H], fill=(150, 95, 70, 255))
        for x in range(0, NW, 120):
            n.line([(x, FEET - 60), (x, H)], fill=INK + (255,), width=6)
        n.line([(0, FEET - 60), (NW, FEET - 60)], fill=INK + (255,), width=8)
    else:
        vx = NW // 2  # garis perspektif lantai -> kesan ruang 3D
        for k in range(-12, 13):
            n.line([(vx + k * 40, HORIZON), (vx + k * 260, H)], fill=mix(gn, SHADOW, 0.25) + (55,), width=4)
        if name in INDOOR:
            yy, gap = HORIZON + 25, 25
            while yy < H:
                n.line([(0, yy), (NW, yy)], fill=mix(gn, SHADOW, 0.3) + (60,), width=3)
                gap *= 1.35; yy += int(gap)
    mid = mix(sil, (255, 190, 140), 0.25)
    if name in ("kota", "malam"):
        x = 20
        while x < NW:
            w, h = rnd.randint(170, 260), rnd.randint(330, 560)
            base = mix(mid, SHADOW, rnd.random() * 0.3)
            n.rectangle([x, HORIZON - h, x + w, HORIZON + 10], fill=base + (255,), outline=INK + (255,), width=8)
            n.rectangle([x + w - 34, HORIZON - h + 8, x + w - 8, HORIZON + 4], fill=(255, 200, 140, 120))
            for wy in range(HORIZON - h + 40, HORIZON - 40, 70):
                for wx in range(x + 25, x + w - 40, 55):
                    lit = rnd.random() < (0.7 if name == "malam" else 0.35)
                    n.rectangle([wx, wy, wx + 28, wy + 38], fill=((255, 214, 120) if lit else mix(base, INK, .3)) + (255,))
            x += w + rnd.randint(30, 80)
    elif name == "desa":
        for x in range(30, NW, 330):
            c = mix((235, 170, 120), SHADOW, rnd.random() * 0.3)
            n.rectangle([x, HORIZON - 190, x + 220, HORIZON + 10], fill=c + (255,), outline=INK + (255,), width=8)
            n.polygon([(x - 30, HORIZON - 185), (x + 110, HORIZON - 320), (x + 250, HORIZON - 185)],
                      fill=(190, 80, 70, 255), outline=INK + (255,), width=8)
            n.rectangle([x + 85, HORIZON - 100, x + 135, HORIZON + 10], fill=(110, 60, 60, 255), outline=INK + (255,), width=6)
            tx = x + 280
            n.line([(tx, HORIZON + 10), (tx, HORIZON - 120)], fill=INK + (255,), width=14)
            n.ellipse([tx - 70, HORIZON - 260, tx + 70, HORIZON - 110], fill=(70, 130, 120, 255), outline=INK + (255,), width=8)
    elif name == "istana":
        n.rectangle([60, HORIZON - 470, NW - 60, HORIZON + 10], fill=(232, 176, 128, 255), outline=INK + (255,), width=10)
        n.polygon([(20, HORIZON - 465), (NW // 2, HORIZON - 700), (NW - 20, HORIZON - 465)],
                  fill=(196, 72, 72, 255), outline=INK + (255,), width=10)
        for x in range(130, NW - 100, 150):
            n.rectangle([x, HORIZON - 440, x + 50, HORIZON], fill=(255, 222, 170, 255), outline=INK + (255,), width=7)
        n.rectangle([NW // 2 - 90, HORIZON - 260, NW // 2 + 90, HORIZON + 10], fill=(120, 60, 70, 255), outline=INK + (255,), width=8)
    elif name == "gurun":
        for x in range(0, NW, 400):
            n.ellipse([x - 200, HORIZON - 70, x + 300, HORIZON + 90], fill=mix(gf, (255, 220, 160), .3) + (255,))
    elif name == "ruangan":
        n.rectangle([60, HORIZON - 380, 340, HORIZON - 360], fill=(120, 70, 60, 255), outline=INK + (255,), width=6)
        for i, bx in enumerate(range(75, 320, 45)):
            n.rectangle([bx, HORIZON - 470 + (i % 2) * 20, bx + 35, HORIZON - 380],
                        fill=[(200, 80, 80), (80, 110, 190), (230, 180, 90)][i % 3] + (255,), outline=INK + (255,), width=4)
    elif name == "lab":  # meja panjang di belakang, penuh alat
        n.rectangle([0, HORIZON - 150, NW, HORIZON + 10], fill=(128, 88, 64, 255), outline=INK + (255,), width=8)
        n.rectangle([0, HORIZON - 175, NW, HORIZON - 150], fill=(70, 70, 82, 255), outline=INK + (255,), width=8)
        for i, bx in enumerate(range(70, NW, 150)):
            c = [(214, 90, 80), (90, 140, 210), (240, 190, 80), (110, 190, 170)][i % 4]
            if i % 3 == 1:  # tumpukan cawan petri
                for k in range(3):
                    n.ellipse([bx - 50, HORIZON - 195 - k * 18, bx + 50, HORIZON - 165 - k * 18],
                              fill=(220, 236, 240, 255), outline=INK + (255,), width=5)
            else:
                flask(n, bx, HORIZON - 175, 0.8, c)
    elif name == "rumahsakit":  # deretan ranjang
        for bx in range(40, NW, 360):
            n.rectangle([bx, HORIZON - 120, bx + 260, HORIZON - 60], fill=(250, 250, 250, 255), outline=INK + (255,), width=7)
            n.rectangle([bx + 70, HORIZON - 125, bx + 260, HORIZON - 75], fill=(110, 150, 210, 255), outline=INK + (255,), width=6)
            n.ellipse([bx + 8, HORIZON - 150, bx + 70, HORIZON - 100], fill=(255, 255, 255, 255), outline=INK + (255,), width=6)
            for lx in (bx + 10, bx + 240):
                n.line([(lx, HORIZON - 60), (lx, HORIZON + 10)], fill=INK + (255,), width=8)
            n.rectangle([bx - 6, HORIZON - 190, bx + 6, HORIZON + 10], fill=(150, 160, 175, 255), outline=INK + (255,), width=4)

    elif name == "dapur":  # konter dapur
        n.rectangle([0, HORIZON - 150, NW, HORIZON + 10], fill=(122, 160, 168, 255), outline=INK + (255,), width=8)
        n.rectangle([0, HORIZON - 178, NW, HORIZON - 150], fill=(240, 236, 228, 255), outline=INK + (255,), width=8)
        for cx0 in range(0, NW, 220):
            n.line([(cx0, HORIZON - 150), (cx0, HORIZON + 10)], fill=INK + (255,), width=6)
            n.rounded_rectangle([cx0 + 95, HORIZON - 120, cx0 + 125, HORIZON - 105], 6, fill=(240, 220, 160, 255), outline=INK + (255,), width=4)

    # lapisan depan (foreground) yang bergerak lebih cepat dari kamera -> kedalaman 3D
    fg = Image.new("RGBA", (GW, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(fg)
    if name == "lab":
        for gx, c in ((330, (214, 90, 80)), (GW - 330, (90, 140, 210))):
            flask(g, gx, H - 30, 2.4, c, 235)
    elif name == "rumahsakit":
        g.rectangle([300, 0, 420, H], fill=(236, 196, 160, 235))
        for k in range(300, 420, 30):
            g.line([(k, 0), (k, H)], fill=(200, 150, 120, 235), width=6)
    elif name in ("kota", "desa", "istana"):
        for gx in (330, GW - 330):
            g.ellipse([gx - 220, H - 230, gx + 220, H + 160], fill=(60, 110, 100, 230), outline=INK + (230,), width=10)
    fg = fg.filter(ImageFilter.GaussianBlur(7))
    _bgc[name] = (far, near, fg)
    return _bgc[name]


_atc = {}


def atmosphere(name):
    """Overlay layar penuh: sinar cahaya + vignette (kesan sinematik/3D)."""
    if name in _atc: return _atc[name]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = ((xx - W / 2) / (W * 0.78)) ** 2 + ((yy - H * 0.45) / (H * 0.72)) ** 2
    vig = np.clip((v - 0.32) * 0.95, 0, 0.6)
    a = np.zeros((H, W, 4), np.uint8)
    a[..., 0], a[..., 1], a[..., 2] = 22, 12, 44
    a[..., 3] = (vig * 255).astype(np.uint8)
    over = Image.fromarray(a, "RGBA")
    if name != "malam":
        beams = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        b = ImageDraw.Draw(beams)
        strength = 46 if name in INDOOR else 30
        for x0, w in ((760, 140), (930, 80), (600, 70)):
            b.polygon([(x0, 0), (x0 + w, 0), (x0 + w - 560, H * 0.78), (x0 - 560 - w * 1.6, H * 0.78)],
                      fill=(255, 236, 190, strength))
        beams = beams.filter(ImageFilter.GaussianBlur(45))
        over = Image.alpha_composite(beams, over)
    _atc[name] = over
    return over


# ---------------------------------------------------------------- karakter
def draw_hat(d, kind, x, cy, r, f, col):
    o = dict(outline=INK, width=8)
    if kind == "mahkota":
        y = cy - r + 15
        d.polygon([(x - 70, y), (x - 80, y - 90), (x - 35, y - 45), (x, y - 105), (x + 35, y - 45),
                   (x + 80, y - 90), (x + 70, y)], fill=(255, 200, 60), **o)
    elif kind == "topi":
        d.chord([x - r, cy - r - 10, x + r, cy + r - 40], 180, 360, fill=col, **o)
        d.rounded_rectangle([x + (f * 20) - 40 if f > 0 else x - r - 60, cy - 55,
                             x + r + 60 if f > 0 else x - f * 20 + 40, cy - 30], 10, fill=col, **o)
    elif kind == "peci":
        d.rounded_rectangle([x - 92, cy - r - 25, x + 92, cy - r + 50], 14, fill=(30, 30, 40), **o)
    elif kind == "caping":
        d.polygon([(x - r - 70, cy - 40), (x, cy - r - 100), (x + r + 70, cy - 40)], fill=(225, 185, 110), **o)
    elif kind == "helm":
        d.chord([x - r - 8, cy - r - 12, x + r + 8, cy + r - 20], 180, 360, fill=(120, 135, 95), **o)
    elif kind == "rambut":
        d.chord([x - r + 4, cy - r + 2, x + r - 4, cy + r - 60], 180, 360, fill=col, **o)
    elif kind == "topi-pelaut":
        d.chord([x - r, cy - r - 5, x + r, cy + r - 50], 180, 360, fill=(240, 240, 250), **o)
        d.rectangle([x - r - 10, cy - 55, x + r + 10, cy - 35], fill=(40, 60, 120), **o)
    elif kind == "topi-perawat":
        d.rounded_rectangle([x - 70, cy - r - 30, x + 70, cy - r + 25], 10, fill=(255, 255, 255), **o)
        d.rectangle([x - 8, cy - r - 22, x + 8, cy - r + 15], fill=(220, 60, 60))
        d.rectangle([x - 20, cy - r - 10, x + 20, cy - r + 4], fill=(220, 60, 60))


def draw_char(d, ch, x, y, s, f, act, t, mood_t):
    body, skin = rgb(ch.get("warna", "#e76f51")), rgb(ch.get("kulit", "#ffd6a5"))
    lw = max(int(8 * s), 3)
    bob = math.sin(t * 4) * 5 * s
    walk = act == "jalan"
    jump = 0
    if act == "kaget": jump = -abs(math.sin(clamp(mood_t / 0.5) * math.pi)) * 90 * s
    if act == "senang": jump = -abs(math.sin(t * 7)) * 50 * s
    shake = math.sin(t * 40) * 6 * s if act == "tertawa" else 0
    x, y = x + shake, y + jump
    d.ellipse([x - 150 * s, y - 18 * s - jump, x + 60 * s, y + 18 * s - jump], fill=SHADOW + (110,))
    hip = y - 110 * s + bob
    sw = math.sin(t * 11) * 32 * s if walk else 0
    for side, k in ((-1, 1), (1, -1)):
        fx = x + side * 24 * s + k * sw
        d.line([(x + side * 24 * s, hip), (fx, y - 8 * s)], fill=INK, width=int(15 * s))
        d.ellipse([fx - 22 * s + f * 8 * s, y - 20 * s, fx + 22 * s + f * 8 * s, y + 4 * s], fill=INK)
    bx0, by0, bx1, by1 = x - 78 * s, hip - 195 * s, x + 78 * s, hip + 18 * s
    d.ellipse([bx0, by0, bx1, by1], fill=mix(body, (255, 230, 190), 0.45))
    d.ellipse([bx0 - 10 * s, by0 + 6 * s, bx1 - 18 * s, by1], fill=body)
    if ch.get("jas"):  # jas lab: kerah V + dasi + kancing
        d.polygon([(x - 34 * s, by0 + 18 * s), (x, by0 + 95 * s), (x + 34 * s, by0 + 18 * s)], fill=(120, 150, 190))
        d.polygon([(x - 9 * s, by0 + 30 * s), (x + 9 * s, by0 + 30 * s), (x + 13 * s, by0 + 92 * s), (x, by0 + 108 * s),
                   (x - 13 * s, by0 + 92 * s)], fill=rgb(ch.get("warna_dasi", "#b23a48")), outline=INK, width=max(lw - 4, 2))
        d.line([(x - 34 * s, by0 + 18 * s), (x - 4 * s, by0 + 130 * s)], fill=INK, width=max(lw - 3, 2))
        d.line([(x + 34 * s, by0 + 18 * s), (x + 4 * s, by0 + 130 * s)], fill=INK, width=max(lw - 3, 2))
        for k in range(2):
            d.ellipse([x - 6 * s, by0 + 140 * s + k * 30 * s, x + 6 * s, by0 + 152 * s + k * 30 * s], fill=INK)
    d.ellipse([bx0, by0, bx1, by1], outline=INK, width=lw)
    shy = hip - 145 * s
    swing = math.sin(t * 11) * 25 if walk else 0
    hands = []

    def arm(side, ang):
        sx = x + side * 62 * s
        a = math.radians(ang)
        ex, ey = sx + math.cos(a) * 105 * s * side, shy + math.sin(a) * 105 * s
        d.line([(sx, shy), (ex, ey)], fill=INK, width=int(13 * s))
        d.ellipse([ex - 14 * s, ey - 14 * s, ex + 14 * s, ey + 14 * s], fill=skin, outline=INK, width=max(lw - 3, 2))
        hands.append((side, ex, ey))
    if act == "tunjuk":
        arm(f, -8); arm(-f, 75)
    elif act == "tertawa":
        arm(-1, 40 + 10 * math.sin(t * 20)); arm(1, 40 + 10 * math.sin(t * 20 + 1))
    elif act == "kaget":
        arm(-1, -60); arm(1, -60)
    elif act == "senang":
        arm(-1, -70 + 15 * math.sin(t * 7)); arm(1, -70 + 15 * math.sin(t * 7))
    elif act == "sombong":
        d.line([(x - 60 * s, shy + 30 * s), (x + 60 * s, shy + 45 * s)], fill=INK, width=int(16 * s))
        d.line([(x + 60 * s, shy + 30 * s), (x - 60 * s, shy + 45 * s)], fill=INK, width=int(16 * s))
    elif act == "pikir":
        arm(-f, 80); arm(f, -95)
    elif act == "sedih":
        arm(-1, 85); arm(1, 85)
    elif act == "bicara":
        arm(-f, 80); arm(f, -25 - 30 * abs(math.sin(t * 5)))
    else:
        arm(-1, 80 + swing); arm(1, 80 - swing)
    bawa = ch.get("_bawa")
    if bawa == "koper":
        hx, hy = next(((ex, ey) for sd, ex, ey in hands if sd == -f), (x - f * 90 * s, shy + 100 * s))
        d.line([(hx - 18 * s, hy), (hx - 18 * s, hy + 20 * s)], fill=INK, width=int(7 * s))
        d.line([(hx + 18 * s, hy), (hx + 18 * s, hy + 20 * s)], fill=INK, width=int(7 * s))
        d.line([(hx - 18 * s, hy), (hx + 18 * s, hy)], fill=INK, width=int(7 * s))
        d.rounded_rectangle([hx - 62 * s, hy + 18 * s, hx + 62 * s, hy + 110 * s], int(12 * s), fill=(150, 90, 55), outline=INK, width=lw)
        d.line([(hx - 62 * s, hy + 55 * s), (hx + 62 * s, hy + 55 * s)], fill=(110, 60, 40), width=int(8 * s))
    r = 118 * s
    cy = hip - 285 * s + (8 * s if act == "sedih" else 0) - (6 * s if act == "sombong" else 0)
    hat = ch.get("topi", "none")
    if hat == "kerudung":
        d.ellipse([x - r * 1.18, cy - r * 1.18, x + r * 1.18, cy + r * 1.3], fill=rgb(ch.get("warna_topi", "#9b5de5")), outline=INK, width=lw)
        r *= 0.92
    d.ellipse([x - r, cy - r, x + r, cy + r], fill=mix(skin, (255, 245, 225), 0.5))
    d.ellipse([x - r - 9 * s, cy - r + 5 * s, x + r - 16 * s, cy + r], fill=skin)
    d.ellipse([x - r, cy - r, x + r, cy + r], outline=INK, width=lw)
    if ch.get("kumis"):
        d.chord([x + f * 22 * s - 42 * s, cy + 28 * s, x + f * 22 * s + 42 * s, cy + 58 * s], 180, 360,
                fill=rgb(ch.get("warna_rambut", "#5a4a42")), outline=INK, width=max(lw - 4, 2))
    if ch.get("jenggot"):
        d.chord([x - r * 0.8, cy + r * 0.05, x + r * 0.8, cy + r * 1.35], 0, 180, fill=(235, 235, 240), outline=INK, width=lw)
    ex = x + f * 22 * s
    ey = cy - 12 * s
    blink = (t % 3.3) < 0.12
    for side in (-1, 1):
        px = ex + side * 40 * s
        if act in ("kaget",):
            d.ellipse([px - 26 * s, ey - 30 * s, px + 26 * s, ey + 30 * s], fill=(255, 255, 255), outline=INK, width=max(lw - 2, 2))
            d.ellipse([px - 10 * s + f * 6 * s, ey - 10 * s, px + 10 * s + f * 6 * s, ey + 10 * s], fill=INK)
        elif blink or act in ("tertawa",):
            d.arc([px - 16 * s, ey - 12 * s, px + 16 * s, ey + 12 * s], 200, 340, fill=INK, width=int(7 * s))
        elif act == "sombong":
            d.line([(px - 16 * s, ey), (px + 16 * s, ey)], fill=INK, width=int(8 * s))
        else:
            d.ellipse([px - 13 * s, ey - 15 * s, px + 13 * s, ey + 15 * s], fill=INK)
        if ch.get("kacamata"):
            d.ellipse([px - 31 * s, ey - 31 * s, px + 31 * s, ey + 31 * s], outline=INK, width=max(int(6 * s), 2))
        if act in ("sedih", "kaget", "pikir"):
            tilt = -1 if act == "sedih" else 1
            d.line([(px - 20 * s, ey - 42 * s - side * tilt * 8 * s), (px + 20 * s, ey - 42 * s + side * tilt * 8 * s)], fill=INK, width=int(7 * s))
    if ch.get("kacamata"):
        d.line([(ex - 9 * s, ey - 4 * s), (ex + 9 * s, ey - 4 * s)], fill=INK, width=max(int(6 * s), 2))
    for side in (-1, 1):
        d.ellipse([ex + side * 72 * s - 18 * s, ey + 28 * s, ex + side * 72 * s + 18 * s, ey + 44 * s], fill=(255, 130, 130, 140))
    mx, my = ex, cy + 52 * s + (14 * s if ch.get("kumis") else 0)
    if act == "tertawa":
        d.chord([mx - 42 * s, my - 28 * s, mx + 42 * s, my + 40 * s], 0, 180, fill=(140, 30, 50), outline=INK, width=lw)
    elif act in ("bicara",):
        o = abs(math.sin(t * 17)) * 22 * s + 4 * s
        d.ellipse([mx - 18 * s, my - o / 2, mx + 18 * s, my + o / 2], fill=(140, 30, 50), outline=INK, width=max(lw - 3, 2))
    elif act == "kaget":
        d.ellipse([mx - 16 * s, my - 18 * s, mx + 16 * s, my + 18 * s], fill=(140, 30, 50), outline=INK, width=max(lw - 3, 2))
    elif act == "sedih":
        d.arc([mx - 26 * s, my, mx + 26 * s, my + 30 * s], 200, 340, fill=INK, width=int(7 * s))
    elif act == "sombong":
        d.arc([mx - 30 * s + f * 10 * s, my - 26 * s, mx + 30 * s + f * 10 * s, my + 10 * s], 20 if f > 0 else 70, 110 if f > 0 else 160, fill=INK, width=int(7 * s))
    else:
        d.arc([mx - 26 * s, my - 22 * s, mx + 26 * s, my + 10 * s], 30, 150, fill=INK, width=int(7 * s))
    if hat not in ("none", "kerudung"):
        col = ch.get("warna_topi") or (ch.get("warna_rambut", "#3c2828") if hat == "rambut" else "#457b9d")
        draw_hat(d, hat, x, cy, r, f, rgb(col))
    if act == "tertawa" and int(t * 4) % 2 == 0:
        d.text((x + f * 150 * s, cy - r - 10 * s), "HA HA", font=font(54 * s), anchor="mm", fill=(255, 255, 255), stroke_width=6, stroke_fill=INK)
    if act == "kaget":
        d.text((x, cy - r - 70 * s), "!", font=font(130 * s), anchor="mm", fill=(255, 220, 60), stroke_width=8, stroke_fill=INK)
    if act == "pikir":
        for i in range(3):
            if (t * 2) % 3 > i:
                d.ellipse([x + f * (r + 20 * s + i * 32 * s) - 10 * s, cy - r - i * 25 * s - 10 * s, x + f * (r + 20 * s + i * 32 * s) + 10 * s, cy - r - i * 25 * s + 10 * s], fill=(255, 255, 255), outline=INK, width=4)
    if act == "sedih":
        ty = ey + 25 * s + (t * 120 % 80) * s
        d.ellipse([ex + 40 * s - 8 * s, ty, ex + 40 * s + 8 * s, ty + 22 * s], fill=(120, 190, 255))
    if act == "senang":
        for i in range(4):
            a = t * 3 + i * 1.57
            sx2, sy2 = x + math.cos(a) * (r + 60 * s), cy + math.sin(a) * (r + 40 * s) - 20 * s
            sparkle(d, sx2, sy2, 16 * s, (255, 230, 90))
    return (x, cy - r)


def sparkle(d, x, y, r, col):
    d.polygon([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y), (x + r * 0.28, y + r * 0.28),
               (x, y + r), (x - r * 0.28, y + r * 0.28), (x - r, y), (x - r * 0.28, y - r * 0.28)], fill=col, outline=INK, width=3)


# ---------------------------------------------------------------- properti
def phase(t, dur, start, length):
    return clamp((t / max(dur, 0.01) - start) / max(length, 0.01))


def draw_cawan(d, x, y, s, t, dur, p):
    """Cawan petri 3D: koloni bakteri, jamur yang tumbuh, dan cincin bening (halo)."""
    lw = max(int(7 * s), 3)
    rx, ry = 160 * s, 62 * s
    cy = y - 34 * s
    d.ellipse([x - rx - 6 * s, cy - ry + 22 * s, x + rx + 6 * s, cy + ry + 26 * s], fill=(150, 185, 205), outline=INK, width=lw)
    d.ellipse([x - rx, cy - ry, x + rx, cy + ry], fill=(238, 214, 150), outline=INK, width=lw)
    grow = p.get("jamur", 0)
    if p.get("anim") == "tumbuh": grow = ease(phase(t, dur, p.get("mulai", 0.05), 0.6))
    halo = p.get("halo", 0)
    if p.get("halo_mulai") is not None: halo = ease(phase(t, dur, p["halo_mulai"], 0.45))
    mx, my = x + 50 * s, cy - 8 * s
    hr = 0.62 * halo
    if halo > 0:
        d.ellipse([mx - hr * rx, my - hr * ry, mx + hr * rx, my + hr * ry], fill=(250, 238, 200),
                  outline=(120, 210, 230), width=max(int(5 * s), 2))
    rnd = random.Random(11)
    for i in range(80):
        a, rr = rnd.random() * 6.283, math.sqrt(rnd.random()) * 0.86
        bx, by = x + math.cos(a) * rr * rx, cy + math.sin(a) * rr * ry
        if math.hypot((bx - mx) / rx, (by - my) / ry) < hr + 0.05: continue
        sz = (5 + rnd.random() * 5) * s
        wob = 1 + 0.08 * math.sin(t * 6 + i)
        d.ellipse([bx - sz * wob, by - sz * 0.7, bx + sz * wob, by + sz * 0.7], fill=(252, 244, 205), outline=(185, 150, 80))
    if grow > 0:
        gr = grow * 46 * s
        for k in range(9):
            a = k * 0.7
            ox, oy = math.cos(a) * gr * 0.55, math.sin(a) * gr * 0.3
            d.ellipse([mx + ox - gr * 0.6, my + oy - gr * 0.38, mx + ox + gr * 0.6, my + oy + gr * 0.38], fill=(78, 156, 92))
        d.ellipse([mx - gr * 0.55, my - gr * 0.35, mx + gr * 0.55, my + gr * 0.35], fill=(120, 196, 110), outline=(40, 100, 60), width=max(int(3 * s), 1))
        for k in range(14):
            a = k * 0.45 + t
            d.ellipse([mx + math.cos(a) * gr * 0.8 - 3 * s, my + math.sin(a) * gr * 0.45 - 3 * s,
                       mx + math.cos(a) * gr * 0.8 + 3 * s, my + math.sin(a) * gr * 0.45 + 3 * s], fill=(200, 240, 160))
    d.arc([x - rx * 0.86, cy - ry * 0.8, x + rx * 0.86, cy + ry * 0.8], 200, 290, fill=(255, 255, 255), width=max(int(6 * s), 2))
    if halo > 0.6:
        for i in range(3):
            a = t * 2 + i * 2.1
            sparkle(d, mx + math.cos(a) * hr * rx * 1.1, my + math.sin(a) * hr * ry * 1.6 - 20 * s, 14 * s, (255, 255, 255))


def draw_prop(d, p, x, y, t, st):
    k, s = p.get("jenis", "peti"), p.get("skala", 1.0)
    dur = st.get("durasi", 3)
    a = p.get("anim", "")
    if a == "goyang": x += math.sin(t * 6) * 10 * s
    if a == "melayang": y -= 30 * s + math.sin(t * 3) * 20 * s
    if a == "jatuh": y -= (1 - ease(clamp((t - p.get("mulai", 0.3)) / 0.6))) * 900
    if a == "muncul": s *= back(clamp((t - (p["mulai_rel"] * dur if "mulai_rel" in p else p.get("mulai", 0.2))) / 0.45))
    if a == "geser": x += (1 - ease(phase(t, dur, p.get("mulai", 0), 0.5))) * p.get("dari_x", -0.4) * W
    if s <= 0.01: return
    o = dict(outline=INK, width=max(int(8 * s), 3))
    col = rgb(p["warna"]) if p.get("warna") else None
    if k not in ("teks",) and not p.get("tanpa_bayangan"):
        d.ellipse([x - 110 * s, y - 14 * s, x + 50 * s, y + 14 * s], fill=SHADOW + (100,))
    if k == "guci":
        d.ellipse([x - 110 * s, y - 260 * s, x + 110 * s, y], fill=col or (205, 140, 70), **o)
        d.rectangle([x - 55 * s, y - 300 * s, x + 55 * s, y - 240 * s], fill=col or (205, 140, 70), **o)
    elif k == "peti":
        d.rectangle([x - 120 * s, y - 150 * s, x + 120 * s, y], fill=col or (170, 100, 60), **o)
        d.rectangle([x - 120 * s, y - 190 * s, x + 120 * s, y - 150 * s], fill=mix(col or (170, 100, 60), (255, 220, 160), .3), **o)
    elif k == "papan":
        d.line([(x, y), (x, y - 260 * s)], fill=INK, width=int(16 * s))
        d.rounded_rectangle([x - 190 * s, y - 380 * s, x + 190 * s, y - 230 * s], 18, fill=col or (245, 225, 180), **o)
        d.text((x, y - 305 * s), p.get("teks", ""), font=font(50 * s), anchor="mm", fill=INK)
    elif k == "meja":
        d.rectangle([x - 230 * s, y - 175 * s, x + 230 * s, y - 140 * s], fill=col or (150, 95, 65), **o)
        d.polygon([(x - 230 * s, y - 175 * s), (x - 200 * s, y - 205 * s), (x + 260 * s, y - 205 * s), (x + 230 * s, y - 175 * s)],
                  fill=mix(col or (150, 95, 65), (255, 220, 170), 0.3), **o)
        for lx in (-200, 186):
            d.rectangle([x + lx * s, y - 140 * s, x + (lx + 16) * s, y], fill=INK)
    elif k == "pohon":
        d.rectangle([x - 22 * s, y - 220 * s, x + 22 * s, y], fill=(120, 75, 60), **o)
        d.ellipse([x - 150 * s, y - 470 * s, x + 150 * s, y - 180 * s], fill=col or (70, 135, 125), **o)
    elif k == "koin":
        for i in range(int(p.get("jumlah", 5))):
            d.ellipse([x - 60 * s, y - 30 * s - i * 26 * s, x + 60 * s, y - i * 26 * s], fill=col or (255, 205, 60), **o)
    elif k == "cawan":
        draw_cawan(d, x, y, s, t, dur, p)
    elif k == "tumpukan":  # tumpukan cawan kotor
        for i in range(int(p.get("jumlah", 4))):
            yy = y - i * 30 * s
            d.ellipse([x - 90 * s + (i % 2) * 14 * s, yy - 40 * s, x + 90 * s + (i % 2) * 14 * s, yy], fill=(222, 236, 240), **o)
            d.ellipse([x - 50 * s, yy - 30 * s, x - 20 * s, yy - 14 * s], fill=(236, 214, 150))
    elif k == "koper":
        d.rounded_rectangle([x - 110 * s, y - 170 * s, x + 110 * s, y], int(18 * s), fill=col or (150, 90, 55), **o)
        d.line([(x - 110 * s, y - 95 * s), (x + 110 * s, y - 95 * s)], fill=(100, 55, 38), width=int(10 * s))
        d.arc([x - 40 * s, y - 215 * s, x + 40 * s, y - 150 * s], 180, 360, fill=INK, width=int(12 * s))
    elif k == "kalender":
        dari, ke = p.get("dari", 1), p.get("ke", 14)
        nval = int(round(dari + (ke - dari) * ease(phase(t, dur, p.get("mulai", 0.05), 0.75))))
        top = y - 330 * s
        d.rounded_rectangle([x - 130 * s, top, x + 130 * s, top + 280 * s], int(18 * s), fill=(255, 252, 240), **o)
        d.rectangle([x - 130 * s, top, x + 130 * s, top + 70 * s], fill=(214, 72, 72), **o)
        d.text((x, top + 36 * s), p.get("label", "HARI KE"), font=font(40 * s), anchor="mm", fill=(255, 255, 255))
        d.text((x, top + 178 * s), str(nval), font=font(120 * s), anchor="mm", fill=INK)
        for k in range(4):  # cincin spiral kalender
            d.ellipse([x - 90 * s + k * 60 * s - 9 * s, top - 14 * s, x - 90 * s + k * 60 * s + 9 * s, top + 14 * s], fill=(200, 200, 210), outline=INK, width=3)
    elif k == "jam":
        top = y - 300 * s
        cx, cy = x, top + 110 * s
        d.ellipse([cx - 110 * s, cy - 110 * s, cx + 110 * s, cy + 110 * s], fill=(255, 250, 235), **o)
        for i in range(12):
            a = i * math.pi / 6
            d.line([(cx + math.cos(a) * 85 * s, cy + math.sin(a) * 85 * s), (cx + math.cos(a) * 98 * s, cy + math.sin(a) * 98 * s)], fill=INK, width=int(6 * s))
        sp = p.get("cepat", 8)
        for L, wdt, ang in ((55, 12, t * sp / 12), (85, 7, t * sp)):
            d.line([(cx, cy), (cx + math.sin(ang) * L * s, cy - math.cos(ang) * L * s)], fill=INK, width=int(wdt * s))
    elif k == "botol":
        flask(d, x, y, 1.6 * s, col or (110, 190, 170))
        for i in range(3):
            by = y - 40 * s - ((t * 90 + i * 40) % 140) * s
            d.ellipse([x - 8 * s + i * 10 * s, by - 8 * s, x + 8 * s + i * 10 * s, by + 8 * s], outline=(255, 255, 255), width=3)
    elif k == "mikroskop":
        d.rounded_rectangle([x - 90 * s, y - 30 * s, x + 90 * s, y], int(10 * s), fill=(60, 64, 80), **o)
        d.line([(x + 40 * s, y - 30 * s), (x + 40 * s, y - 200 * s)], fill=INK, width=int(26 * s))
        d.rectangle([x - 60 * s, y - 100 * s, x + 40 * s, y - 85 * s], fill=(90, 96, 115), **o)
        d.polygon([(x - 30 * s, y - 120 * s), (x + 5 * s, y - 120 * s), (x - 25 * s, y - 280 * s), (x - 60 * s, y - 270 * s)], fill=(200, 205, 220), **o)
    elif k == "pil":
        ang = math.sin(t * 3) * 0.3 if a else 0.3
        ca, sa = math.cos(ang), math.sin(ang)
        L, R = 90 * s, 42 * s
        cx, cy = x, y - 160 * s
        for sd, c in ((-1, col or (220, 70, 70)), (1, (250, 250, 250))):
            pts = []
            for i in range(19):
                th = -math.pi / 2 + i * math.pi / 18
                px_, py_ = sd * (L / 2 + R * math.cos(th)), R * math.sin(th)
                pts.append((px_, py_))
            pts += [(0, R), (0, -R)]
            pts = [(cx + px_ * ca - py_ * sa, cy + px_ * sa + py_ * ca) for px_, py_ in pts]
            d.polygon(pts, fill=c, outline=INK, width=max(int(7 * s), 3))
    elif k == "suntikan":
        cx, cy = x, y - 180 * s
        d.rounded_rectangle([cx - 140 * s, cy - 32 * s, cx + 80 * s, cy + 32 * s], int(10 * s), fill=(225, 240, 250), **o)
        d.rectangle([cx - 130 * s, cy - 22 * s, cx - 10 * s, cy + 22 * s], fill=(250, 220, 90))
        d.rectangle([cx + 80 * s, cy - 10 * s, cx + 130 * s, cy + 10 * s], fill=(200, 205, 220), **o)
        d.line([(cx + 130 * s, cy), (cx + 220 * s, cy)], fill=INK, width=int(6 * s))
        d.rectangle([cx - 200 * s, cy - 8 * s, cx - 140 * s, cy + 8 * s], fill=(200, 205, 220), **o)
        d.rectangle([cx - 215 * s, cy - 40 * s, cx - 200 * s, cy + 40 * s], fill=(200, 205, 220), **o)
    elif k == "cokelat":
        melt = p.get("leleh", 0)
        if a == "leleh": melt = ease(phase(t, dur, p.get("mulai_leleh", 0.3), 0.5))
        cx, cy, w, h = x, y - 60 * s, 170 * s, 64 * s
        sag = melt * 18 * s
        d.polygon([(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx, cy + h / 2 + sag),
                   (cx - w / 2, cy + h / 2)], fill=(122, 70, 40), **o)
        for k2 in (1, 2):
            gx = cx + w / 2 - k2 * 42 * s
            d.line([(gx, cy - h / 2 + 8 * s), (gx, cy + h / 2 - 4 * s)], fill=(90, 50, 28), width=max(int(5 * s), 2))
        d.rectangle([cx - w / 2, cy - h / 2, cx - w * 0.05, cy + h / 2], fill=(206, 52, 66), **o)
        d.text((cx - w * 0.27, cy), "COKLAT", font=font(22 * s), anchor="mm", fill=(255, 235, 200))
        if melt > 0:
            for i, dx in enumerate((-10, 25, 60)):
                L = (40 + 30 * (i % 2)) * melt * s
                xx = cx + dx * s
                d.rounded_rectangle([xx - 9 * s, cy + h / 2 - 6 * s, xx + 9 * s, cy + h / 2 + L], int(9 * s), fill=(110, 62, 35))
                d.ellipse([xx - 13 * s, cy + h / 2 + L - 10 * s, xx + 13 * s, cy + h / 2 + L + 14 * s], fill=(110, 62, 35))
    elif k in ("radar", "gelombang"):
        f2 = p.get("arah", 1)
        if k == "radar":
            d.rectangle([x - 150 * s, y - 430 * s, x + 150 * s, y], fill=col or (92, 104, 128), **o)
            d.rectangle([x - 120 * s, y - 330 * s, x + 120 * s, y - 180 * s], fill=(40, 40, 56), **o)
            pulse = 0.5 + 0.5 * math.sin(t * 8)
            d.ellipse([x - 60 * s, y - 300 * s, x + 60 * s, y - 210 * s], fill=mix((255, 120, 40), (255, 220, 120), pulse), outline=INK, width=max(int(5 * s), 2))
            for i in range(3):
                dx = x - 90 * s + i * 90 * s
                d.ellipse([dx - 30 * s, y - 140 * s, dx + 30 * s, y - 80 * s], fill=(240, 236, 220), outline=INK, width=max(int(5 * s), 2))
                ang = math.sin(t * (2 + i)) * 1.2
                d.line([(dx, y - 110 * s), (dx + math.sin(ang) * 24 * s, y - 110 * s - math.cos(ang) * 24 * s)], fill=(200, 40, 40), width=max(int(4 * s), 2))
            for i in range(4):
                on = int(t * 4 + i) % 2 == 0
                d.rectangle([x - 110 * s + i * 60 * s, y - 400 * s, x - 80 * s + i * 60 * s, y - 375 * s], fill=(120, 230, 120) if on else (60, 80, 60), outline=INK, width=3)
            hx, hy = x + f2 * 150 * s, y - 255 * s
            d.polygon([(hx, hy - 30 * s), (hx + f2 * 90 * s, hy - 70 * s), (hx + f2 * 90 * s, hy + 70 * s), (hx, hy + 30 * s)], fill=(170, 176, 190), **o)
            ox, oy = hx + f2 * 90 * s, hy
        else:
            ox, oy = x, y - p.get("tinggi", 250) * s
        if p.get("nyala", True):
            base = 0 if f2 > 0 else 180
            for i in range(5):
                ph = (t * 1.3 + i / 5) % 1
                rr = (30 + ph * 380) * s
                al = int(230 * (1 - ph))
                d.arc([ox - rr, oy - rr, ox + rr, oy + rr], base - 35, base + 35, fill=(255, 205, 90, al), width=max(int(12 * s), 3))
    elif k == "jagung":
        d.chord([x - 120 * s, y - 150 * s, x + 120 * s, y + 40 * s], 0, 180, fill=col or (70, 120, 200), **o)
        pop = ease(phase(t, dur, p.get("mulai_pop", 0.3), 0.55)) if a == "pop" else p.get("pop", 0)
        rnd = random.Random(4)
        for i in range(20):
            bx, by0 = x + rnd.uniform(-85, 85) * s, y - 55 * s - rnd.uniform(0, 25) * s
            hh, drift = rnd.uniform(160, 360) * s, rnd.uniform(-60, 60) * s
            local = clamp(pop * 1.7 - i / 20 * 0.7)
            if local <= 0:
                d.ellipse([bx - 8 * s, by0 - 6 * s, bx + 8 * s, by0 + 6 * s], fill=(250, 200, 60), outline=INK, width=2)
                continue
            yy = by0 - math.sin(local * math.pi) * hh - (1 - (1 - local) ** 2) * 30 * s
            xx = bx + drift * local
            for ox2, oy2 in ((-11, 0), (11, 0), (0, -11), (0, 6)):
                d.ellipse([xx + ox2 * s - 13 * s, yy + oy2 * s - 13 * s, xx + ox2 * s + 13 * s, yy + oy2 * s + 13 * s], fill=(255, 250, 230), outline=INK, width=2)
            d.ellipse([xx - 5 * s, yy - 3 * s, xx + 5 * s, yy + 5 * s], fill=(250, 200, 60))
        if 0 < pop < 1:
            d.text((x + 150 * s, y - 330 * s), "POP!", font=font(80 * s), anchor="mm", fill=(255, 255, 255), stroke_width=7, stroke_fill=INK)
    elif k == "telur":
        m = p.get("mulai_ledak", 0.5)
        tf = t / max(dur, 0.01)
        if a == "ledak" and tf >= m:
            b = ease(clamp((tf - m) / 0.08))
            d.polygon([(x - 50 * s, y), (x - 50 * s, y - 50 * s), (x - 30 * s, y - 35 * s), (x - 15 * s, y - 60 * s), (x, y - 40 * s), (x, y)], fill=(255, 248, 235), **o)
            d.polygon([(x + 10 * s, y), (x + 10 * s, y - 45 * s), (x + 28 * s, y - 60 * s), (x + 40 * s, y - 38 * s), (x + 55 * s, y - 52 * s), (x + 55 * s, y)], fill=(255, 248, 235), **o)
            rnd = random.Random(9)
            for i in range(12):
                ang = -math.pi / 2 + rnd.uniform(-1.3, 1.3)
                dist = b * rnd.uniform(120, 300) * s
                bx, by = x + math.cos(ang) * dist, y - 70 * s + math.sin(ang) * dist + (tf - m) * 200 * s
                r2 = rnd.uniform(14, 30) * s
                d.ellipse([bx - r2, by - r2, bx + r2, by + r2], fill=(255, 200, 40) if i % 3 else (255, 252, 240), outline=INK, width=3)
            if tf - m < 0.5:
                d.text((x, y - 360 * s), "DUAR!", font=font(110 * s), anchor="mm", fill=(255, 120, 60), stroke_width=9, stroke_fill=INK)
        else:
            if a == "ledak" and tf > m - 0.3: x += math.sin(t * 60) * 7 * s * (tf - m + 0.3) / 0.3
            d.ellipse([x - 48 * s, y - 135 * s, x + 48 * s, y], fill=(255, 248, 235), **o)
            d.ellipse([x - 26 * s, y - 112 * s, x - 10 * s, y - 80 * s], fill=(255, 255, 255))
    elif k == "cipratan":
        rnd = random.Random(12)
        d.ellipse([x - 70 * s, y - 60 * s, x + 70 * s, y + 50 * s], fill=(255, 252, 240), outline=INK, width=4)
        for i in range(8):
            ang = i * 0.785 + rnd.uniform(-0.2, 0.2)
            dist = rnd.uniform(60, 95) * s
            r2 = rnd.uniform(14, 24) * s
            bx, by = x + math.cos(ang) * dist, y + math.sin(ang) * dist * 0.8
            d.ellipse([bx - r2, by - r2, bx + r2, by + r2], fill=(255, 252, 240), outline=INK, width=4)
        d.ellipse([x - 34 * s, y - 28 * s, x + 34 * s, y + 30 * s], fill=(255, 196, 40), outline=INK, width=4)
        drip = (t * 60) % 80
        d.ellipse([x + 20 * s, y + 40 * s + drip * s, x + 34 * s, y + 60 * s + drip * s], fill=(255, 196, 40))
    elif k == "microwave":
        if p.get("model", "modern") == "kuno":
            d.rounded_rectangle([x - 160 * s, y - 640 * s, x + 160 * s, y], int(16 * s), fill=col or (214, 204, 182), **o)
            d.rounded_rectangle([x - 120 * s, y - 590 * s, x + 120 * s, y - 380 * s], int(10 * s), fill=(50, 46, 60), **o)
            glow = 0.5 + 0.5 * math.sin(t * 5)
            d.rectangle([x - 95 * s, y - 560 * s, x + 95 * s, y - 410 * s], fill=mix((90, 70, 50), (255, 170, 80), glow * 0.6))
            for i in range(3):
                dx = x - 80 * s + i * 80 * s
                d.ellipse([dx - 26 * s, y - 330 * s, dx + 26 * s, y - 278 * s], fill=(70, 70, 82), outline=INK, width=4)
            for i in range(5):
                d.line([(x - 120 * s, y - 220 * s + i * 30 * s), (x + 120 * s, y - 220 * s + i * 30 * s)], fill=INK, width=max(int(5 * s), 2))
            if p.get("teks"):
                d.rounded_rectangle([x - 90 * s, y - 680 * s, x + 90 * s, y - 625 * s], 10, fill=(255, 220, 60), **o)
                d.text((x, y - 652 * s), p["teks"], font=font(40 * s), anchor="mm", fill=INK)
        else:
            d.rounded_rectangle([x - 170 * s, y - 200 * s, x + 170 * s, y], int(18 * s), fill=col or (236, 236, 242), **o)
            d.rounded_rectangle([x - 145 * s, y - 175 * s, x + 60 * s, y - 25 * s], int(12 * s), fill=(40, 40, 52), **o)
            glow = 0.5 + 0.5 * math.sin(t * 4)
            d.rounded_rectangle([x - 132 * s, y - 162 * s, x + 47 * s, y - 38 * s], int(10 * s), fill=mix((255, 190, 90), (255, 230, 150), glow))
            ang = t * 2
            d.ellipse([x - 70 * s + math.cos(ang) * 14 * s, y - 95 * s, x - 10 * s + math.cos(ang) * 14 * s, y - 60 * s], fill=(214, 90, 80), outline=INK, width=3)
            d.rounded_rectangle([x + 78 * s, y - 175 * s, x + 150 * s, y - 135 * s], 6, fill=(30, 40, 30), outline=INK, width=3)
            d.text((x + 114 * s, y - 155 * s), "0:30", font=font(26 * s), anchor="mm", fill=(120, 255, 140))
            for r_ in range(3):
                for c_ in range(2):
                    d.ellipse([x + 85 * s + c_ * 34 * s, y - 115 * s + r_ * 30 * s, x + 107 * s + c_ * 34 * s, y - 93 * s + r_ * 30 * s], fill=(200, 200, 210), outline=INK, width=2)
    elif k == "gelas":  # gelas berisi kaldu kuman keruh
        isi = p.get("isi", 1.0)
        if a == "habis": isi = 1 - ease(phase(t, dur, p.get("mulai_minum", 0.3), 0.5))
        top, bot = y - 230 * s, y
        d.polygon([(x - 70 * s, top), (x + 70 * s, top), (x + 55 * s, bot), (x - 55 * s, bot)], fill=(230, 245, 250, 200))
        if isi > 0.02:
            ly = bot - (bot - top - 20 * s) * isi
            wl = 55 * s + 15 * s * (bot - ly) / (bot - top)
            d.polygon([(x - wl, ly), (x + wl, ly), (x + 55 * s, bot - 4 * s), (x - 55 * s, bot - 4 * s)], fill=col or (196, 206, 150))
            rnd = random.Random(3)
            for i in range(8):
                bx = x + rnd.uniform(-40, 40) * s
                by = ly + rnd.uniform(0.15, 0.9) * (bot - ly) + math.sin(t * 3 + i) * 5 * s
                d.ellipse([bx - 9 * s, by - 5 * s, bx + 9 * s, by + 5 * s], fill=(120, 150, 80), outline=INK, width=2)
        d.polygon([(x - 70 * s, top), (x + 70 * s, top), (x + 55 * s, bot), (x - 55 * s, bot)], outline=INK, width=max(int(7 * s), 3))
        d.line([(x - 48 * s, top + 30 * s), (x - 40 * s, bot - 40 * s)], fill=(255, 255, 255), width=max(int(6 * s), 2))
    elif k == "kertas":  # makalah, opsional cap "DITOLAK"
        top = y - 380 * s
        ang = math.sin(t * 2) * 2
        d.polygon([(x - 130 * s, top), (x + 100 * s, top), (x + 130 * s, top + 30 * s), (x + 130 * s, top + 340 * s), (x - 130 * s, top + 340 * s)],
                  fill=(252, 250, 242), **o)
        d.text((x, top + 45 * s), p.get("teks", "MAKALAH"), font=font(34 * s), anchor="mm", fill=INK)
        for i in range(7):
            d.line([(x - 100 * s, top + 90 * s + i * 32 * s), (x + (100 - 40 * (i % 3)) * s, top + 90 * s + i * 32 * s)], fill=(170, 170, 185), width=max(int(6 * s), 2))
        if p.get("cap"):
            k2 = back(phase(t, dur, p.get("mulai_cap", 0.4), 0.15))
            if k2 > 0:
                sz = (1.8 - 0.8 * k2)
                d.rounded_rectangle([x - 120 * s * sz, top + 140 * s - 45 * s * sz, x + 120 * s * sz, top + 140 * s + 45 * s * sz], 12,
                                    outline=(214, 50, 50), width=max(int(9 * s), 3))
                d.text((x, top + 140 * s), p["cap"], font=font(int(56 * s * sz)), anchor="mm", fill=(214, 50, 50))
    elif k == "lambung":  # organ lambung kartun, bisa meradang
        cx, cy = x, y - 260 * s
        rad = p.get("radang", 0)
        if a == "radang": rad = ease(phase(t, dur, p.get("mulai", 0.2), 0.6))
        c = mix((250, 160, 170), (225, 70, 70), rad)
        d.line([(cx - 60 * s, cy - 200 * s), (cx - 40 * s, cy - 110 * s)], fill=mix(c, INK, 0.2), width=int(40 * s))
        d.ellipse([cx - 150 * s, cy - 130 * s, cx + 110 * s, cy + 140 * s], fill=c, **o)
        d.ellipse([cx - 40 * s, cy - 40 * s, cx + 190 * s, cy + 160 * s], fill=c, **o)
        d.ellipse([cx - 130 * s, cy - 110 * s, cx + 90 * s, cy + 120 * s], fill=c)
        d.line([(cx + 170 * s, cy + 120 * s), (cx + 230 * s, cy + 190 * s)], fill=mix(c, INK, 0.2), width=int(36 * s))
        n_b = int(p.get("bakteri", 0) * 14)
        rnd = random.Random(6)
        for i in range(n_b):
            bx, by = cx + rnd.uniform(-100, 140) * s, cy + rnd.uniform(-60, 120) * s
            wig = math.sin(t * 8 + i) * 6 * s
            d.line([(bx - 18 * s, by + wig), (bx + 18 * s, by - wig)], fill=(90, 160, 80), width=int(14 * s))
            d.line([(bx + 18 * s, by - wig), (bx + 32 * s, by - wig + math.sin(t * 12 + i) * 8 * s)], fill=INK, width=3)
        if rad > 0.5:
            for i in range(3):
                ph = (t * 2 + i / 3) % 1
                d.text((cx + (i - 1) * 90 * s, cy - 150 * s - ph * 60 * s), "!", font=font(60 * s), anchor="mm",
                       fill=(255, 90, 60, int(255 * (1 - ph))), stroke_width=4, stroke_fill=INK)
    elif k == "bakteri":  # bakteri kartun spiral + payung tameng asam
        cx, cy = x, y - 200 * s
        wig = math.sin(t * 6)
        pts = [(cx - 110 * s + i * 22 * s, cy + math.sin(i * 0.9 + t * 6) * 18 * s) for i in range(11)]
        d.line(pts, fill=INK, width=int(52 * s), joint="curve")
        d.line(pts, fill=col or (110, 190, 110), width=int(38 * s), joint="curve")
        for side in (-1, 1):
            d.ellipse([cx + 90 * s + side * 12 * s - 9 * s, cy - 18 * s - 9 * s, cx + 90 * s + side * 12 * s + 9 * s, cy - 18 * s + 9 * s], fill=INK)
        for i in range(3):
            d.line([(cx - 110 * s, cy), (cx - 170 * s, cy + (i - 1) * 30 * s + wig * 15 * s)], fill=INK, width=max(int(5 * s), 2))
        if p.get("payung"):
            k2 = back(phase(t, dur, p.get("mulai_payung", 0.2), 0.3))
            if k2 > 0:
                uy = cy - 150 * s
                d.chord([cx - 170 * s * k2, uy - 90 * s * k2, cx + 170 * s * k2, uy + 90 * s * k2], 180, 360, fill=(80, 140, 230), outline=INK, width=max(int(7 * s), 3))
                d.line([(cx, uy), (cx, cy - 30 * s)], fill=INK, width=max(int(7 * s), 3))
        if p.get("hujan_asam"):
            rnd = random.Random(2)
            for i in range(26):
                bx = cx + rnd.uniform(-300, 300) * s
                by = cy - 520 * s + ((t * 500 + rnd.uniform(0, 600)) % 600) * s
                if p.get("payung") and abs(bx - cx) < 165 * s and by > cy - 240 * s: continue
                d.ellipse([bx - 9 * s, by - 14 * s, bx + 9 * s, by + 14 * s], fill=(190, 240, 90), outline=INK, width=2)
    elif k == "medali":
        cx, cy = x, y - 300 * s
        d.polygon([(cx - 70 * s, cy - 260 * s), (cx - 20 * s, cy - 260 * s), (cx + 20 * s, cy - 90 * s), (cx - 30 * s, cy - 90 * s)], fill=(60, 90, 180), **o)
        d.polygon([(cx + 70 * s, cy - 260 * s), (cx + 20 * s, cy - 260 * s), (cx - 20 * s, cy - 90 * s), (cx + 30 * s, cy - 90 * s)], fill=(200, 60, 60), **o)
        sh = 0.5 + 0.5 * math.sin(t * 4)
        d.ellipse([cx - 110 * s, cy - 110 * s, cx + 110 * s, cy + 110 * s], fill=mix((230, 170, 40), (255, 220, 90), sh), **o)
        d.ellipse([cx - 80 * s, cy - 80 * s, cx + 80 * s, cy + 80 * s], outline=(180, 120, 20), width=max(int(6 * s), 2))
        d.text((cx, cy), p.get("teks", "NOBEL"), font=font(42 * s), anchor="mm", fill=(130, 80, 10))
        sparkle(d, cx + 90 * s, cy - 90 * s, 22 * s * (0.6 + 0.4 * sh), (255, 255, 255))
    elif k == "molekul":  # molekul air bergetar di dalam makanan
        cx, cy, R = x, y - 200 * s, 230 * s
        d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=col or (250, 214, 130), **o)
        amp = p.get("getar", 0.2)
        if a == "getar": amp = 0.15 + 0.85 * ease(phase(t, dur, p.get("mulai", 0.1), 0.6))
        hot = mix((255, 255, 255), (255, 120, 80), amp)
        rnd = random.Random(21)
        for i in range(7):
            ang, rr = rnd.random() * 6.283, rnd.uniform(0.1, 0.62) * R
            mx, my = cx + math.cos(ang) * rr, cy + math.sin(ang) * rr
            jx = math.sin(t * (30 + i * 3) + i) * 22 * amp * s
            jy = math.cos(t * (27 + i * 4) + i) * 22 * amp * s
            rot = t * 6 * amp + i
            mx, my = mx + jx, my + jy
            for side in (-1, 1):
                hx2, hy2 = mx + math.cos(rot + side * 0.9) * 44 * s, my + math.sin(rot + side * 0.9) * 44 * s
                d.line([(mx, my), (hx2, hy2)], fill=INK, width=max(int(5 * s), 2))
                d.ellipse([hx2 - 14 * s, hy2 - 14 * s, hx2 + 14 * s, hy2 + 14 * s], fill=hot, outline=INK, width=3)
            d.ellipse([mx - 26 * s, my - 26 * s, mx + 26 * s, my + 26 * s], fill=(80, 150, 230), outline=INK, width=4)
        if amp > 0.6:
            for i in range(3):
                bx = cx - 80 * s + i * 80 * s
                ph = (t * 1.5 + i * 0.3) % 1
                pts = [(bx + math.sin(ph * 6 + k3 * 0.8) * 14 * s, cy - R - 20 * s - k3 * 22 * s - ph * 60 * s) for k3 in range(6)]
                d.line(pts, fill=(255, 140, 90, int(255 * (1 - ph))), width=max(int(9 * s), 3))
    elif k == "teks":
        sz = p.get("ukuran", 140)
        d.text((x, y - 120 * s), p.get("teks", "").replace("→", "»"), font=font(sz * s), anchor="mm",
               fill=col or (255, 220, 60), stroke_width=max(int(10 * s), 4), stroke_fill=INK)


def draw_bubble(d, text, hx, hy, k):
    if k <= 0: return
    f = font(int(54 * clamp(back(k), 0.01, 1.2)))
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if d.textlength(test, font=f) > 640 and cur: lines.append(cur); cur = w
        else: cur = test
    lines.append(cur)
    lh = f.size * 1.25
    bw = max(d.textlength(l, font=f) for l in lines) + 70
    bh = lh * len(lines) + 50
    cx = clamp(hx, bw / 2 + 40, W - bw / 2 - 120)
    by = max(hy - 70 - bh, 230)
    d.polygon([(hx - 25, by + bh - 5), (hx + 25, by + bh - 5), (hx + 5 * (1 if hx < cx else -1), by + bh + 55)], fill=(255, 255, 255), outline=INK, width=8)
    d.rounded_rectangle([cx - bw / 2, by, cx + bw / 2, by + bh], 36, fill=(255, 255, 255), outline=INK, width=8)
    d.rectangle([hx - 18, by + bh - 12, hx + 18, by + bh - 4], fill=(255, 255, 255))
    for i, l in enumerate(lines):
        d.text((cx, by + 25 + lh * i + lh / 2), l, font=f, anchor="mm", fill=INK)


def caption_chunks(text):
    words, out, i = text.split(), [], 0
    while i < len(words):
        w = words[i]
        if len(w) <= 8 and i + 1 < len(words) and len(words[i + 1]) <= 8 and not w.endswith((".", ",", "!", "?", ":")):
            out.append(w + " " + words[i + 1]); i += 2
        else:
            out.append(w); i += 1
    return out


def draw_caption(d, chunks, t, dur):
    if not chunks: return
    weights = [len(c) + 3 for c in chunks]
    tot, acc = sum(weights), 0
    span = max(dur - 0.3, 0.3)
    for c, wgt in zip(chunks, weights):
        start, end = acc / tot * span, (acc + wgt) / tot * span
        acc += wgt
        if start <= t < end or (c is chunks[-1] and t >= start):
            k = back((t - start) / 0.12)
            bare = c.strip(".,!?\"'…:")
            hot = any(ch.isdigit() for ch in c) or (bare.isupper() and len(bare) > 1)
            f = font(int(112 * clamp(k, 0.3, 1.2)))
            while d.textlength(c, font=f) > W - 180 and f.size > 50: f = font(f.size - 6)
            d.text((W / 2 - 30, 1500), c, font=f, anchor="mm", fill=(255, 222, 60) if hot else (255, 255, 255),
                   stroke_width=14, stroke_fill=INK)
            return


# ---------------------------------------------------------------- audio
def tts(text, out_base, voice, lang, rate, pitch):
    if shutil.which("edge-tts"):
        p = out_base + ".mp3"
        for _ in range(3):
            r = subprocess.run(["edge-tts", "--voice", voice, f"--rate={rate}", f"--pitch={pitch}",
                                "--text", text, "--write-media", p], capture_output=True)
            if r.returncode == 0 and os.path.exists(p) and os.path.getsize(p) > 1000: return p
    for eng in ("espeak-ng", "espeak"):
        if shutil.which(eng):
            p = out_base + ".wav"
            subprocess.run([eng, "-v", lang, "-s", "165", "-p", "45", "-w", p, text], capture_output=True)
            if os.path.exists(p) and os.path.getsize(p) > 1000: return p
    return None


def load_audio(path):
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768


def tone(freq, dur, vol=0.3, decay=6.0):
    tt = np.arange(int(dur * SR)) / SR
    return (np.sin(2 * np.pi * freq * tt) * np.exp(-decay * tt) * vol).astype(np.float32)


def noise(n, seed, smooth=1):
    x = np.random.default_rng(seed).standard_normal(n).astype(np.float32)
    return np.convolve(x, np.ones(smooth) / smooth, "same").astype(np.float32) if smooth > 1 else x


def sfx(kind):
    if kind == "pop":
        tt = np.arange(SR // 8) / SR
        return (np.sin(2 * np.pi * (300 + 900 * tt) * tt) * np.exp(-30 * tt) * 0.35).astype(np.float32)
    if kind == "whoosh":
        tt = np.arange(int(0.5 * SR)) / SR
        env = np.sin(np.pi * tt / tt[-1]) ** 2
        return (noise(len(tt), 1, 40) * env * 0.5).astype(np.float32)
    if kind == "boom":
        tt = np.arange(int(1.2 * SR)) / SR
        return ((noise(len(tt), 2, 200) * 3 + np.sin(2 * np.pi * 45 * tt)) * np.exp(-3 * tt) * 0.6).astype(np.float32)
    if kind == "ding":
        return tone(1320, 1.0, 0.25, 4) + tone(1980, 1.0, 0.1, 5)
    if kind == "tik":  # jam berdetak cepat (waktu berlalu)
        out = np.zeros(int(1.8 * SR), np.float32)
        for i in range(9):
            c = tone(2400 if i % 2 else 1800, 0.05, 0.22, 90)
            st = int(i * 0.2 * SR); out[st:st + len(c)] += c
        return out
    if kind == "langkah":
        tt = np.arange(int(0.12 * SR)) / SR
        return ((noise(len(tt), 4, 30) * 2 + np.sin(2 * np.pi * 90 * tt)) * np.exp(-35 * tt) * 0.35).astype(np.float32)
    if kind == "pintu":  # derit + tutup pintu
        tt = np.arange(int(0.9 * SR)) / SR
        creak = np.sin(2 * np.pi * (300 + 120 * np.sin(tt * 9)) * tt) * (np.sin(tt * 160) > 0) * 0.06 * np.exp(-2 * tt)
        thud = np.zeros_like(tt); k = int(0.6 * SR)
        thud[k:] = (np.sin(2 * np.pi * 70 * tt[:len(tt) - k]) + noise(len(tt) - k, 9, 60)) * np.exp(-18 * tt[:len(tt) - k]) * 0.5
        return (creak + thud).astype(np.float32)
    if kind == "kilau":  # arpeggio berkilau (penemuan)
        out = np.zeros(int(1.4 * SR), np.float32)
        for i, f in enumerate((1047, 1319, 1568, 2093, 2637)):
            c = tone(f, 0.8, 0.12, 6); st = int(i * 0.07 * SR); out[st:st + len(c)] += c[:len(out) - st]
        return out
    if kind == "tegang":  # dengung naik (suspense)
        tt = np.arange(int(2.0 * SR)) / SR
        f = 70 + 50 * tt
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.18 * (tt / tt[-1]) + noise(len(tt), 5, 400) * 0.6 * (tt / tt[-1])).astype(np.float32)
    if kind == "sorak":  # sorak + tepuk tangan
        tt = np.arange(int(2.2 * SR)) / SR
        crowd = noise(len(tt), 6, 12) * (0.5 + 0.5 * np.sin(tt * 7) ** 2) * np.minimum(tt * 4, 1) * np.exp(-0.9 * tt) * 0.25
        claps = np.zeros_like(tt); rnd = random.Random(8)
        for _ in range(60):
            st = int(rnd.uniform(0, 1.9) * SR); c = noise(int(0.03 * SR), rnd.randint(0, 999)) * np.exp(-np.arange(int(0.03 * SR)) / 120) * 0.12
            claps[st:st + len(c)] += c
        return (crowd + claps).astype(np.float32)
    if kind == "gelembung":
        out = np.zeros(int(0.9 * SR), np.float32)
        for i in range(5):
            tt = np.arange(int(0.08 * SR)) / SR
            c = (np.sin(2 * np.pi * (500 + i * 140 + 2500 * tt) * tt) * np.exp(-30 * tt) * 0.15).astype(np.float32)
            st = int(i * 0.15 * SR); out[st:st + len(c)] += c
        return out
    if kind == "popcorn":  # rentetan letupan
        out = np.zeros(int(1.8 * SR), np.float32); rnd = random.Random(14)
        for i in range(16):
            tt = np.arange(int(0.05 * SR)) / SR
            c = (noise(len(tt), 50 + i, 3) * np.exp(-60 * tt) * 0.35 + np.sin(2 * np.pi * rnd.uniform(600, 1100) * tt) * np.exp(-50 * tt) * 0.15).astype(np.float32)
            st = int(rnd.uniform(0, 1.6) * SR); out[st:st + len(c)] += c
        return out
    if kind == "splat":
        tt = np.arange(int(0.4 * SR)) / SR
        return (noise(len(tt), 31, 25) * np.exp(-12 * tt) * 0.9 + np.sin(2 * np.pi * (220 - 300 * tt) * tt) * np.exp(-10 * tt) * 0.3).astype(np.float32)
    if kind == "microwave":  # dengung lalu "TING!"
        tt = np.arange(int(1.6 * SR)) / SR
        hum = (np.sin(2 * np.pi * 120 * tt) * 0.06 + np.sin(2 * np.pi * 240 * tt) * 0.03) * (tt < 1.0)
        out = hum.astype(np.float32)
        c = tone(1760, 0.6, 0.3, 5); st = int(1.0 * SR); out[st:st + len(c)] += c[:len(out) - st]
        return out
    if kind == "sedih":  # dua nada turun "wah-wah"
        return np.concatenate([tone(392, 0.35, 0.18, 3), tone(330, 0.6, 0.18, 3)])
    return np.zeros(1, np.float32)


MOODS = {
    "misteri": dict(scale=[0, 3, 7, 10, 12, 15, 10, 7], root=262, bass=[0, 0, -4, -2], dens=0.55, hat=False, vol=0.06),
    "tegang":  dict(scale=[0, 1, 3, 7, 8, 12], root=233, bass=[0, 0, 1, 0], dens=0.4, hat=True, vol=0.05),
    "ceria":   dict(scale=[0, 2, 4, 7, 9, 12, 9, 7], root=392, bass=[0, 0, 5, 7], dens=0.9, hat=True, vol=0.07),
    "epik":    dict(scale=[0, 4, 7, 12, 7, 4, 11, 12], root=330, bass=[0, 5, 7, 5], dens=1.0, hat=True, vol=0.08),
}


def music(segs, total, bpm=100):
    n = int(total * SR) + SR
    out = np.zeros(n, np.float32)
    step = 60 / bpm / 2
    rnd = random.Random(3)
    i, t = 0, 0.0
    while t < total:
        mood = next((m for a, b, m in segs if a <= t < b), segs[-1][2])
        M = MOODS.get(mood, MOODS["ceria"])
        st = int(t * SR)
        if rnd.random() < M["dens"]:
            f = M["root"] * 2 ** (rnd.choice(M["scale"]) / 12)
            note = tone(f, step * 1.8, M["vol"], 6) + tone(f * 2, step * 1.8, M["vol"] * 0.25, 9)
            out[st:st + len(note)] += note[:n - st]
        if i % 4 == 0:
            b = tone(M["root"] / 4 * 2 ** (M["bass"][(i // 8) % 4] / 12), step * 3.6, 0.13, 2.2)
            out[st:st + len(b)] += b[:n - st]
        if i % 16 == 0 and mood in ("misteri", "tegang"):
            for iv in (0, 3, 7):
                pad = tone(M["root"] / 2 * 2 ** (iv / 12), step * 16, 0.025, 0.4)
                out[st:st + len(pad)] += pad[:n - st]
        if M["hat"] and i % 2 == 1:
            h = noise(int(0.04 * SR), i) * np.exp(-np.arange(int(0.04 * SR)) / 300) * 0.03
            out[st:st + len(h)] += h[:n - st]
        if mood == "epik" and i % 4 == 0:
            kk = tone(55, 0.25, 0.25, 18)
            out[st:st + len(kk)] += kk[:n - st]
        i += 1; t += step
    return out


def add(buf, clip, at):
    st = int(max(at, 0) * SR)
    if st >= len(buf): return
    e = min(len(buf), st + len(clip)); buf[st:e] += clip[:e - st]


# ---------------------------------------------------------------- utama
def main():
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--") and "=" not in a}
    opts, pos, i = {}, [], 0
    while i < len(args):
        if args[i] == "--suara" and i + 1 < len(args): opts["suara"] = args[i + 1]; i += 2; continue
        if not args[i].startswith("--"): pos.append(args[i])
        i += 1
    sb = json.load(open(pos[0], encoding="utf-8"))
    out = pos[1] if len(pos) > 1 else "cerita.mp4"
    fast = "--cepat" in flags
    if "--tanpa-suara" in flags: sb["tts"] = "none"
    scenes, cast = sb["scenes"], sb.get("tokoh", {})
    tmp = tempfile.mkdtemp()
    lang = sb.get("bahasa", "id")
    voice = opts.get("suara") or sb.get("suara", "id-ID-ArdiNeural")
    rate, pitch = sb.get("kecepatan", "+5%"), sb.get("nada", "-2Hz")
    clips = [None] * len(scenes)
    whole = sb.get("voice")
    if whole and not os.path.isabs(whole): whole = os.path.join(os.path.dirname(os.path.abspath(pos[0])), whole)
    if whole and os.path.exists(whole):
        print(f"Memakai voiceover sendiri: {whole}")
        va = load_audio(whole)
        wc = [max(len(s["narasi"].split()), 1) for s in scenes]
        for s, w in zip(scenes, wc): s["durasi"] = len(va) / SR * w / sum(wc)
    else:
        whole = None
        if sb.get("tts", "auto") != "none":
            for i, s in enumerate(scenes):
                p = tts(s.get("ucapan", s["narasi"]), os.path.join(tmp, f"v{i}"), voice, lang, rate, pitch)
                if p:
                    clips[i] = load_audio(p)
                    s["durasi"] = max(len(clips[i]) / SR + s.get("jeda", 0.35), s.get("durasi_min", 0))
            got = sum(c is not None for c in clips)
            print(f"Narasi TTS: {got}/{len(scenes)} scene bersuara" + ("" if got else " (TIDAK ADA mesin TTS - video tanpa narasi)"))
        for s in scenes:
            s.setdefault("durasi", max(len(s["narasi"].split()) / 2.7 + 0.4, 2.0, s.get("durasi_min", 0)))
    total = sum(s["durasi"] for s in scenes)
    has_voice = bool(whole) or any(c is not None for c in clips)

    # ---- audio mix
    buf = np.zeros(int(total * SR) + SR, np.float32)
    segs, t0 = [], 0.0
    for s in scenes:
        segs.append((t0, t0 + s["durasi"], s.get("mood", sb.get("mood", "ceria")))); t0 += s["durasi"]
    if sb.get("musik", True):
        add(buf, music(segs, total) * (0.42 if has_voice else 1.0), 0)
    if whole: add(buf, va, 0)
    t0 = 0.0
    for i, s in enumerate(scenes):
        dur = s["durasi"]
        if clips[i] is not None: add(buf, clips[i], t0 + 0.08)
        if i > 0 and s.get("transisi", "geser") != "hitam": add(buf, sfx("whoosh") * 0.45, t0 - 0.15)
        if s.get("bubble"): add(buf, sfx("pop"), t0 + dur * s["bubble"].get("mulai", 0.15))
        if s.get("efek") in ("guncang", "puing"): add(buf, sfx("boom"), t0 + 0.1)
        if s.get("efek") == "kilat": add(buf, sfx("ding"), t0 + 0.05)
        for pr in s.get("props", []):
            if pr.get("anim") == "muncul": add(buf, sfx("pop") * 0.7, t0 + (pr["mulai_rel"] * dur if "mulai_rel" in pr else pr.get("mulai", 0.2)))
        for fx in s.get("sfx", []):
            add(buf, sfx(fx["jenis"]) * fx.get("vol", 1.0), t0 + dur * fx.get("mulai", 0.0))
        for a in s.get("aktor", []):  # langkah kaki otomatis saat berjalan
            if "jalan_ke" in a and a["jalan_ke"] != a.get("x", 0.5):
                ws, wl = a.get("mulai", 0.0) * dur, a.get("lama", 0.85) * dur
                k = 0.0
                while k < wl:
                    add(buf, sfx("langkah") * 0.55, t0 + ws + k); k += 0.3
        t0 += dur
    buf = np.tanh(buf * 1.15) * 0.92
    wav = os.path.join(tmp, "mix.wav")
    with wave.open(wav, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf[:int(total * SR)] * 32767).astype(np.int16).tobytes())

    # ---- video
    preset, crf = ("veryfast", "21") if fast else ("medium", "18")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", wav, "-c:v", "libx264", "-preset", preset, "-crf", crf, "-tune", "animation", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    rnd = random.Random(5)
    debris = [(rnd.uniform(0, W), rnd.uniform(-600, 0), rnd.uniform(20, 60), rnd.uniform(500, 1100)) for _ in range(40)]
    dust = [(rnd.uniform(0, W), rnd.uniform(0, H * 0.8), rnd.uniform(2, 5), rnd.uniform(0, 6.28)) for _ in range(45)]
    prev = None
    XF = 9  # frame crossfade
    for si, s in enumerate(scenes):
        setname = s.get("set", "kota")
        far, near, fg = build_set(setname)
        atmo = atmosphere(setname)
        dur, n = s["durasi"], int(round(s["durasi"] * FPS))
        cam = s.get("kamera", ["geser-kanan", "geser-kiri"][si % 2])
        trans = s.get("transisi", "geser")
        chunks = caption_chunks(s["narasi"])
        bub = s.get("bubble")
        actors = s.get("aktor", [])
        focus = s.get("fokus") or (bub or {}).get("oleh")
        for fi in range(n):
            t = fi / FPS
            p = ease(t / dur)
            pan = {"geser-kanan": -90 + 180 * p, "geser-kiri": 90 - 180 * p}.get(cam, 0)
            if si > 0 and trans == "geser":
                pan += (1 - ease(t / 0.35)) * (120 if si % 2 == 0 else -120)
            frame = far.crop((int(130 + pan * 0.35), 0, int(130 + pan * 0.35) + W, H)).convert("RGBA")
            nx = int(260 + pan)
            frame.alpha_composite(near.crop((nx, 0, nx + W, H)))
            d = ImageDraw.Draw(frame, "RGBA")
            front = []
            for pr in s.get("props", []):
                if pr.get("depan"): front.append(pr); continue
                draw_prop(d, pr, pr.get("x", 0.5) * W - pan, FEET + pr.get("dy", 0), t, s)
            heads = {}
            for a in sorted(actors, key=lambda a: a.get("dy", 0)):
                ch = dict(cast.get(a["id"], {}))
                if a.get("bawa"): ch["_bawa"] = a["bawa"]
                x0 = a.get("x", 0.5)
                x1 = a.get("jalan_ke", x0)
                wk = clamp((t / dur - a.get("mulai", 0.0)) / max(a.get("lama", 0.85), 0.05))
                ax = (x0 + (x1 - x0) * ease(wk)) * W - pan
                act = a.get("aksi", "diam")
                if x1 != x0 and 0 < wk < 1: act = "jalan"
                if a.get("aksi_akhir") and t / dur > a.get("ganti", 0.6): act = a["aksi_akhir"]
                f = a.get("hadap", 1 if x1 >= x0 else -1)
                if act == "jalan": f = 1 if x1 >= x0 else -1
                heads[a["id"]] = draw_char(d, ch, ax, FEET + a.get("dy", 0), a.get("skala", 1.0), f, act, t + si * 1.7, t)
            for pr in front:
                draw_prop(d, pr, pr.get("x", 0.5) * W - pan, FEET + pr.get("dy", 0), t, s)
            if bub and bub.get("oleh") in heads:
                hx, hy = heads[bub["oleh"]]
                draw_bubble(d, bub["teks"], hx, hy, (t - dur * bub.get("mulai", 0.15)) / 0.35)
            gx = int(400 + pan * 1.6)  # lapisan depan bergerak paling cepat
            frame.alpha_composite(fg.crop((gx, 0, gx + W, H)))
            ef = s.get("efek", "")
            d = ImageDraw.Draw(frame, "RGBA")
            if ef == "puing":
                for (dx, dy0, sz, sp) in debris:
                    yy = min(dy0 + sp * t, FEET + 40)
                    d.rectangle([dx - sz, yy - sz, dx + sz, yy + sz], fill=(130, 110, 150), outline=INK, width=5)
            z, fx, fy = 1.0, W / 2, 1000
            if cam == "zoom-in": z = 1.0 + 0.16 * p
            elif cam == "zoom-out": z = 1.16 - 0.16 * p
            elif cam == "dekat" and focus in heads:
                z = 1.0 + 0.45 * ease(t / 0.6); fx, fy = heads[focus][0], heads[focus][1] + 260
            elif cam == "dekat-tengah":
                z = 1.0 + 0.35 * ease(t / 0.8); fx, fy = W / 2, s.get("fokus_y", 1050)
            if z > 1.001:
                cw, chh = W / z, H / z
                lx, ty = clamp(fx - cw / 2, 0, W - cw), clamp(fy - chh / 2, 0, H - chh)
                frame = frame.crop((int(lx), int(ty), int(lx + cw), int(ty + chh))).resize((W, H), Image.BILINEAR)
            if ef in ("guncang", "puing") and t < 0.9:
                off = int(math.sin(t * 60) * 26 * (1 - t / 0.9))
                frame = Image.fromarray(np.roll(np.asarray(frame), off, axis=1))
            frame.alpha_composite(atmo)
            d = ImageDraw.Draw(frame, "RGBA")
            for (dx, dy, r, ph) in dust:  # debu berkilau di udara (volume cahaya)
                yy = (dy - t * 25 * r) % (H * 0.8)
                xx = dx + math.sin(t + ph) * 20
                al = int(70 + 60 * math.sin(t * 2 + ph))
                d.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 240, 200, al))
            if ef == "kilat" and t < 0.25:
                d.rectangle([0, 0, W, H], fill=(255, 255, 255, int(220 * (1 - t / 0.25))))
            draw_caption(d, chunks, t, dur)
            arr = np.asarray(frame.convert("RGB"))
            if fi < XF and si > 0:
                k = ease((fi + 1) / (XF + 1))
                if trans == "hitam":
                    k2 = clamp((fi + 1) / XF)
                    arr = (arr.astype(np.float32) * k2).astype(np.uint8)
                elif prev is not None:
                    arr = (arr.astype(np.float32) * k + prev.astype(np.float32) * (1 - k)).astype(np.uint8)
            if fi == n - 1: prev = arr.copy()
            if s.get("fade_akhir") and fi > n - 12:
                arr = (arr.astype(np.float32) * ((n - fi) / 12)).astype(np.uint8)
            proc.stdin.write(arr.tobytes())
        print(f"scene {si + 1}/{len(scenes)} ok ({dur:.1f}s)", flush=True)
    proc.stdin.close(); proc.wait()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"Selesai: {out} ({total:.1f} detik)")


if __name__ == "__main__":
    main()
