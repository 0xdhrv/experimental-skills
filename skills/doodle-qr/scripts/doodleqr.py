#!/usr/bin/env python3
"""doodleqr - QR codes that are pixel art or freehand doodles, and still decode.

  doodleqr.py guide --version 5 -o guide.png
  doodleqr.py make  --data https://example.com --art cat.txt --style pixel  -o out.png
  doodleqr.py make  --data https://example.com --art ink.svg --style doodle -o out.png
  doodleqr.py make  --data https://example.com --text "hi! come say hello" -o out.png
  doodleqr.py make  --data https://example.com --art ink.svg --style doodle --motion draw -o out.gif
  doodleqr.py check out.png --expect https://example.com
"""
import argparse
import copy
import base64
import io
import json
import math
import random
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import cv2  # noqa: F401
    import numpy as np
    import resvg_py  # noqa: F401
    import zxingcpp  # noqa: F401
    from PIL import Image, ImageFilter, ImageOps, ImageSequence
except ImportError as e:
    sys.exit(f"missing package ({e.name}). Run: pip install -r {Path(__file__).parent / 'requirements.txt'}")

import handwriting
import icons
import qrcore as Q
import verify

DARK_MAX = 0.42    # a dark module must be at most this bright
LIGHT_MIN = 0.88   # tinted light modules below this make zbar-type readers fail (measured, not guessed)
PAPER_MIN = 0.72
MIDDLE = 0.57      # threshold used when reading a finished picture back
QUIET = 4
ANIMATED = (".gif", ".webp", ".apng")
MOTIONS = {"boil": (3, 6), "bounce": (8, 10), "sway": (8, 8), "twinkle": (6, 5), "draw": (14, 8)}   # frames, fps
MAX_FRAMES = 48
ICON_FLAWS = .04    # share of an icon's modules that may need patching


def prng(*key):
    """Randomness tied to a place, so marks that do not change between frames do not jump either."""
    return random.Random(":".join(map(str, key)))


# ---------------------------------------------------------------- colour

def rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise SystemExit(f"bad colour '{h}': use #rgb or #rrggbb")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexa(c):
    return "#%02x%02x%02x" % tuple(int(round(max(0, min(255, x)))) for x in c)


def luma(c):
    return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255


def as_dark(c, ceil):
    y = luma(c)
    return c if y <= ceil else tuple(x * ceil / y for x in c)


def as_light(c, floor):
    y = luma(c)
    if y >= floor:
        return c
    k = (floor + 0.01 - y) / (1 - y)
    return tuple(x + (255 - x) * k for x in c)


# ---------------------------------------------------------------- art loading

def load_grids(path):
    """Text pixel art. '#'=ink  '.'=paper  ' ' or '?'=don't care; other letters via 'r: #e4572e' header lines.
    A line of three or more dashes starts the next animation frame."""
    pal, rows, frames = {"#": None, ".": "paper"}, [], []
    for line in Path(path).read_text().splitlines():
        m = re.fullmatch(r"(\S):\s*(#[0-9a-fA-F]{3,6})\s*", line)
        if m and not rows:
            pal[m[1]] = rgb(m[2])
        elif rows and re.fullmatch(r"-{3,}\s*", line):
            frames.append(rows)
            rows = []
        elif line.strip() or rows:
            rows.append(line.rstrip("\n"))
    frames.append(rows)
    for f in frames:
        while f and not f[-1].strip():
            f.pop()
    frames = [f for f in frames if f]
    if not frames:
        raise SystemExit(f"{path}: no pixel rows found")
    w, h = max(len(r) for f in frames for r in f), max(map(len, frames))
    unknown = {c for f in frames for r in f for c in r} - set(pal) - {" ", "?"}
    if unknown:
        raise SystemExit(f"{path}: no colour given for {sorted(unknown)}; add header lines like 'r: #e4572e'")
    return [[[pal[c] if c not in " ?" else "any" for c in r.ljust(w)] for r in f + [""] * (h - len(f))] for f in frames]


def svg_root(path):
    for p, u in (("", "http://www.w3.org/2000/svg"), ("xlink", "http://www.w3.org/1999/xlink")):
        ET.register_namespace(p, u)
    root = ET.fromstring(Path(path).read_bytes())
    if not root.get("viewBox"):
        w, h = (re.match(r"[\d.]+", root.get(k) or "") for k in ("width", "height"))
        if not (w and h):
            raise SystemExit(f"{path}: SVG needs a viewBox, or width and height")
        root.set("viewBox", f"0 0 {w[0]} {h[0]}")
    return root


def raster(svg, px):
    import resvg_py
    data = resvg_py.svg_to_bytes(svg_string=svg, width=px, height=px)
    return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


# ---------------------------------------------------------------- pixel mode

def pixel_cells(a, bg):
    """Art as rows of: None (ink), 'paper', 'any' or an rgb tuple."""
    if a.art.lower().endswith(".svg"):
        root = svg_root(a.art)
        im = raster(ET.tostring(root, encoding="unicode"), 1024)
        vb = [float(x) for x in re.split(r"[ ,]+", root.get("viewBox").strip())]
        im = im.resize((1024, max(1, round(1024 * vb[3] / vb[2]))))
    else:
        im = ImageOps.exif_transpose(Image.open(a.art)).convert("RGBA")
    if a.art_width:
        w = a.art_width
    elif max(im.size) <= 64:
        w = im.width * a.scale
    else:
        w = 24
    h = max(1, round(im.height * w / im.width))
    small = im.resize((w, h), Image.NEAREST if w % im.width == 0 else Image.BOX)
    if a.dither:
        g = Image.alpha_composite(Image.new("RGBA", small.size, (*bg, 255)), small).convert("L")
        d = np.array(ImageOps.autocontrast(g, cutoff=1).convert("1"))
        return [[None if not d[y, x] else "paper" for x in range(w)] for y in range(h)]
    px = np.array(small)
    return [["any" if px[y, x, 3] < 110 else tuple(int(v) for v in px[y, x, :3]) for x in range(w)] for y in range(h)]


def halo_weight(mask, near, far, reach):
    """Weight for empty modules: highest next to the art, falling off with distance."""
    n = len(mask)
    if not mask.any():
        return np.full((n, n), far)
    import cv2
    d = cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_C, 3)
    return np.clip(near - (near - far) * (d - 1) / reach, far, near)


def view(x, k):
    return np.rot90(x, k)


def pixel_plan(a, version, cells, shift=(0, 0)):
    n = Q.size_of(version)
    h, w = len(cells), max(map(len, cells))
    x0, y0 = a.at or ((n - w) // 2, (n - h) // 2)
    x0, y0 = x0 + shift[0], y0 + shift[1]
    grid = [["any"] * n for _ in range(n)]
    for y, row in enumerate(cells):
        for x, c in enumerate(row):
            if 0 <= y0 + y < n and 0 <= x0 + x < n:
                grid[y0 + y][x0 + x] = c
    target, art = np.zeros((n, n), bool), np.zeros((n, n), bool)
    for y in range(n):
        for x in range(n):
            c = grid[y][x]
            if c == "any":
                continue
            art[y, x] = True
            target[y, x] = c is None or (c != "paper" and luma(c) < a.threshold)
    weight = halo_weight(art, 0.7, 0.2, 5)
    # Modules on a light/dark boundary carry the outline, which is what makes pixel art legible.
    p = np.pad(target, 1, mode="edge")
    edge = np.zeros_like(art)
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        edge |= p[1 + dy:n + 1 + dy, 1 + dx:n + 1 + dx] != target
    weight[art] = np.where(edge, 1.6, 1.0)[art]
    return grid, art, target, weight, (x0, y0, w, h)


def finder_overlap(art, version, k):
    _, _, kind = Q.function_patterns(version)
    return int((art & (view(kind, k) == 1)).sum())


def pixel_svg(a, r, grid, mods, kind, fg, bg, noise, dark_max):
    n = r.size
    s = []

    def colour(y, x):
        c, dark = grid[y][x], mods[y, x]
        if kind[y, x] in (1, 3) or c in ("any", "paper", None):
            base = fg if kind[y, x] == 1 or c is None else noise
            return base if dark else bg
        spread = max(c) - min(c)
        if spread < 24:               # greys: snap to plain ink/paper so outlines stay crisp
            return fg if dark else (c if luma(c) >= a.light_min else bg)
        return as_dark(c, dark_max) if dark else as_light(c, a.light_min)

    loose = a.module != "square"
    for y in range(n):
        x = 0
        while x < n:
            c = colour(y, x)
            on_art = grid[y][x] not in ("any",) or kind[y, x] == 1
            if loose and not on_art:
                if mods[y, x]:
                    if a.module == "dot":
                        s.append(f'<circle cx="{x + .5}" cy="{y + .5}" r=".4" fill="{hexa(c)}"/>')
                    else:
                        s.append(f'<rect x="{x + .06}" y="{y + .06}" width=".88" height=".88" rx=".28" fill="{hexa(c)}"/>')
                x += 1
                continue
            e = x + 1
            while e < n and colour(y, e) == c and not (loose and grid[y][e] == "any" and kind[y, e] != 1):
                e += 1
            if c != bg:
                s.append(f'<rect x="{x}" y="{y}" width="{e - x}" height="1" fill="{hexa(c)}"/>')
            x = e
    return wrap(n, bg, '<g shape-rendering="crispEdges">' * (not loose) + "".join(s) + "</g>" * (not loose))


def wrap(n, bg, body):
    t = n + 2 * QUIET
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="{-QUIET} {-QUIET} {t} {t}" width="{t * 20}" height="{t * 20}">'
            f'<rect x="{-QUIET}" y="{-QUIET}" width="{t}" height="{t}" fill="{hexa(bg)}"/>{body}</svg>')


# ---------------------------------------------------------------- doodle mode

def smooth(pts, closed=False):
    """Quadratic path through the midpoints - reads as one relaxed pen stroke."""
    f = lambda p: f"{p[0]:.3f} {p[1]:.3f}"
    if closed:
        mid = lambda a, b: ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        out = "M" + f(mid(pts[-1], pts[0]))
        for i, p in enumerate(pts):
            out += f"Q{f(p)} {f(mid(p, pts[(i + 1) % len(pts)]))}"
        return out + "Z"
    # Catmull-Rom, so the stroke really passes through every module centre it has to darken
    out = "M" + f(pts[0])
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 5.5, p1[1] + (p2[1] - p0[1]) / 5.5)
        c2 = (p2[0] - (p3[0] - p1[0]) / 5.5, p2[1] - (p3[1] - p1[1]) / 5.5)
        out += f"C{f(c1)} {f(c2)} {f(p2)}"
    return out


def sketch_box(cx, cy, half, rng, wob, steps=4):
    c = [(-half, -half), (half, -half), (half, half), (-half, half)]
    pts = []
    for i in range(4):
        (ax, ay), (bx, by) = c[i], c[(i + 1) % 4]
        for s in range(steps):
            t = s / steps
            pts.append((cx + ax + (bx - ax) * t + rng.uniform(-wob, wob), cy + ay + (by - ay) * t + rng.uniform(-wob, wob)))
    return "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in pts) + "Z"


def finder_svg(cx, cy, style, ink, bg, rng):
    i, b = hexa(ink), hexa(bg)
    pad = f'<rect x="{cx - 4.3}" y="{cy - 4.3}" width="8.6" height="8.6" rx="1" fill="{b}"/>'
    if style == "sketch":
        d = [sketch_box(cx, cy, h, rng, w) for h, w in ((3.5, .13), (2.5, .1), (1.5, .1))]
        return pad + (f'<g stroke-linejoin="round" stroke-width=".25"><path d="{d[0]}" fill="{i}" stroke="{i}"/>'
                      f'<path d="{d[1]}" fill="{b}" stroke="{b}" stroke-width=".01"/><path d="{d[2]}" fill="{i}" stroke="{i}" stroke-width=".1"/></g>')
    r = (0, 0, 0) if style == "square" else (2.1, 1.3, 1.0)
    return pad + "".join(f'<rect x="{cx - h}" y="{cy - h}" width="{2 * h}" height="{2 * h}" rx="{q}" fill="{f}"/>'
                         for h, q, f in ((3.5, r[0], i), (2.5, r[1], b), (1.5, r[2], i)))


def blob(x, y, r, rng, wob=.12, k=9):
    a0 = rng.uniform(0, 6.28)
    pts = [(x + r * (1.06 + rng.uniform(-wob, wob)) * math.cos(a0 + i * 6.283 / k),
            y + r * (1.06 + rng.uniform(-wob, wob)) * math.sin(a0 + i * 6.283 / k)) for i in range(k)]
    return smooth(pts, True)


def star(x, y, r, rng, points=5, inner=.52):
    a0 = rng.uniform(0, 6.28)
    pts = [(x + (r if i % 2 == 0 else r * inner) * math.cos(a0 + i * math.pi / points),
            y + (r if i % 2 == 0 else r * inner) * math.sin(a0 + i * math.pi / points)) for i in range(points * 2)]
    return "M" + "L".join(f"{p:.3f} {q:.3f}" for p, q in pts) + "Z"


HEART = "M0 .92C-1.5 -.1 -.95 -1.05 -.4 -.95C-.12 -.9 0 -.62 0 -.5C0 -.62 .12 -.9 .4 -.95C.95 -1.05 1.5 -.1 0 .92Z"


def mark_svg(x, y, kind, r, col, rng, custom=None):
    f = f'fill="{hexa(col)}"'
    if kind in icons.MINI and kind not in ("heart", "star"):
        return f'<path d="{icons.MINI[kind]}" transform="translate({x:.3f} {y:.3f}) rotate({rng.uniform(-10, 10):.0f}) scale({r * 1.6:.3f})" {f}/>'
    if custom:
        return f'<path d="{custom}" transform="translate({x:.3f} {y:.3f}) rotate({rng.uniform(-18, 18):.0f}) scale({r * 1.35:.3f})" {f}/>'
    if kind == "heart":
        return f'<path d="{HEART}" transform="translate({x:.3f} {y + .02:.3f}) rotate({rng.uniform(-18, 18):.0f}) scale({r * 1.42:.3f})" {f}/>'
    if kind == "star":
        return f'<path d="{star(x, y, r * 1.6, rng, 5, .6)}" {f} stroke="{hexa(col)}" stroke-width=".06" stroke-linejoin="round"/>'
    if kind == "flower":
        a0 = rng.uniform(0, 6.28)
        petals = "".join(f'<circle cx="{x + r * .75 * math.cos(a0 + i * 1.2566):.3f}" cy="{y + r * .75 * math.sin(a0 + i * 1.2566):.3f}" r="{r * .6:.3f}"/>' for i in range(5))
        return f"<g {f}>{petals}<circle cx='{x:.3f}' cy='{y:.3f}' r='{r * .7:.3f}'/></g>"
    return f'<path d="{blob(x, y, r, rng)}" {f}/>'


def chains(cells, seed, longest):
    """Group neighbouring dark modules into short strokes. Moves only between adjacent centres, so no
    stroke ever crosses a module that has to stay light."""
    left, out = set(cells), []
    while left:
        p = min(left, key=lambda q: (sum((q[0] + a, q[1] + b) in left for a in (-1, 0, 1) for b in (-1, 0, 1)), q))
        left.discard(p)
        rng = prng(seed, "chain", *p)
        path, d = [p], None
        while len(path) < longest:
            nb = [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a or b) and (p[0] + a, p[1] + b) in left]
            if not nb:
                break
            d = max(nb, key=lambda v: (v == d) * .8 + rng.random() - .35 * (abs(v[0]) + abs(v[1]) - 1))
            p = (p[0] + d[0], p[1] + d[1])
            left.discard(p)
            path.append(p)
        out.append(path)
    return out


def sample_centres(im, n, rad):
    """Fraction of a disc round each module centre that is dark. `im` covers the symbol plus quiet zone."""
    t = n + 2 * QUIET
    s = im.width / t
    g = np.array(im.convert("RGB"), float) @ [0.299, 0.587, 0.114] / 255
    k = max(1, int(round(rad * s)))
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    disc = (yy ** 2 + xx ** 2) <= k * k
    out = np.zeros((n, n))
    for r in range(n):
        for c in range(n):
            y, x = int((r + QUIET + .5) * s), int((c + QUIET + .5) * s)
            out[r, c] = (g[y - k:y + k + 1, x - k:x + k + 1][disc] < MIDDLE).mean()
    return out


def art_svg(a, n):
    """Art placed in module coordinates. Without --place it fills the symbol, so an SVG drawn with
    viewBox '0 0 N N' lands exactly where the guide says."""
    if a.place:
        x, y, w = a.place
    else:
        x, y, w = 0, 0, n
    if a.art.lower().endswith(".svg"):
        root = svg_root(a.art)
        vb = [float(v) for v in re.split(r"[ ,]+", root.get("viewBox").strip())]
        h = w * vb[3] / vb[2] if a.place else n
        for k, v in zip(("x", "y", "width", "height"), (x, y, w, h)):
            root.set(k, f"{v:g}")
        return ET.tostring(root, encoding="unicode")
    im = ImageOps.exif_transpose(Image.open(a.art)).convert("RGBA")
    im.thumbnail((1600, 1600))
    if a.ink_only:   # scanned/photographed line art: keep the ink, drop the paper
        import cv2
        flat = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("L")
        g = cv2.GaussianBlur(np.array(flat), (0, 0), 1.2)
        k = max(im.size) // 12 | 1    # wider than any pen stroke, so closing leaves only paper + shadows
        paper = cv2.GaussianBlur(cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8)), (0, 0), k / 3)
        rel = g / np.maximum(paper, 1).astype(float)
        lo = np.percentile(rel, 1)
        al = np.clip((lo + (1 - lo) * .65 - rel) / ((1 - lo) * .3), 0, 1) * 255
        px = np.zeros((*g.shape, 4), np.uint8)
        px[:, :, :3] = rgb(a.ink)
        px[:, :, 3] = al
        im = Image.fromarray(px)
    if not a.place:
        w = n if im.width >= im.height else n * im.width / im.height
        x, y = (n - w) / 2, (n - w * im.height / im.width) / 2
    b = io.BytesIO()
    im.save(b, "PNG")
    u = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    return f'<image x="{x:g}" y="{y:g}" width="{w:g}" height="{w * im.height / im.width:g}" href="{u}" xlink:href="{u}"/>'


def finders_svg(a, n, kind, ink, bg, seed):
    fd = ""
    for cy, cx in ((3.5, 3.5), (3.5, n - 3.5), (n - 3.5, 3.5), (n - 3.5, n - 3.5)):
        if kind[int(cy), int(cx)] == 1:
            fd += finder_svg(cx, cy, a.finders, ink, bg, prng(seed, "finder", cx, cy))
    return fd


def doodle_marks(a, frac, mods, kind, bg, noise, dot, seed):
    n = len(mods)
    need = [(x, y) for y in range(n) for x in range(n) if mods[y, x] and frac[y, x] < .6 and kind[y, x] != 1]
    holes = [(x, y) for y in range(n) for x in range(n) if not mods[y, x] and frac[y, x] > .4 and kind[y, x] != 1]
    s = [f'<path d="{blob(x + .5, y + .5, dot * .95, prng(seed, x, y), .08)}" fill="{hexa(bg)}"/>' for x, y in holes]
    singles = {"dots": ["dot"], "scribble": ["dot"], "mixed": ["dot", "dot", "heart", "star", "flower"],
               "icons": [k for k in a.icon_list if k in icons.MINI] or ["dot"]}.get(a.marks, [a.marks.rstrip("s")])
    longest = {"scribble": 6, "mixed": 5}.get(a.marks, 1)
    if a.mark_path:
        longest = 1
    j = .05
    for path in chains(need, seed, longest):
        rng = prng(seed, "mark", *path[0])
        pts = [(x + .5 + rng.uniform(-j, j), y + .5 + rng.uniform(-j, j)) for x, y in path]
        if len(pts) > 1:
            s.append(f'<path d="{smooth(pts)}" fill="none" stroke="{hexa(noise)}" stroke-width="{dot * 2.1:.3f}" stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            s.append(mark_svg(*pts[0], rng.choice(singles), dot, noise, rng, a.mark_path))
    return "".join(s), len(need), len(holes)


def soft_repair(a, svg_of, body, mods, kind, bg, noise, seed, sigma=.3):
    """Look at the drawing through a slightly out-of-focus lens and touch up only the modules whose
    centre would land on the wrong side of the threshold there."""
    n, extra, fixes = len(mods), "", set()
    lim = a.soft_dark + (1 - a.soft_dark) * luma(noise)    # a coloured mark can never get as dark as black
    for r in (.24, .31, .38, .44):
        im = raster(svg_of(body + extra), (n + 2 * QUIET) * 16).convert("L").filter(ImageFilter.GaussianBlur(sigma * 16))
        g = np.array(im, float) / 255
        c = ((np.arange(n) + QUIET + .5) * 16).astype(int)
        g = g[np.ix_(c, c)]
        bad = np.where(mods, g > lim, g < a.soft_light) & (kind != 1)
        if not bad.any():
            break
        for y, x in np.argwhere(bad):
            fixes.add((y, x))
            extra += f'<path d="{blob(x + .5, y + .5, r, prng(seed, "fix", x, y), .06)}" fill="{hexa(noise if mods[y, x] else bg)}"/>'
    return extra, len(fixes)


def enclosed(ink):
    """Blank modules surrounded by ink (the inside of a face, a letter counter...)."""
    import cv2
    m = cv2.copyMakeBorder(ink.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    cv2.floodFill(m, None, (0, 0), 2)
    return m[1:-1, 1:-1] == 0


# ---------------------------------------------------------------- commands

def pick_version(a, overlap):
    if a.version:
        return a.version
    first = None
    for v in range(3 if a.style == "doodle" else 5, 21):
        if Q.free_fraction(a.data, v, a.ecc, a.carrier) < .55:
            continue
        first = first or v
        if overlap(v) == 0:
            return v
        if v - first >= 6:
            break
    if not first:
        raise SystemExit("payload is too long to leave room for art; shorten the link or pass --version")
    return first


def art_files(a):
    """Expand --art into single still files; an animated GIF/WebP/APNG becomes one PNG per frame."""
    out = []
    for f in a.art_list:
        if not Path(f).is_file():
            raise SystemExit(f"art file not found: {f}")
        if f.lower().endswith((".svg", ".txt")):
            out.append(f)
            continue
        im = Image.open(f)
        count = getattr(im, "n_frames", 1)
        if count == 1:
            out.append(f)
            continue
        limit = min(a.frames or 24, MAX_FRAMES)
        keep = sorted({round(i * count / limit) for i in range(limit)} & set(range(count))) if count > limit else range(count)
        tmp = Path(tempfile.mkdtemp(prefix="doodleqr-"))
        total = 0
        for i, fr in enumerate(ImageSequence.Iterator(im)):
            total += fr.info.get("duration", 100) or 100
            if i in keep:
                fr.convert("RGBA").save(tmp / f"{i:04d}.png")
                out.append(str(tmp / f"{i:04d}.png"))
        a.source_fps = 1000 * len(keep) / total
    return out


def with_art(a, path):
    b = copy.copy(a)
    b.art = path
    return b


def strokes(root):
    """Split an SVG into drawable strokes in drawing order (a path with several M commands is several strokes)."""
    ns = "{http://www.w3.org/2000/svg}"
    out = []
    for parent in list(root.iter()):
        if parent.tag in (ns + "defs", ns + "clipPath", ns + "mask"):
            continue
        for el in list(parent):
            if el.tag not in {ns + t for t in ("path", "line", "polyline", "polygon", "circle", "ellipse", "rect", "text")}:
                continue
            d = el.get("d", "")
            parts = re.findall(r"M[^M]*", d) if el.tag == ns + "path" and "m" not in d else []
            if len(parts) > 1 and el.get("fill", "none") == "none":
                at = list(parent).index(el)
                parent.remove(el)
                for k, piece in enumerate(parts):
                    e = copy.deepcopy(el)
                    e.set("d", piece)
                    parent.insert(at + k, e)
                    out.append((parent, e))
            else:
                out.append((parent, el))
    return out


def draw_frames(a, n, count):
    """The doodle draws itself: strokes appear in document order, each growing along its path."""
    if not a.art.lower().endswith(".svg"):
        raise SystemExit("--motion draw needs SVG strokes; for images use boil, bounce, sway or twinkle")
    root = ET.fromstring(art_svg(a, n))
    items = strokes(root)
    # weight each stroke by how much ink it lays down, so the pen moves at an even speed
    size = []
    for _, e in items:
        r = copy.deepcopy(root)
        for p, x in strokes(r):
            if ET.tostring(x) != ET.tostring(e):
                p.remove(x)
        size.append(1 + (np.array(raster(wrap(n, (255, 255, 255), ET.tostring(r, encoding="unicode")), (n + 8) * 4).convert("L")) < 128).sum())
    ends = np.cumsum(size) / sum(size)
    out = []
    for f in range(1, count + 1):
        r, t, prev = copy.deepcopy(root), f / count, 0.0
        for (p, e), end in zip(strokes(r), ends):
            done = min(1.0, (t - prev) / (end - prev))
            if done <= 0:
                p.remove(e)
            elif done < 1:
                e.set("pathLength", "1")
                e.set("stroke-dasharray", f"{done:.4f} 9")
            prev = end
        out.append(ET.tostring(r, encoding="unicode"))
    return out


def doodle_frames(a, files, n):
    """[(art markup, wobble seed)] for every frame."""
    if a.text:
        body = handwriting.to_svg(a.lines, a.text_scale, a.ink, a.seed, smooth)
        tmp = Path(tempfile.mkdtemp(prefix="doodleqr-")) / "text.svg"
        tmp.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}">{body}</svg>')
        files = [str(tmp)]
    if len(files) > 1:
        return [(art_svg(with_art(a, f), n), a.seed) for f in files]
    b = with_art(a, files[0])
    if not a.motion:
        return [(art_svg(b, n), a.seed)]
    count = a.frames or MOTIONS[a.motion][0]
    if a.motion == "draw":
        return [(m, a.seed) for m in draw_frames(b, n, count)]
    body, c, out = art_svg(b, n), n / 2, []
    for i in range(count):
        w = 2 * math.pi * i / count
        if a.motion == "boil":
            out.append((f'<filter id="boil" filterUnits="userSpaceOnUse" x="0" y="0" width="{n}" height="{n}">'
                        f'<feTurbulence type="fractalNoise" baseFrequency=".18" numOctaves="1" seed="{a.seed * 10 + i}"/>'
                        f'<feDisplacementMap in="SourceGraphic" scale="{1.1 * a.amount:g}" xChannelSelector="R" yChannelSelector="G"/></filter>'
                        f'<g filter="url(#boil)">{body}</g>', a.seed + i))
        elif a.motion == "bounce":
            out.append((f'<g transform="translate(0 {-1.6 * a.amount * abs(math.sin(w / 2)):.3f})">{body}</g>', a.seed))
        elif a.motion == "sway":
            out.append((f'<g transform="rotate({3.5 * a.amount * math.sin(w):.3f} {c} {c})">{body}</g>', a.seed))
        else:
            out.append((body, a.seed))
    return out


def pixel_frames(a, files, bg):
    """[(cells, shift)] for every frame."""
    base = []
    for f in files:
        if f.lower().endswith(".txt"):
            for cells in load_grids(f):
                base.append([[c for c in r for _ in range(a.scale)] for r in cells for _ in range(a.scale)])
        else:
            base.append(pixel_cells(with_art(a, f), bg))
    if len(base) > 1 or not a.motion:
        return [(c, (0, 0)) for c in base]
    cells, count = base[0], a.frames or MOTIONS[a.motion][0]
    if a.motion == "boil":
        raise SystemExit("--motion boil is a pen effect; for pixel art use bounce, sway, twinkle, draw or several frames")
    if a.motion == "draw":
        h = len(cells)
        return [([r if y < math.ceil(h * (f + 1) / count) else ["any"] * len(r) for y, r in enumerate(cells)], (0, 0)) for f in range(count)]
    amp = max(1, round(a.amount))
    out = []
    for i in range(count):
        w = 2 * math.pi * i / count
        out.append((cells, {"bounce": (0, -round(amp * abs(math.sin(w / 2)))), "sway": (round(amp * math.sin(w)), 0)}.get(a.motion, (0, 0))))
    return out


def fit_text(a):
    """Smallest symbol the words fit in, then the largest lettering that fits it."""
    low = a.version or pick_version(a, lambda v: 0 if v >= 4 else 1)
    for v in [a.version] if a.version else range(max(4, low), 13):
        _, _, kind = Q.function_patterns(v)
        blocked = np.isin(view(kind, a.k), (1, 3, 4))
        link = view(Q.fixed_modules(a.data, v, a.ecc, a.carrier), a.k)
        for wall in (blocked | link, blocked) if a.version else (blocked | link,):
            for scale in [a.text_size] if a.text_size else (3, 2.5, 2, 1.5, 1):
                lines = handwriting.layout(a.text, Q.size_of(v), wall, scale)
                if lines:
                    a.lines, a.text_scale = lines, scale
                    return v
    raise SystemExit("the words do not fit" + (f" in version {a.version}" if a.version else "") + "; use fewer or shorter words, or a larger --version")


def scatter_icons(a, v, frames, bg, noise):
    """Fill the empty space with doodles before solving, so they are part of the picture and not decoration on top."""
    n = Q.size_of(v)
    _, _, kind = Q.function_patterns(v)
    ink = np.zeros((n, n), bool)
    for body, _ in frames:
        ink |= sample_centres(raster(wrap(n, bg, body), (n + 2 * QUIET) * 12), n, .5) > .02
    p = np.pad(ink, 1)
    near = sum(p[1 + dy:n + 1 + dy, 1 + dx:n + 1 + dx].astype(int) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) > 0
    free = (view(kind, a.k) == 0) & ~view(Q.fixed_modules(a.data, v, a.ecc, a.carrier), a.k) & ~near & ~enclosed(ink)
    names = [] if a.small_icons else [k for k in a.icon_list if k in icons.BIG]
    spots = icons.pack(free, prng(a.seed, "icons"), names) if names else []

    def dress(keep):
        art = "".join(icons.big(*k, hexa(noise), hexa(bg)) for k in keep)
        zone = np.zeros((n, n), bool)
        for k in keep:
            zone[box_of(k)] = True
        return [(body + art, seed) for body, seed in frames], zone

    # The code cannot honour every module of every icon. Patching a solid shape full of holes looks bad and scans
    # worse, so solve once, keep the icons that came out clean, and solve again with the bits the others gave back.
    while spots:
        dressed, zone = dress(spots)
        pl = plan_frame(a, v, dressed[-1], n, (0, 0, 0), bg)
        w = pl["weight"]
        w[zone] = np.minimum(w[zone], .8)
        r = Q.solve(a.data, v, a.ecc, view(pl["target"], -a.k), view(w, -a.k), a.carrier, 0, a.mask)
        wrong = view(r.modules, a.k) != pl["target"]
        flaws = sorted(((wrong[box_of(k)].mean(), i) for i, k in enumerate(spots)), reverse=True)
        drop = {i for f, i in flaws[:max(1, len(spots) // 6)] if f > ICON_FLAWS}
        if not drop:
            break
        spots = [k for i, k in enumerate(spots) if i not in drop]
    return dress(spots)


def box_of(spot):
    _, x, y, h, _ = spot
    return slice(int(y - h), int(y + h)), slice(int(x - h), int(x + h))


def plan_frame(a, v, fr, n, ink, bg):
    """What one frame wants from the solver: target, weight, own art mask."""
    if a.style == "pixel":
        grid, art, target, weight, box = pixel_plan(a, v, fr[0], fr[1])
        return dict(grid=grid, art=art, target=target, weight=weight, box=box, seed=a.seed)
    plain = raster(wrap(n, bg, fr[0]), (n + 2 * QUIET) * 24)
    frac = sample_centres(plain, n, .2)
    whole = sample_centres(plain, n, .5)
    target, inked = frac > .5, whole > .06
    weight = halo_weight(inked, .9, .35, 5)
    weight[enclosed(inked)] = 1.3
    weight[inked] = 1.2                              # a stray dot beside a stroke is the ugliest place for one
    weight[target] = 1.5                             # holes in strokes hurt most
    weight[(frac >= .4) & (frac <= .6)] = .5         # stroke edge crosses the centre: either value is a small touch-up
    return dict(body=fr[0], art=whole > .3, target=target, weight=weight, seed=fr[1])


def draw_symbol(a, r, pl, ink, bg, noise, tune):
    n, mods, kind = r.size, view(r.modules, a.k), view(r.kind, a.k)
    if a.style == "pixel":
        return pixel_svg(a, r, pl["grid"], mods, kind, ink, bg, noise, tune), {}
    base = pl["body"] + finders_svg(a, n, kind, ink, bg, pl["seed"])
    frac = sample_centres(raster(wrap(n, bg, base), (n + 2 * QUIET) * 24), n, .2)
    marks, nd, nh = doodle_marks(a, frac, mods, kind, bg, noise, tune, pl["seed"])
    fix, nf = soft_repair(a, lambda b: wrap(n, bg, b), base + marks, mods, kind, bg, noise, pl["seed"])
    return wrap(n, bg, base + marks + fix), {"added_marks": nd, "holes_in_art": nh, "blur_touchups": nf}


def encode(images, durations, suffix):
    """Animated file as bytes. One shared palette and no dithering: dither speckle is noise to a scanner."""
    b = io.BytesIO()
    if suffix == ".gif":
        w, h = images[0].size
        pick = images[:: max(1, len(images) // 4)][:5]
        sheet = Image.new("RGB", (w, h * len(pick)))
        for i, im in enumerate(pick):
            sheet.paste(im, (0, h * i))
        pal = sheet.quantize(64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        fr = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in images]
        fr[0].save(b, "GIF", save_all=True, append_images=fr[1:], duration=durations, loop=0, optimize=False)
    elif suffix == ".webp":
        images[0].save(b, "WEBP", save_all=True, append_images=images[1:], duration=durations, loop=0, lossless=True)
    else:
        images[0].save(b, "PNG", save_all=True, append_images=images[1:], duration=durations, loop=0)
    return b.getvalue()


def decode_frames(source):
    im = Image.open(source)
    return [f.convert("RGB") for f in ImageSequence.Iterator(im)]


def make(a):
    ink, bg = rgb(a.ink), rgb(a.paper)
    noise = rgb(a.noise) if a.noise else ink
    for nm, c in (("--ink", ink), ("--noise", noise)):
        if luma(c) > DARK_MAX:
            raise SystemExit(f"{nm} {hexa(c)} is too light to scan as dark (luma {luma(c):.2f}, max {DARK_MAX})")
    if luma(bg) < PAPER_MIN:
        raise SystemExit(f"--paper {hexa(bg)} is too dark (luma {luma(bg):.2f}, min {PAPER_MIN}); inverted codes fail on many phones")
    a.k = (a.rotate // 90) % 4
    if a.compact:
        a.data = Q.compact_url(a.data)
    if bool(a.text) == bool(a.art_list):
        raise SystemExit("give either --art or --text")
    if a.text and a.style == "pixel":
        raise SystemExit("--text is handwriting, which is a doodle; for pixel lettering draw a text grid")
    a.style = a.style or ("doodle" if a.text else None)
    if not a.style:
        raise SystemExit("--art needs --style pixel or --style doodle")
    a.marks = a.marks or ("icons" if a.text else "scribble")
    a.icon_list = [k.strip() for k in a.icons.split(",")] if a.icons else list(icons.NAMES)
    if set(a.icon_list) - set(icons.NAMES):
        raise SystemExit(f"unknown icons {sorted(set(a.icon_list) - set(icons.NAMES))}; choose from {', '.join(icons.NAMES)}")
    a.spend = a.spend or 0.0
    a.source_fps = None
    notes = []
    if luma(noise) > 0.3:
        notes.append(f"--noise {hexa(noise)} has luma {luma(noise):.2f}; above 0.30 zbar-type readers start to fail, so pick a deeper shade")
    files = art_files(a) if a.art_list else []
    if a.text:
        a.text, swapped = handwriting.clean(a.text)
        if not a.text.strip():
            raise SystemExit("--text is empty")
        if swapped:
            notes.append(f"letters written without their accents: {' '.join(swapped)}")

    if a.style == "pixel":
        frames = pixel_frames(a, files, bg)
        v = pick_version(a, lambda v: max(finder_overlap(pixel_plan(a, v, *f)[1], v, a.k) for f in frames))
    else:
        if any(f.lower().endswith(".txt") for f in files):
            raise SystemExit("text grids are pixel art: use --style pixel")
        v = fit_text(a) if a.text else pick_version(a, lambda v: 0)
        frames = doodle_frames(a, files, Q.size_of(v))
        zone = None
        if a.marks == "icons":
            frames, zone = scatter_icons(a, v, frames, bg, noise)
    n = Q.size_of(v)
    out = Path(a.out)
    moving = len(frames) > 1
    if len(frames) > MAX_FRAMES:
        raise SystemExit(f"{len(frames)} frames is too many (max {MAX_FRAMES}); use fewer")
    if moving and out.suffix.lower() not in ANIMATED:
        out = out.with_suffix(".gif")
    if not moving and out.suffix.lower() in ANIMATED:
        raise SystemExit("only one frame: add --motion, pass several --art files, or separate grid frames with '---'")
    if moving and a.carrier == "fragment":
        raise SystemExit("--carrier fragment puts the art in the link, so every frame would scan as a different link; use padding for animations")

    plans = [plan_frame(a, v, f, n, ink, bg) for f in frames]
    if a.style == "doodle" and zone is not None:
        for p in plans:
            p["weight"][zone] = np.minimum(p["weight"][zone], .8)    # when bits run short, the filler gives way first
    ov = max(finder_overlap(p["art"], v, a.k) for p in plans)
    if ov:
        notes.append(f"{ov} art modules sit under the corner finder squares and are hidden; move the art or use --rotate")
    if a.style == "pixel":
        for x, y, w, h in {p["box"] for p in plans}:
            if x < 0 or y < 0 or x + w > n or y + h > n:
                notes.append(f"art ({w}x{h} at {x},{y}) is cropped by the {n}x{n} symbol")
                break
    # One weight map for the whole film: the same modules stay under control in every frame, so whatever
    # has to flicker does so in the same out-of-the-way places instead of all over the picture.
    weight = np.max([p["weight"] for p in plans], axis=0)
    quiet_area = weight < .5

    if a.style == "pixel":
        # Second value = brightest allowed dark tone. Readers threshold locally, so a big mid-dark fill
        # touching a black outline can flip to "light"; deepening it is the cure.
        ladder = [(a.spend, DARK_MAX), (a.spend, .24), (a.spend, .2), (a.spend / 2, .165), (0.0, .13)]
    else:
        ladder = [(a.spend, a.dot), (a.spend / 2, a.dot + .04), (0.0, a.dot + .08)]
    ppm = max(4, round((a.px or (720 if moving else 1200)) / (n + 2 * QUIET)))
    fps = a.fps or (a.source_fps if len(files) > 1 and a.source_fps else MOTIONS[a.motion][1] if a.motion else 5)
    if moving and fps > 12:
        notes.append(f"{fps:.0f} fps slowed to 12: each frame has to stay up long enough for a camera to catch it")
        fps = 12
    durations = [max(80, int(round(100 / fps)) * 10)] * len(frames)
    if a.motion == "draw" and moving:
        durations[-1] = 1600

    best = None
    for spend, tune in ladder:
        shots, first = [], None
        for i, pl in enumerate(plans):
            t = pl["target"].copy()
            if a.motion == "boil" and moving:
                # Only the pen line wobbles, so every frame can be the very same symbol. Then a camera
                # that catches two frames at once still reads it.
                t = np.mean([p["target"] for p in plans], axis=0) > .5
                r = first or Q.solve(a.data, v, a.ecc, view(t, -a.k), view(weight, -a.k), a.carrier, spend, a.mask)
            elif a.motion == "twinkle":
                t[quiet_area] = np.random.default_rng([a.seed, i]).random(quiet_area.sum()) < .3
            elif first is not None:
                t[quiet_area] = view(first.modules, a.k)[quiet_area]     # keep the background still
            if not (a.motion == "boil" and moving):
                r = Q.solve(a.data, v, a.ecc, view(t, -a.k), view(weight, -a.k), a.carrier, spend, a.mask if first is None else first.mask)
            first = first or r
            svg, info = draw_symbol(a, r, pl, ink, bg, noise, tune)
            shots.append(dict(r=r, svg=svg, info=info, img=raster(svg, ppm * (n + 2 * QUIET)).convert("RGB")))
        blob_ = None
        if moving:
            # Judge the frames that come back out of the finished file, not the ones that went in.
            blob_ = encode([s["img"] for s in shots], durations, out.suffix.lower())
            seen_imgs = decode_frames(io.BytesIO(blob_))
        else:
            seen_imgs = [shots[0]["img"]]
        tests = []
        for im in seen_imgs:
            # Re-read the picture the way a scanner does, from module centres only.
            seen = sample_centres(im, n, .15) > .5
            errs, _ = Q.read_errors(view(seen, -a.k), v, a.ecc)
            res = verify.scan(np.array(im)[:, :, ::-1], n + 2 * QUIET, first.text, quick=moving)
            ok = all(e is not None for e, _ in errs)
            clean = (res.get("zxing") or res["opencv"])["clean"]
            tests.append(dict(errs=errs, res=res, valid=ok and clean, score=verify.score(res) if ok and clean else 0))
        score = min(t["score"] for t in tests)
        if best is None or score > best["score"]:
            best = dict(score=score, shots=shots, tests=tests, spend=spend, tune=tune, blob=blob_, seen=seen_imgs)
        if best["score"] >= .75:
            break

    if best["score"] < .75 and a.style == "doodle" and zone is not None and zone.any():
        a.small_icons = True        # big solid shapes are the first thing to give up
        return make(a)

    out.parent.mkdir(parents=True, exist_ok=True)
    poster = best["shots"][-1 if a.motion == "draw" else 0]
    paths = [out.with_suffix(".png"), out.with_suffix(".svg")]
    poster["img"].save(paths[0])
    paths[1].write_text(poster["svg"])
    if moving:
        out.write_bytes(best["blob"])
        paths.insert(0, out)

    if best["spend"] != a.spend:
        notes.append(f"--spend was cut from {a.spend} to {best['spend']} to keep it scannable")
    if best["tune"] != ladder[0][1]:
        notes.append("dark colours were deepened to keep it scannable" if a.style == "pixel" else "marks were thickened to keep it scannable")
    if a.small_icons:
        notes.append("large icons were left out to keep it scannable; try another --seed for a layout that keeps them")
    match = []
    for s, p in zip(best["shots"], plans):
        strong = (view(s["r"].kind, a.k) == 0) & (p["weight"] >= 1.0)
        if strong.any():
            match.append((view(s["r"].modules, a.k) == p["target"])[strong].mean())
    tests, text = best["tests"], first.text
    valid = all(t["valid"] for t in tests)
    errs = [max(((t["errs"][b][0] if t["errs"][b][0] is not None else 999) for t in tests)) for b in range(len(tests[0]["errs"]))]
    rep = {
        "valid": bool(valid),
        "decodes_to": text if len(text) < 200 else text[:80] + f"... ({len(text)} chars)",
        "symbol": f"version {v} ({n}x{n}), ECC {a.ecc}, mask {first.mask}, carrier {a.carrier}",
        "art_match": f"{min(match):.1%} of art modules" if match else "n/a",
        "error_budget_used": [f"{'uncorrectable' if e == 999 else e}/{c}" for e, (_, c) in zip(errs, tests[0]["errs"])],
        **poster["info"],
    }
    if moving:
        rep["animation"] = {
            "frames": f"{len(tests)} at {1000 / durations[0]:.1f} fps, {sum(durations) / 1000:.1f}s loop",
            "frames_that_decode": f"{sum(t['valid'] for t in tests)}/{len(tests)}",
            "caught_mid_change": verify.between(best["seen"], n + 2 * QUIET, text),
            "file_size": f"{len(best['blob']) / 1024:.0f} KB",
        }
    names = tests[0]["res"]
    rep["scan_tests" + (" (worst frame)" if moving else "")] = {}
    for d in names:
        w = min((t["res"][d] for t in tests), key=lambda x: sum(x.values()))
        rep[list(rep)[-1]][d] = f"{sum(w.values())}/{len(w)}" + ("" if all(w.values()) else "  failed: " + ", ".join(k for k, o in w.items() if not o))
    rep["files"] = [str(p) for p in paths]
    if notes:
        rep["notes"] = notes
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    if not valid:
        print("NOT VALID: do not deliver this image.", file=sys.stderr)
        return 1
    if best["score"] < .7:
        print("FRAGILE: decodes, but fails several camera conditions. See 'If it scans badly' in SKILL.md.", file=sys.stderr)
        return 2
    return 0


def guide(a):
    """Map of a symbol: hatched = reserved squares, dots = module centres (what scanners read)."""
    n = Q.size_of(a.version)
    _, _, kind = Q.function_patterns(a.version)
    kind = view(kind, (a.rotate // 90) % 4)
    s = "".join(f'<rect x="{x}" y="{y}" width="1" height="1" fill="{ {1: "#f2a9a0", 2: "#cfe0f7", 3: "#f7dfa6", 4: "#cfe0f7"}[kind[y, x]]}"/>'
                for y in range(n) for x in range(n) if kind[y, x])
    s += "".join(f'<circle cx="{x + .5}" cy="{y + .5}" r=".12" fill="#999"/>' for y in range(n) for x in range(n))
    for i in range(0, n + 1, 5):
        s += f'<path d="M{i} 0V{n}M0 {i}H{n}" stroke="#bbb" stroke-width=".05"/>'
        s += f'<text x="{i}" y="-1" font-size="1.6" text-anchor="middle" fill="#333">{i}</text><text x="-1" y="{i + .5}" font-size="1.6" text-anchor="end" fill="#333">{i}</text>'
    raster(wrap(n, (255, 255, 255), s), (n + 8) * 22).convert("RGB").save(a.out)
    runs = []
    for y in range(n):
        xs = [x for x in range(n) if kind[y, x] != 1]
        runs.append((xs[0], xs[-1] + 1))
    print(f"version {a.version}: {n}x{n} modules. SVG viewBox: 0 0 {n} {n}")
    y = 0
    while y < n:
        e = y
        while e < n and runs[e] == runs[y]:
            e += 1
        print(f"  rows {y}-{e - 1}: drawable x {runs[y][0]}..{runs[y][1]}")
        y = e
    print(f"  saved {a.out} (red = finder squares, never draw there; yellow = alignment; blue = timing/format)")
    return 0


def check(a):
    src = Image.open(a.image)
    total, ok_all, rows = getattr(src, "n_frames", 1), True, []
    for i, fr in enumerate(ImageSequence.Iterator(src)):
        im = (ImageOps.exif_transpose(fr) if total == 1 else fr).convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
        arr = np.array(im)[:, :, ::-1].copy()
        got = {k: f(arr) for k, f in verify.decoders().items()}
        same = lambda t: Q.compact_url(t) == Q.compact_url(a.expect)     # HTTPS://A.COM and https://a.com are one link
        ok = {k: any(map(same, g)) if a.expect else any(g) for k, g in got.items()}
        ok_all &= any(ok.values())
        rows.append({"decoded": got, "ok": ok})
    if total == 1:
        print(json.dumps(rows[0], indent=2, ensure_ascii=False))
    else:
        texts = sorted({t for r in rows for g in r["decoded"].values() for t in g if t})
        print(json.dumps({"frames": total, "frames_that_decode": sum(any(r["ok"].values()) for r in rows),
                          "different_texts": texts,
                          "bad_frames": [i for i, r in enumerate(rows) if not any(r["ok"].values())]}, indent=2, ensure_ascii=False))
        ok_all &= len(texts) == 1
    return 0 if ok_all else 1


def main():
    pt = lambda k: lambda s: tuple(k(x) for x in s.split(","))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--data", required=True, help="URL or text to encode")
    m.add_argument("--text", help="words to hand-letter inside the code (instead of --art)")
    m.add_argument("--art", nargs="+", dest="art_list", help=".txt pixel grid, .svg, .png, .jpg or animated .gif; several files = animation frames")
    m.add_argument("--style", choices=["pixel", "doodle"])
    m.add_argument("-o", "--out", default="qr.png", help="writes .png and .svg; .gif, .webp or .apng for animations")
    m.add_argument("--version", type=int, choices=range(1, 41), metavar="1-40", help="symbol size (default: automatic)")
    m.add_argument("--ecc", choices=list("LMQH"), default="L", help="L leaves the most room for art")
    m.add_argument("--carrier", choices=["padding", "fragment"], default="padding", help="where art bits hide (see SKILL.md)")
    m.add_argument("--compact", action="store_true", help="store https://domain in capitals, which takes a third less room")
    m.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="move the finder-free corner; art stays upright")
    m.add_argument("--ink", default="#111111")
    m.add_argument("--paper", default="#ffffff")
    m.add_argument("--noise", help="colour of modules that are not art (default: ink)")
    m.add_argument("--spend", type=float, help="0-1 share of error correction given to the art (default 0; rarely worth raising)")
    m.add_argument("--mask", type=int, choices=range(8))
    m.add_argument("--px", type=int, help="approximate width in pixels (default 1200, animations 720)")
    m.add_argument("--seed", type=int, default=1, help="varies the hand-drawn wobble")
    g = m.add_argument_group("animation")
    g.add_argument("--motion", choices=list(MOTIONS), help="animate a single drawing")
    g.add_argument("--frames", type=int, help="number of frames")
    g.add_argument("--fps", type=float, help="max 12, so cameras can catch a whole frame")
    g.add_argument("--amount", type=float, default=1.0, help="strength of boil, bounce or sway")
    g = m.add_argument_group("pixel")
    g.add_argument("--at", type=pt(int), help="x,y module for the art's top-left (default: centred)")
    g.add_argument("--scale", type=int, default=1, help="modules per art pixel")
    g.add_argument("--art-width", type=int, help="resample an image to this many modules")
    g.add_argument("--dither", action="store_true", help="for photos")
    g.add_argument("--threshold", type=float, default=.55, help="luma below this counts as dark")
    g.add_argument("--module", choices=["square", "round", "dot"], default="square", help="shape of non-art modules")
    g.add_argument("--light-min", type=float, default=LIGHT_MIN, help="lower = richer colours, fewer readers (0.76 still passes zxing)")
    g = m.add_argument_group("doodle")
    g.add_argument("--place", type=pt(float), help="x,y,width in modules (default: fills the symbol)")
    g.add_argument("--marks", choices=["scribble", "dots", "mixed", "hearts", "stars", "flowers", "icons"], help="default scribble, or icons with --text")
    g.add_argument("--icons", help="comma-separated subset for --marks icons: " + ", ".join(icons.NAMES))
    g.add_argument("--text-size", type=float, choices=[1, 1.5, 2, 2.5, 3], help="lettering scale (default: largest that fits)")
    g.add_argument("--mark-path", help="custom SVG path data within -1..1, solid at the centre")
    g.add_argument("--finders", choices=["sketch", "square", "round"], default="sketch")
    g.add_argument("--dot", type=float, default=.3, help="mark radius in modules")
    g.add_argument("--soft-dark", type=float, default=.5, help=argparse.SUPPRESS)
    g.add_argument("--soft-light", type=float, default=.64, help=argparse.SUPPRESS)
    g.add_argument("--ink-only", action="store_true", help="photo/scan of line art: drop the paper, recolour the ink")
    g = sub.add_parser("guide")
    g.add_argument("--version", type=int, required=True)
    g.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0)
    g.add_argument("-o", "--out", default="guide.png")
    c = sub.add_parser("check")
    c.add_argument("image")
    c.add_argument("--expect")
    a = p.parse_args()
    a.small_icons = False
    try:
        return {"make": make, "guide": guide, "check": check}[a.cmd](a)
    except ValueError as e:
        raise SystemExit(f"error: {e}")


if __name__ == "__main__":
    sys.exit(main())
