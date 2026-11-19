#!/usr/bin/env python3
"""
Asset collector for the showreel.

Gathers the REAL logos that already exist in the repos:
  * Android adaptive icons  — VectorDrawable XML converted to SVG, rasterised
                              with rsvg-convert, then masked like a launcher icon
  * Plain PNG/ICO icons     — copied and squared off
  * Anything missing        — a typographic monogram tile in the reel's own
                              palette, so it reads as a deliberate design
                              element rather than a fake logo

Writes 256x256 PNGs into assets/logos/.
"""

import os
import re
import subprocess
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets", "logos")
os.makedirs(OUT, exist_ok=True)
AND = "{http://schemas.android.com/apk/res/android}"
SIZE = 256

INK = (16, 24, 32)
PAPER = (233, 234, 229)
VERM = (232, 65, 10)
BLUE = (108, 140, 255)

# ---- sources -------------------------------------------------------------
# key -> ("vector", foreground.xml, values dir) | ("png", path) | ("mono", colour)
H = "/home/kali/"
SOURCES = {
    "pagevoice":        ("vector", H + "Projects/pagevoice/app/src/main/res/drawable/ic_launcher_foreground.xml",
                                   H + "Projects/pagevoice/app/src/main/res/values"),
    "tapread":          ("vector", H + "Projects/tap-read/app/src/main/res/drawable/ic_launcher_foreground.xml",
                                   H + "Projects/tap-read/app/src/main/res/values"),
    "wallscanner":      ("vector", H + "wall-scanner/app/src/main/res/drawable/ic_launcher_foreground.xml",
                                   H + "wall-scanner/app/src/main/res/values"),
    # file-searcher's launcher icon is an unmodified copy of wall-scanner's
    # magnet mark, so it gets a monogram rather than a duplicate logo.
    "filesearcher":     ("mono", BLUE),
    "familylibrary":    ("png", H + "Projects/family-library/android-app/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png"),
    "signalwatch":      ("png", H + "Projects/signalwatch-spy-detector/assets/images/icon.png"),
    "mathart":          ("png", H + "Projects/math-art/icon.png"),
    "screenrecorder":   ("png", H + "Projects/screen-recorder/icon.png"),
    "wddatarecovery":   ("png", H + "Projects/wd-data-recovery/icon.png"),
    "cthulhuchess":     ("png", H + "Projects/cthulhu-chess/build/icon.png"),
    "magiccardduel":    ("png", H + "Projects/magic-card-duel/build/icon.png"),
    "hanreader":        ("png", H + "Projects/zh-reader-extension/icons/icon128.png"),
    "gdriveaccel":      ("png", H + "Projects/gdrive-accelerator/extension/icons/icon128.png"),
    "scrollsnippet":    ("png", H + "Projects/scroll-snippet/icons/icon256.png"),
    # No artwork ever existed for these — monogram tiles instead.
    "ocrscanner":       ("mono", VERM),
    "bookshelfscanner": ("mono", BLUE),
    "phoneprojector":   ("mono", VERM),
}
MONO_LETTER = {"ocrscanner": "OCR", "bookshelfscanner": "BS", "phoneprojector": "PP",
               "filesearcher": "FS"}


def bg_colour(values_dir, default="#101820"):
    """Pull ic_launcher_background out of the project's colours."""
    for name in ("ic_launcher_background.xml", "colors.xml", "ic_launcher_background_color.xml"):
        p = os.path.join(values_dir, name)
        if os.path.exists(p):
            m = re.search(r'"ic_launcher_background">\s*(#[0-9A-Fa-f]{6,8})', open(p).read())
            if m:
                return m.group(1)
    for f in os.listdir(values_dir) if os.path.isdir(values_dir) else []:
        if f.endswith(".xml"):
            m = re.search(r'"ic_launcher_background">\s*(#[0-9A-Fa-f]{6,8})',
                          open(os.path.join(values_dir, f)).read())
            if m:
                return m.group(1)
    return default


def vector_to_svg(xml_path, bg):
    """VectorDrawable -> SVG. Android path data is SVG path syntax already."""
    root = ET.parse(xml_path).getroot()
    vw = float(root.get(AND + "viewportWidth", "108"))
    vh = float(root.get(AND + "viewportHeight", "108"))
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %g %g">'
        % (SIZE, SIZE, vw, vh),
        '<rect x="0" y="0" width="%g" height="%g" fill="%s"/>' % (vw, vh, bg),
    ]

    def emit(node, tx=0.0, ty=0.0):
        for child in node:
            tag = child.tag.split("}")[-1]
            if tag == "group":
                # Only simple translations appear in these icons.
                gx = float(child.get(AND + "translateX", "0") or 0)
                gy = float(child.get(AND + "translateY", "0") or 0)
                emit(child, tx + gx, ty + gy)
            elif tag == "path":
                d = child.get(AND + "pathData", "")
                if not d:
                    continue
                fill = child.get(AND + "fillColor", "#00000000")
                stroke = child.get(AND + "strokeColor")
                sw = child.get(AND + "strokeWidth")
                cap = child.get(AND + "strokeLineCap", "butt")
                join = child.get(AND + "strokeLineJoin", "miter")
                # Android writes #AARRGGBB; fully transparent means "no fill".
                if len(fill) == 9:
                    fill = "none" if fill[1:3] == "00" else "#" + fill[3:]
                style = ['fill="%s"' % (fill if fill else "none")]
                if stroke and stroke != "#00000000":
                    if len(stroke) == 9:
                        stroke = "#" + stroke[3:]
                    style.append('stroke="%s"' % stroke)
                    style.append('stroke-width="%s"' % (sw or "1"))
                    style.append('stroke-linecap="%s"' % cap)
                    style.append('stroke-linejoin="%s"' % join)
                xf = ' transform="translate(%g,%g)"' % (tx, ty) if (tx or ty) else ""
                parts.append('<path d="%s" %s%s/>' % (d, " ".join(style), xf))

    emit(root)
    parts.append("</svg>")
    return "\n".join(parts)


def launcher_mask(img):
    """Crop to the adaptive-icon safe zone and round the corners like a launcher."""
    w, h = img.size
    keep = int(w * 72 / 108.0)                   # visible area of a 108dp canvas
    off = (w - keep) // 2
    img = img.crop((off, off, off + keep, off + keep)).resize((SIZE, SIZE), Image.LANCZOS)
    mask = Image.new("L", (SIZE * 4, SIZE * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE * 4 - 1, SIZE * 4 - 1],
                                           radius=int(SIZE * 4 * 0.23), fill=255)
    mask = mask.resize((SIZE, SIZE), Image.LANCZOS)
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    out.paste(img.convert("RGBA"), (0, 0), mask)
    return out


def square_png(path):
    """Letterbox an existing icon onto a rounded tile."""
    img = Image.open(path).convert("RGBA")
    img.thumbnail((SIZE, SIZE), Image.LANCZOS)
    tile = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    tile.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2), img)
    # Round the corners of icons that are already full-bleed squares.
    mask = Image.new("L", (SIZE * 4, SIZE * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE * 4 - 1, SIZE * 4 - 1],
                                           radius=int(SIZE * 4 * 0.23), fill=255)
    mask = mask.resize((SIZE, SIZE), Image.LANCZOS)
    alpha = tile.split()[3].point(lambda v: v)
    from PIL import ImageChops
    tile.putalpha(ImageChops.multiply(alpha, mask))
    return tile


def monogram(letters, colour):
    """Fallback mark: initials on a flat tile, in the reel's palette."""
    tile = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=int(SIZE * 0.23), fill=colour + (255,))
    size = 104 if len(letters) <= 2 else 74
    f = ImageFont.truetype(os.path.join(HERE, "ArchivoBlack.ttf"), size)
    bb = d.textbbox((0, 0), letters, font=f)
    d.text(((SIZE - bb[2]) / 2 - bb[0], (SIZE - bb[3]) / 2 - bb[1] - 4), letters, font=f, fill=INK)
    return tile


def main():
    made, missing = [], []
    for key, spec in SOURCES.items():
        dst = os.path.join(OUT, key + ".png")
        try:
            if spec[0] == "vector":
                _, xml_path, values = spec
                if not os.path.exists(xml_path):
                    raise FileNotFoundError(xml_path)
                svg = vector_to_svg(xml_path, bg_colour(values))
                tmp = os.path.join(OUT, "_tmp.svg")
                open(tmp, "w").write(svg)
                png = os.path.join(OUT, "_tmp.png")
                subprocess.run(["rsvg-convert", "-w", str(SIZE * 2), "-h", str(SIZE * 2),
                                tmp, "-o", png], check=True)
                launcher_mask(Image.open(png).convert("RGBA")).save(dst)
                os.remove(tmp)
                os.remove(png)
            elif spec[0] == "png":
                if not os.path.exists(spec[1]):
                    raise FileNotFoundError(spec[1])
                square_png(spec[1]).save(dst)
            else:
                monogram(MONO_LETTER.get(key, key[:2].upper()), spec[1]).save(dst)
            made.append(key)
        except Exception as e:
            missing.append("%s (%s: %s)" % (key, type(e).__name__, e))
            monogram(MONO_LETTER.get(key, key[:2].upper()), VERM).save(dst)

    print("logos built : %d -> %s" % (len(made), OUT))
    for m in missing:
        print("  fell back  :", m)


if __name__ == "__main__":
    main()
