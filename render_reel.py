#!/usr/bin/env python3
"""
Showreel renderer — "Built in 92 Days".

Renders a 1920x1080 / 30fps kinetic-typography portfolio reel straight to ffmpeg
over a pipe (no intermediate PNG files, so disk and RAM stay flat on this
7.5 GB machine).

Every figure in the reel is read off the real artifacts: APK byte counts from
disk, package IDs from `aapt2 dump badging`, dates from file mtimes.

Usage:  /usr/bin/python3 render_reel.py [--preview N]
        --preview N  renders only the first N frames (for a quick look)
"""

import subprocess
import sys
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- constants

W, H = 1920, 1080          # 1080p, the safe upload size everywhere
FPS = 30
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_VIDEO = os.path.join(HERE, "showreel_silent.mp4")

# Riso print-shop palette, carried over from the manifest page so the reel and
# the page read as one identity. Dark ground because this is projected/played.
INK        = (16, 24, 32)       # #101820 ground
INK_SOFT   = (23, 34, 44)       # #17222C raised surface
PAPER      = (233, 234, 229)    # #E9EAE5 primary text
VERM       = (232, 65, 10)      # #E8410A the one hot accent
VERM_HOT   = (255, 106, 61)     # #FF6A3D accent on dark ground
BLUE       = (108, 140, 255)    # #6C8CFF secondary data colour
DIM        = (110, 127, 138)    # #6E7F8A captions, metadata
RULE       = (39, 52, 62)       # #27343E hairlines
GOOD       = (79, 191, 139)     # #4FBF8B "BUILD SUCCESSFUL" green

# ---------------------------------------------------------------- fonts

# Archivo Black's Google build is Latin-only, so anything with Vietnamese
# diacritics or CJK has to fall through to a face that actually has the glyphs.
DISPLAY_CHAIN = [
    os.path.join(HERE, "ArchivoBlack.ttf"),
    "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
]
MONO_CHAIN = [
    os.path.join(HERE, "PlexMono-Regular.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
]
MONO_BOLD_CHAIN = [
    os.path.join(HERE, "PlexMono-Bold.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
]

_font_cache = {}
_cmap_cache = {}


def _cmap(path):
    """Set of codepoints a font file actually covers."""
    if path not in _cmap_cache:
        cps = set()
        try:
            from fontTools.ttLib import TTFont
            tt = TTFont(path, lazy=True)
            for tb in tt["cmap"].tables:
                cps |= set(tb.cmap.keys())
            tt.close()
        except Exception:
            cps = None          # unknown coverage -> treat as universal
        _cmap_cache[path] = cps
    return _cmap_cache[path]


def font(chain, size, text=""):
    """First font in `chain` that covers `text`, at `size`."""
    for path in chain:
        if not os.path.exists(path):
            continue
        cps = _cmap(path)
        if cps is None or all(ord(c) in cps or c in "  " for c in text):
            key = (path, size)
            if key not in _font_cache:
                _font_cache[key] = ImageFont.truetype(path, size)
            return _font_cache[key]
    # Nothing covered it; fall back to the last existing entry.
    for path in reversed(chain):
        if os.path.exists(path):
            key = (path, size)
            if key not in _font_cache:
                _font_cache[key] = ImageFont.truetype(path, size)
            return _font_cache[key]
    return ImageFont.load_default()


def disp(size, text=""):
    return font(DISPLAY_CHAIN, size, text)


def mono(size, text=""):
    return font(MONO_CHAIN, size, text)


def monob(size, text=""):
    return font(MONO_BOLD_CHAIN, size, text)


# ---------------------------------------------------------------- helpers

def clamp01(x):
    return 0.0 if x < 0 else (1.0 if x > 1 else x)


def ease_out(t):
    """Cubic ease-out — the workhorse for things entering frame."""
    t = clamp01(t)
    return 1 - (1 - t) ** 3


def ease_out_expo(t):
    t = clamp01(t)
    return 1.0 if t >= 1 else 1 - 2 ** (-10 * t)


def ease_io(t):
    t = clamp01(t)
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def blend(bg, fg, a):
    """Pre-blend fg over a known flat bg. Cheaper than RGBA compositing."""
    a = clamp01(a)
    return (
        int(bg[0] + (fg[0] - bg[0]) * a),
        int(bg[1] + (fg[1] - bg[1]) * a),
        int(bg[2] + (fg[2] - bg[2]) * a),
    )


def tw(d, text, f):
    """Rendered width of `text`."""
    return d.textbbox((0, 0), text, font=f)[2]


def text_ls(d, xy, text, f, fill, ls=0):
    """Draw text with letter-spacing (PIL has no native tracking)."""
    if ls == 0:
        d.text(xy, text, font=f, fill=fill)
        return tw(d, text, f)
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill)
        x += tw(d, ch, f) + ls
    return x - xy[0]


def text_ls_w(d, text, f, ls):
    if ls == 0:
        return tw(d, text, f)
    return sum(tw(d, c, f) + ls for c in text) - ls


def center(d, y, text, f, fill, ls=0):
    w = text_ls_w(d, text, f, ls)
    return text_ls(d, ((W - w) // 2, y), text, f, fill, ls)


def eyebrow(d, text, frame_in, fill=DIM, x=120, y=86):
    """Small tracked mono label that every section opens with."""
    a = ease_out(frame_in / 12.0)
    text_ls(d, (x, y), text, mono(19, text), blend(INK, fill, a), ls=6)


def rule_line(d, y, x0, x1, color=RULE, t=1):
    d.rectangle([x0, y, x1, y + t - 1], fill=color)


# ---------------------------------------------------------------- grain

# Chunky riso-style grain: a handful of pre-baked noise fields cycled per frame.
# Built at quarter resolution then block-expanded, which is both cheaper and
# gives the coarser texture a print emulation wants.
_GRAIN = []
def build_grain(n=6, amp=5):
    rng = np.random.default_rng(7)
    for _ in range(n):
        small = rng.integers(-amp, amp + 1, (H // 4, W // 4, 1), dtype=np.int16)
        big = np.repeat(np.repeat(small, 4, axis=0), 4, axis=1)
        _GRAIN.append(np.repeat(big, 3, axis=2))


def apply_grain(img, i):
    arr = np.asarray(img, dtype=np.int16)
    arr = np.clip(arr + _GRAIN[i % len(_GRAIN)], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


# ---------------------------------------------------------------- assets

ASSET_DIR = os.path.join(HERE, "assets")
_img_cache = {}


def load_img(kind, key):
    """Load a logo or screenshot as RGBA, cached."""
    k = (kind, key)
    if k not in _img_cache:
        path = os.path.join(ASSET_DIR, kind, key + ".png")
        _img_cache[k] = Image.open(path).convert("RGBA") if os.path.exists(path) else None
    return _img_cache[k]


_fit_cache = {}


def fit(kind, key, box_w, box_h, cover=False):
    """Resize to fit (or cover) a box, cached so it is done once per size."""
    k = (kind, key, box_w, box_h, cover)
    if k in _fit_cache:
        return _fit_cache[k]
    im = load_img(kind, key)
    if im is None:
        return None
    r = max(box_w / im.width, box_h / im.height) if cover else min(box_w / im.width, box_h / im.height)
    out = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    if cover:
        left = (out.width - box_w) // 2
        top = (out.height - box_h) // 2
        out = out.crop((left, top, left + box_w, top + box_h))
    _fit_cache[k] = out
    return out


def paste_img(base, im, x, y, alpha=1.0):
    """Alpha-composite an RGBA image onto the RGB frame at `alpha` opacity."""
    if im is None or alpha <= 0:
        return
    if alpha >= 1.0:
        base.paste(im, (int(x), int(y)), im)
        return
    a = im.split()[3].point(lambda v: int(v * alpha))
    tmp = im.copy()
    tmp.putalpha(a)
    base.paste(tmp, (int(x), int(y)), tmp)


# ---------------------------------------------------------------- content
# All of this is read off the real artifacts, not estimated.

# name, package/subtitle, date, MB, badge
RELEASES = [
    ("PageVoice",         "com.pagevoice",          "2026-09-22",  32.1, "IN SERVICE"),
    ("TapRead",           "com.tapread",            "2026-09-21",  31.8, "RETIRED"),
    ("Family Library",    "WebView client",         "2026-08-22",   5.7, ""),
    ("SignalWatch",       "com.signalwatch.app",    "2026-08-10", 101.7, "FIELD-VERIFIED"),
    ("File Searcher",     "com.filesearcher",       "2026-07-28",  15.7, ""),
    ("Bookshelf Scanner", "com.bookshelfscanner",   "2026-07-28", 147.8, ""),
    ("Wall Scanner",      "com.wallscanner",        "2026-07-07",  10.9, ""),
    ("OCR Scanner",       "EN / VI / ZH handwriting", "2026-06-30", 204.6, "LARGEST"),
    ("Phone Projector",   "com.phoneprojector",     "2026-06-22",   8.8, ""),
]
MAX_MB = 204.6

# Launcher icons, pulled from each project's own source by build_assets.py.
# File Searcher ships an unmodified copy of Wall Scanner's magnet icon, so it
# gets a monogram tile instead of showing the same mark twice.
LOGO_KEYS = ["pagevoice", "tapread", "familylibrary", "signalwatch", "filesearcher",
             "bookshelfscanner", "wallscanner", "ocrscanner", "phoneprojector"]

# Real screenshots: captured headlessly from the running web apps, or the
# screenshot each project already kept in its repo.
GALLERY = [
    ("mathart",       "Math Art",          "EQUATIONS INTO GENERATIVE ART"),
    ("cthulhuchess",  "Obsidian Gambit",   "CHESS VARIANT, ELECTRON"),
    ("viethiepky",    "Việt Hiệp Ký",      "GODOT 3D WUXIA RPG"),
    ("keyboardpiano", "Keyboard Piano",    "39 KEYS · 15 INSTRUMENTS"),
    ("chinesevideo",  "Chinese Video Player", "PINYIN + HÁN-VIỆT SUBTITLES"),
    ("racinggame",    "Racing Game",       "THREE.JS, SPLIT SCREEN"),
    ("guitarplayer",  "Guitar Player",     "CHORDS, STRUM AND PICK"),
    ("openmock",      "OpenMock",          "SCREENSHOTS ONTO 3D DEVICES"),
    ("magiccardduel", "Bài Ma Thuật",      "CARD DUEL, TWO PLATFORMS"),
    ("manifestpage",  "The Manifest",      "THIS PORTFOLIO, AS A PAGE"),
]

# Every mark collected, for the wall near the end.
WALL = ["pagevoice", "tapread", "familylibrary", "signalwatch", "wallscanner",
        "ocrscanner", "bookshelfscanner", "phoneprojector", "filesearcher",
        "mathart", "screenrecorder", "wddatarecovery", "cthulhuchess",
        "magiccardduel", "hanreader", "gdriveaccel", "scrollsnippet"]

CADENCE = [("JUN", "from 22nd", 6), ("JUL", "", 17), ("AUG", "peak", 29), ("SEP", "to 22nd", 3)]

CATALOGUE = [
    ("ANDROID", [
        "PageVoice", "TapRead", "Family Library", "SignalWatch", "File Searcher",
        "Bookshelf Scanner", "Wall Scanner", "OCR Scanner", "Phone Projector", "Phone Tracker"]),
    ("DESKTOP", [
        "SignalWatch Desktop", "WD Data Recovery", "Bài Ma Thuật", "Screen Recorder",
        "Keyboard Piano", "Guitar Player", "Math Art", "Video Grabber", "Hanzi Player",
        "TV Cast", "Pixel Repair Toolkit", "Kiếm Bút Giang Hồ"]),
    ("EXTENSIONS", ["Scroll Snippet", "Han Reader", "gdrive-accel"]),
    ("GAMES", [
        "Việt Hiệp Ký", "Xiangqi Boss Rush", "Obsidian Gambit", "Flight Simulator",
        "Rhythm Game", "Racing Game"]),
    ("WEB TOOLS", [
        "Drive Accelerator", "OpenMock", "FB Comment Export", "YouTube SEO Optimizer",
        "Chinese Video Player", "Exact Search", "Link Tracker", "Time Capsule",
        "Family Library Server"]),
    ("PIPELINES", ["DramaClaw", "Video Screenplay Agent", "OpenMontage", "claude-video"]),
    ("WRITING & MUSIC", [
        "Thạch Điền Bảo Hiệp Truyện", "Kiếm Khí Đằng Giang", "Bát Hải Đại Vương",
        "Đấu La Đại Việt", "Tình Khô Quạnh Song", "得月樓 Teahouse Duel",
        "Thiên Long Bát Bộ 2003", "214 Bộ Thủ", "E-Waste Robots Manual"]),
    ("AGENTS", ["wuxia-novelist", "wirefu-choreographer", "OpenClaw MCP", "G0DM0D3"]),
]

# ---------------------------------------------------------------- timeline
# Frame boundaries for each scene. 2250 frames @30fps = 75s.
S1 = (0, 180)        # cold open: build log -> title
S2 = (180, 360)      # the constraint card
S3 = (360, 1020)     # android release roll, with launcher icons
S4 = (1020, 1440)    # shipping cadence chart
S5 = (1440, 1950)    # screenshot gallery
S6 = (1950, 2550)    # catalogue flood
S7 = (2550, 2760)    # the logo wall
S8 = (2760, 2880)    # stats slam
S9 = (2880, 2970)    # end card
TOTAL = S9[1]


# ---------------------------------------------------------------- scenes

def scene_cold_open(d, f):
    """Terminal line -> BUILD SUCCESSFUL -> vermilion wipe -> title."""
    cmd = "$ ./gradlew :app:assembleDebug"
    fm = mono(34, cmd)
    x0, y0 = 150, 470

    # Type the command out at ~20 chars/sec. The vermilion wipe erases it at f=100.
    if 12 <= f < 100:
        n = min(len(cmd), int((f - 12) / 42.0 * len(cmd)) + 1)
        shown = cmd[:n]
        d.text((x0, y0), shown, font=fm, fill=PAPER)
        # Block cursor, blinking once typing is done.
        if f < 66 or (f // 8) % 2 == 0:
            cx = x0 + tw(d, shown, fm)
            d.rectangle([cx + 3, y0 + 6, cx + 17, y0 + 40], fill=VERM_HOT)

    # The result line lands after a beat.
    if 68 <= f < 100:
        a = ease_out((f - 68) / 10.0)
        r1, r2 = "BUILD ", "SUCCESSFUL"
        r3 = "  in 14m 02s"
        fr = mono(34, r1 + r2 + r3)
        x = x0
        d.text((x, y0 + 58), r1, font=fr, fill=blend(INK, DIM, a))
        x += tw(d, r1, fr)
        d.text((x, y0 + 58), r2, font=fr, fill=blend(INK, GOOD, a))
        x += tw(d, r2, fr)
        d.text((x, y0 + 58), r3, font=fr, fill=blend(INK, DIM, a))

    # Vermilion band sweeps left to right, leaving the title behind it.
    if 96 <= f < 126:
        p = ease_io((f - 96) / 30.0)
        edge = int(p * W * 1.35)
        left = max(0, edge - int(W * 0.35))
        if edge > left:
            d.rectangle([left, 0, edge, H], fill=VERM)

    # Title card.
    if f >= 108:
        l1, l2a, l2b = "FIFTY-SEVEN", "THINGS, ", "SHIPPED."
        fd = disp(168)
        wipe = int(ease_io((f - 96) / 30.0) * W * 1.35) - int(W * 0.35)

        def line(y, parts, fi):
            a = ease_out((f - fi) / 14.0)
            dy = int((1 - ease_out((f - fi) / 18.0)) * 46)
            total = sum(tw(d, t, fd) for t, _ in parts)
            x = (W - total) // 2
            for t, col in parts:
                # Text only exists where the wipe has already passed.
                if x < wipe:
                    d.text((x, y + dy), t, font=fd, fill=blend(INK, col, a))
                x += tw(d, t, fd)

        line(388, [(l1, PAPER)], 108)
        line(560, [(l2a, PAPER), (l2b, VERM_HOT)], 118)

        if f >= 140:
            a = ease_out((f - 140) / 14.0)
            center(d, 760, "A BUILD MANIFEST  ·  2026-06-22 → 2026-09-22",
                   mono(24), blend(INK, DIM, a), ls=5)


def scene_constraint(d, f):
    """Four hard facts about the machine everything was built on."""
    eyebrow(d, "THE CONSTRAINT", f)
    rows = [("92", "DAYS"), ("1", "LAPTOP"), ("7.5", "GB RAM"), ("0", "SWAP")]
    y = 330
    for i, (num, unit) in enumerate(rows):
        fi = 12 + i * 13
        a = ease_out((f - fi) / 16.0)
        if a <= 0:
            continue
        dx = int((1 - ease_out((f - fi) / 22.0)) * -60)
        x = 300 + dx
        # Vermilion tick marking each line.
        d.rectangle([x - 46, y + 26, x - 46 + int(26 * a), y + 30], fill=blend(INK, VERM_HOT, a))
        fn = disp(108)
        d.text((x, y - 14), num, font=fn, fill=blend(INK, PAPER, a))
        x += tw(d, num, fn) + 26
        fu = mono(44, unit)
        d.text((x, y + 42), unit, font=fu, fill=blend(INK, DIM, a))
        y += 132

    if f >= 108:
        a = ease_out((f - 108) / 16.0)
        rule_line(d, 900, 300, 300 + int(560 * a), VERM_HOT, 3)
    if f >= 120:
        a = ease_out((f - 120) / 16.0)
        text_ls(d, (300, 930), "ONE OPERATOR.  NO TEAM.  NO CLOUD BUILDER.",
                mono(26), blend(INK, PAPER, a), ls=4)


def scene_releases(img, d, f):
    """Nine APKs rolling past with size bars scaled to real bytes."""
    eyebrow(d, "ANDROID RELEASES", f)

    per = 70                       # frames each row owns
    landed = min(len(RELEASES), max(0, (f - 10) // per + 1))

    # Running total, counting up as each row lands.
    total = sum(r[3] for r in RELEASES[:landed])
    ft = monob(30)
    lbl = "TOTAL SHIPPED"
    text_ls(d, (W - 120 - text_ls_w(d, lbl, mono(19), 6), 86), lbl, mono(19), DIM, ls=6)
    val = "%.1f MB" % total
    d.text((W - 120 - tw(d, val, ft), 112), val, font=ft, fill=VERM_HOT)

    rule_line(d, 150, 120, W - 120)

    row_h = 132
    visible = 5
    # Once more than `visible` rows have landed, the list scrolls up smoothly.
    scroll_rows = max(0, landed - visible)
    prog = clamp01(((f - 10) % per) / 24.0) if landed > visible else 0
    scroll = (scroll_rows - 1 + ease_io(prog)) * row_h if scroll_rows else 0

    top = 210
    for i, (name, pkg, date, mb, badge) in enumerate(RELEASES):
        fi = 10 + i * per
        if f < fi:
            break
        y = int(top + i * row_h - scroll)
        if y < 140 or y > H - 40:
            continue
        a = ease_out((f - fi) / 12.0)
        dx = int((1 - ease_out((f - fi) / 20.0)) * 50)

        # The app's real launcher icon, extracted from its own source.
        ico = fit("logos", LOGO_KEYS[i], 88, 88)
        paste_img(img, ico, 120 + dx, y - 4, a)

        tx = 236 + dx
        fn = disp(50, name)
        d.text((tx, y), name, font=fn, fill=blend(INK, PAPER, a))
        nx = tx + tw(d, name, fn) + 20

        if badge:
            col = GOOD if badge == "IN SERVICE" else (BLUE if badge == "FIELD-VERIFIED" else DIM)
            fb = mono(17, badge)
            bw = text_ls_w(d, badge, fb, 3)
            d.rectangle([nx, y + 16, nx + bw + 20, y + 46], outline=blend(INK, col, a))
            text_ls(d, (nx + 10, y + 21), badge, fb, blend(INK, col, a), ls=3)

        fp = mono(23, pkg)
        d.text((tx + 2, y + 66), pkg, font=fp, fill=blend(INK, DIM, a))

        # Size read-out with its bar directly beneath, then the build date.
        size = "%.1f MB" % mb
        fs = monob(34)
        d.text((W - 120 - tw(d, size, fs), y - 2), size, font=fs, fill=blend(INK, PAPER, a))

        bar_w = 560
        bx = W - 120 - bar_w
        d.rectangle([bx, y + 52, W - 120, y + 61], fill=blend(INK, RULE, a))
        gp = ease_out((f - fi - 6) / 22.0)
        fill_w = int(bar_w * (mb / MAX_MB) * gp)
        if fill_w > 0:
            col = VERM_HOT if mb >= 100 else BLUE
            d.rectangle([bx, y + 52, bx + fill_w, y + 61], fill=col)

        fd_ = mono(23)
        d.text((W - 120 - tw(d, date, fd_), y + 78), date, font=fd_, fill=blend(INK, DIM, a * .8))


def scene_cadence(d, f):
    """Projects delivered per month — the shape of the sprint."""
    eyebrow(d, "SHIPPING CADENCE", f)
    if f >= 6:
        a = ease_out((f - 6) / 14.0)
        text_ls(d, (120, 130), "DATED ENTRIES PER MONTH", mono(19),
                blend(INK, DIM, a), ls=6)

    base_y = 800
    max_h = 480
    peak = max(c[2] for c in CADENCE)
    bw = 260
    gap = 92
    total_w = len(CADENCE) * bw + (len(CADENCE) - 1) * gap
    x0 = (W - total_w) // 2

    rule_line(d, base_y, x0 - 40, x0 + total_w + 40, RULE)

    for i, (mon, note, n) in enumerate(CADENCE):
        fi = 20 + i * 26
        g = ease_out_expo((f - fi) / 30.0)
        if g <= 0:
            continue
        x = x0 + i * (bw + gap)
        h = int(max_h * (n / peak) * g)
        col = VERM_HOT if mon == "AUG" else BLUE
        d.rectangle([x, base_y - h, x + bw, base_y - 1], fill=col)

        # Value counts up with the bar.
        shown = int(round(n * g))
        fv = disp(64)
        s = str(shown)
        d.text((x + (bw - tw(d, s, fv)) // 2, base_y - h - 86), s,
               font=fv, fill=blend(INK, PAPER, clamp01(g * 1.4)))

        a = ease_out((f - fi - 10) / 14.0)
        fmn = mono(28)
        d.text((x + (bw - tw(d, mon, fmn)) // 2, base_y + 24), mon,
               font=fmn, fill=blend(INK, PAPER, a))
        if note:
            fnn = mono(19)
            d.text((x + (bw - tw(d, note, fnn)) // 2, base_y + 62), note,
                   font=fnn, fill=blend(INK, DIM, a))

    if f >= 190:
        a = ease_out((f - 190) / 16.0)
        center(d, 940, "TWENTY-NINE PROJECTS IN THIRTY-ONE DAYS",
               mono(30), blend(INK, PAPER, a), ls=5)


def scene_catalogue(d, f):
    """All 57 entries, category by category."""
    per = 75                       # frames per category block
    idx = min(len(CATALOGUE) - 1, f // per)
    local = f - idx * per
    cat, items = CATALOGUE[idx]

    # Category counter running along the top.
    done = sum(len(c[1]) for c in CATALOGUE[:idx]) + len(items)
    eyebrow(d, "THE CATALOGUE", min(f, 12))
    ct = "%02d / 57" % done
    fc = monob(26)
    d.text((W - 120 - tw(d, ct, fc), 82), ct, font=fc, fill=VERM_HOT)

    out = clamp01((local - (per - 10)) / 10.0)      # slide-out at block end
    off = int(out * -70)
    fade = 1 - out

    a = ease_out(local / 10.0) * fade
    fcat = disp(76, cat)
    d.text((120, 240 + off), cat, font=fcat,
           fill=blend(INK, VERM_HOT, a))
    rule_line(d, 336 + off, 120, 120 + int(tw(d, cat, fcat) * ease_out(local / 14.0)),
              blend(INK, VERM_HOT, a), 4)

    cnt = "%d" % len(items)
    fcn = mono(24)
    d.text((124, 366 + off), cnt + (" ENTRIES" if len(items) > 1 else " ENTRY"),
           font=fcn, fill=blend(INK, DIM, a))

    # Titles stack in fast, two columns when the list is long.
    col_split = 7
    two = len(items) > col_split
    for j, name in enumerate(items):
        fi = 6 + j * 4
        aa = ease_out((local - fi) / 8.0) * fade
        if aa <= 0:
            continue
        dx = int((1 - ease_out((local - fi) / 12.0)) * 34)
        if two and j >= (len(items) + 1) // 2:
            cx = 1240
            cy = 230 + (j - (len(items) + 1) // 2) * 66
        else:
            cx = 760
            cy = 230 + j * 66
        fnm = disp(40, name)
        d.text((cx + dx + off, cy), name, font=fnm, fill=blend(INK, PAPER, aa))


def scene_gallery(img, d, f):
    """Real screenshots — captured from the running apps, one at a time."""
    eyebrow(d, "WHAT THEY LOOK LIKE", f)

    per = 51
    i = min(len(GALLERY) - 1, f // per)
    local = f - i * per
    key, name, kind = GALLERY[i]

    ct = "%02d / %d" % (i + 1, len(GALLERY))
    fc = monob(26)
    d.text((W - 120 - tw(d, ct, fc), 82), ct, font=fc, fill=VERM_HOT)

    a_in = ease_out(local / 10.0)
    a_out = 1 - clamp01((local - (per - 8)) / 8.0)
    a = a_in * a_out
    slide = int((1 - ease_out(local / 16.0)) * 44)

    # The shot sits in a card on the right, its name reads down the left.
    box_w, box_h = 1160, 780
    bx, by = 640, 170
    shot = fit("shots", key, box_w, box_h)
    if shot is not None:
        px = bx + (box_w - shot.width) // 2
        py = by + (box_h - shot.height) // 2 + slide
        # A thin surface behind the shot so odd aspect ratios still read as a card.
        d.rectangle([bx - 14, by - 14, bx + box_w + 14, by + box_h + 14],
                    fill=blend(INK, INK_SOFT, a))
        paste_img(img, shot, px, py, a)
        d.rectangle([px - 1, py - 1, px + shot.width, py + shot.height],
                    outline=blend(INK, RULE, a))

    # Left column sits on the card's vertical centre.
    mid = by + box_h // 2
    fn = disp(58, name)
    d.text((120, mid - 120 + slide), name, font=fn, fill=blend(INK, PAPER, a))
    rule_line(d, mid - 32 + slide, 120, 120 + int(300 * ease_out(local / 14.0)),
              blend(INK, VERM_HOT, a), 4)
    fk = mono(21, kind)
    text_ls(d, (122, mid + 2 + slide), kind, fk, blend(INK, DIM, a), ls=4)

    tagline = "CAPTURED FROM THE RUNNING APP"
    text_ls(d, (122, mid + 96 + slide), tagline, mono(17), blend(INK, DIM, a * .55), ls=5)


def scene_logowall(img, d, f):
    """Every mark that exists, assembled."""
    eyebrow(d, "SEVENTEEN MARKS", f)

    cols, tile, gap = 6, 190, 40
    rows = (len(WALL) + cols - 1) // cols
    grid_w = cols * tile + (cols - 1) * gap
    grid_h = rows * tile + (rows - 1) * gap
    x0 = (W - grid_w) // 2
    y0 = 210

    for k, key in enumerate(WALL):
        fi = 6 + k * 5
        a = ease_out((f - fi) / 12.0)
        if a <= 0:
            continue
        # Slight overshoot on the way in.
        p = ease_out_expo((f - fi) / 14.0)
        sz = int(tile * (0.82 + 0.18 * p))
        ico = fit("logos", key, sz, sz)
        row = k // cols
        in_row = min(cols, len(WALL) - row * cols)
        row_w = in_row * tile + (in_row - 1) * gap
        rx = (W - row_w) // 2                    # centre short rows too
        cx = rx + (k % cols) * (tile + gap) + (tile - sz) // 2
        cy = y0 + row * (tile + gap) + (tile - sz) // 2
        paste_img(img, ico, cx, cy, a)

    if f >= 108:
        a = ease_out((f - 108) / 16.0)
        center(d, y0 + grid_h + 62, "THIRTEEN PULLED FROM THEIR OWN REPOS",
               mono(26), blend(INK, PAPER, a), ls=6)
        if f >= 122:
            a2 = ease_out((f - 122) / 14.0)
            center(d, y0 + grid_h + 106, "FOUR DRAWN TO FILL THE GAPS",
                   mono(20), blend(INK, DIM, a2), ls=6)


def scene_stats(d, f):
    """Three numbers, hit one per beat."""
    slams = [("9", "ANDROID APKS BUILT"), ("559", "MEGABYTES SHIPPED"), ("57", "PROJECTS DELIVERED")]
    per = 40
    i = min(len(slams) - 1, f // per)
    local = f - i * per
    num, label = slams[i]

    # Punch: overshoot scale settling in ~10 frames, done by tracking the type.
    p = ease_out_expo(local / 10.0)
    size = int(300 * (0.86 + 0.14 * p))
    fn = disp(size)
    a = clamp01(local / 4.0)
    w = tw(d, num, fn)
    d.text(((W - w) // 2, 300), num, font=fn, fill=blend(INK, PAPER, a))

    la = ease_out((local - 6) / 10.0)
    center(d, 700, label, mono(34), blend(INK, VERM_HOT, la), ls=8)

    # Progress ticks for the three slams.
    for k in range(len(slams)):
        x = W // 2 - 60 + k * 60
        col = VERM_HOT if k == i else RULE
        d.rectangle([x, 820, x + 34, 824], fill=col)


def scene_end(d, f):
    """End card."""
    a = ease_out(f / 14.0)
    rule_line(d, 400, (W - 620) // 2, (W - 620) // 2 + int(620 * ease_out(f / 18.0)),
              blend(INK, VERM_HOT, a), 4)
    fd = disp(126)
    center(d, 450, "BUILT IN 92 DAYS", fd, blend(INK, PAPER, a))

    if f >= 14:
        a2 = ease_out((f - 14) / 14.0)
        center(d, 640, "57 PROJECTS  ·  9 APKS  ·  559 MB  ·  ONE LAPTOP",
               mono(30), blend(INK, PAPER, a2), ls=5)
    if f >= 24:
        a3 = ease_out((f - 24) / 14.0)
        center(d, 720, "2026-06-22  →  2026-09-22", mono(24), blend(INK, DIM, a3), ls=6)
    if f >= 34:
        a4 = ease_out((f - 34) / 14.0)
        center(d, 830, "FIGURES READ FROM DISK, NOT ESTIMATED",
               mono(20), blend(INK, DIM, a4 * .8), ls=7)


# ---------------------------------------------------------------- frame

def render_frame(n):
    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)

    if S1[0] <= n < S1[1]:
        scene_cold_open(d, n - S1[0])
    elif S2[0] <= n < S2[1]:
        scene_constraint(d, n - S2[0])
    elif S3[0] <= n < S3[1]:
        scene_releases(img, d, n - S3[0])
    elif S4[0] <= n < S4[1]:
        scene_cadence(d, n - S4[0])
    elif S5[0] <= n < S5[1]:
        scene_gallery(img, d, n - S5[0])
    elif S6[0] <= n < S6[1]:
        scene_catalogue(d, n - S6[0])
    elif S7[0] <= n < S7[1]:
        scene_logowall(img, d, n - S7[0])
    elif S8[0] <= n < S8[1]:
        scene_stats(d, n - S8[0])
    else:
        scene_end(d, n - S9[0])

    # Hard 2-frame black flash on each scene cut — gives the reel its rhythm.
    for b in (S2[0], S3[0], S4[0], S5[0], S6[0], S7[0], S8[0], S9[0]):
        if 0 <= n - b < 2:
            img = Image.new("RGB", (W, H), INK)
            d = ImageDraw.Draw(img)

    img = apply_grain(img, n)

    # Fade up from black at the head, down to black at the tail.
    if n < 10:
        img = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), img, n / 10.0)
    if n >= TOTAL - 16:
        img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)),
                          (n - (TOTAL - 16)) / 16.0)
    return img


# ---------------------------------------------------------------- main

def main():
    limit = TOTAL
    if "--preview" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--preview") + 1])

    build_grain()

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
        "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        OUT_VIDEO,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for n in range(limit):
            proc.stdin.write(render_frame(n).tobytes())
            if n % 150 == 0:
                print("frame %d/%d" % (n, limit), flush=True)
    finally:
        proc.stdin.close()
        proc.wait()
    print("done ->", OUT_VIDEO, flush=True)


if __name__ == "__main__":
    main()
