#!/usr/bin/env python3
"""doodleqr - QR codes that are pixel art or freehand doodles, and still decode.

  doodleqr.py guide --version 5 -o guide.png
  doodleqr.py make  --data https://example.com --art cat.txt --style pixel  -o out.png
  doodleqr.py make  --data https://example.com --art ink.svg --style doodle -o out.png
  doodleqr.py check out.png --expect https://example.com
"""
import argparse
import base64
import io
import json
import math
import random
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import cv2  # noqa: F401
    import numpy as np
    import resvg_py  # noqa: F401
    import zxingcpp  # noqa: F401
    from PIL import Image, ImageFilter, ImageOps
except ImportError as e:
    sys.exit(f"missing package ({e.name}). Run: pip install -r {Path(__file__).parent / 'requirements.txt'}")

import qrcore as Q
import verify

DARK_MAX = 0.42    # a dark module must be at most this bright
LIGHT_MIN = 0.88   # tinted light modules below this make zbar-type readers fail (measured, not guessed)
PAPER_MIN = 0.72
MIDDLE = 0.57      # threshold used when reading a finished picture back
QUIET = 4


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

def load_grid(path):
    """Text pixel art. '#'=ink  '.'=paper  ' ' or '?'=don't care; other letters via 'r: #e4572e' header lines."""
    pal, rows = {"#": None, ".": "paper"}, []
    for line in Path(path).read_text().splitlines():
        m = re.fullmatch(r"(\S):\s*(#[0-9a-fA-F]{3,6})\s*", line)
        if m and not rows:
            pal[m[1]] = rgb(m[2])
        elif line.strip() or rows:
            rows.append(line.rstrip("\n"))
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        raise SystemExit(f"{path}: no pixel rows found")
    w = max(map(len, rows))
    unknown = {c for r in rows for c in r} - set(pal) - {" ", "?"}
    if unknown:
        raise SystemExit(f"{path}: no colour given for {sorted(unknown)}; add header lines like 'r: #e4572e'")
    return [[pal[c] if c not in " ?" else "any" for c in r.ljust(w)] for r in rows]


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
    if a.art.lower().endswith(".txt"):
        cells = load_grid(a.art)
        if a.scale > 1:
            cells = [[c for c in r for _ in range(a.scale)] for r in cells for _ in range(a.scale)]
        return cells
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


def pixel_plan(a, version, cells, fg, bg):
    n = Q.size_of(version)
    h, w = len(cells), max(map(len, cells))
    x0, y0 = a.at or ((n - w) // 2, (n - h) // 2)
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


def chains(cells, rng, longest):
    """Group neighbouring dark modules into short strokes. Moves only between adjacent centres, so no
    stroke ever crosses a module that has to stay light."""
    left, out = set(cells), []
    while left:
        p = min(left, key=lambda q: (sum((q[0] + a, q[1] + b) in left for a in (-1, 0, 1) for b in (-1, 0, 1)), q))
        left.discard(p)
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


def doodle_base(a, version, ink, bg, rng):
    n = Q.size_of(version)
    _, _, kind = Q.function_patterns(version)
    kind = view(kind, a.k)
    body = art_svg(a, n)
    fd = ""
    for cy, cx in ((3.5, 3.5), (3.5, n - 3.5), (n - 3.5, 3.5), (n - 3.5, n - 3.5)):
        if kind[int(cy), int(cx)] == 1:
            fd += finder_svg(cx, cy, a.finders, ink, bg, rng)
    return n, kind, body, fd


def doodle_marks(a, frac, mods, kind, ink, bg, noise, dot, rng):
    n = len(mods)
    need = [(x, y) for y in range(n) for x in range(n) if mods[y, x] and frac[y, x] < .6 and kind[y, x] != 1]
    holes = [(x, y) for y in range(n) for x in range(n) if not mods[y, x] and frac[y, x] > .4 and kind[y, x] != 1]
    s = [f'<path d="{blob(x + .5, y + .5, dot * .95, rng, .08)}" fill="{hexa(bg)}"/>' for x, y in holes]
    singles = {"dots": ["dot"], "scribble": ["dot"], "mixed": ["dot", "dot", "heart", "star", "flower"]}.get(a.marks, [a.marks.rstrip("s")])
    longest = {"scribble": 6, "mixed": 5}.get(a.marks, 1)
    if a.mark_path:
        longest = 1
    j = .05
    for path in chains(need, rng, longest):
        pts = [(x + .5 + rng.uniform(-j, j), y + .5 + rng.uniform(-j, j)) for x, y in path]
        if len(pts) > 1:
            s.append(f'<path d="{smooth(pts)}" fill="none" stroke="{hexa(noise)}" stroke-width="{dot * 2.1:.3f}" stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            s.append(mark_svg(*pts[0], rng.choice(singles), dot, noise, rng, a.mark_path))
    return "".join(s), len(need), len(holes)


def soft_repair(a, svg_of, body, mods, kind, bg, noise, dot, rng, sigma=.3):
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
            extra += f'<path d="{blob(x + .5, y + .5, r, rng, .06)}" fill="{hexa(noise if mods[y, x] else bg)}"/>'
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


def make(a):
    ink, bg = rgb(a.ink), rgb(a.paper)
    noise = rgb(a.noise) if a.noise else ink
    for nm, c in (("--ink", ink), ("--noise", noise)):
        if luma(c) > DARK_MAX:
            raise SystemExit(f"{nm} {hexa(c)} is too light to scan as dark (luma {luma(c):.2f}, max {DARK_MAX})")
    if luma(bg) < PAPER_MIN:
        raise SystemExit(f"--paper {hexa(bg)} is too dark (luma {luma(bg):.2f}, min {PAPER_MIN}); inverted codes fail on many phones")
    a.k = (a.rotate // 90) % 4
    if a.spend is None:
        a.spend = 0.0
    notes = []
    if luma(noise) > 0.3:
        notes.append(f"--noise {hexa(noise)} has luma {luma(noise):.2f}; above 0.30 zbar-type readers start to fail, so pick a deeper shade")

    if a.style == "pixel":
        cells = pixel_cells(a, bg)
        v = pick_version(a, lambda v: finder_overlap(pixel_plan(a, v, cells, ink, bg)[1], v, a.k))
        grid, art, target, weight, box = pixel_plan(a, v, cells, ink, bg)
        ov = finder_overlap(art, v, a.k)
        n = Q.size_of(v)
        if box[0] < 0 or box[1] < 0 or box[0] + box[2] > n or box[1] + box[3] > n:
            notes.append(f"art ({box[2]}x{box[3]}) is cropped by the {n}x{n} symbol")
    else:
        v = pick_version(a, lambda v: 0)
        n, kind, body, fd = doodle_base(a, v, ink, bg, random.Random(a.seed))
        plain = raster(wrap(n, bg, body), (n + 2 * QUIET) * 24)
        frac0 = sample_centres(plain, n, .2)
        whole = sample_centres(plain, n, .5)
        ov = int(((whole > .3) & (kind == 1)).sum())
        target = frac0 > .5
        inked = whole > .06
        weight = halo_weight(inked, .9, .35, 5)
        weight[enclosed(inked)] = 1.3
        weight[inked] = 1.2                              # a stray dot beside a stroke is the ugliest place for one
        weight[target] = 1.5                             # holes in strokes hurt most
        weight[(frac0 >= .4) & (frac0 <= .6)] = .5       # stroke edge crosses the centre: either value is a small touch-up
    if ov:
        notes.append(f"{ov} art modules sit under the corner finder squares and are hidden; move the art or use --rotate")

    if a.style == "pixel":
        # Second value = brightest allowed dark tone. Readers threshold locally, so a big mid-dark fill
        # touching a black outline can flip to "light"; deepening it is the cure.
        ladder = [(a.spend, DARK_MAX), (a.spend, .24), (a.spend, .2), (a.spend / 2, .165), (0.0, .13)]
    else:
        ladder = [(a.spend, a.dot), (a.spend / 2, a.dot + .04), (0.0, a.dot + .08)]
    best = None
    for spend, dot in ladder:
        r = Q.solve(a.data, v, a.ecc, view(target, -a.k), view(weight, -a.k), a.carrier, spend, a.mask)
        mods, kind = view(r.modules, a.k), view(r.kind, a.k)
        info = {}
        if a.style == "pixel":
            svg = pixel_svg(a, r, grid, mods, kind, ink, bg, noise, dot)
        else:
            rng = random.Random(a.seed)
            _, _, body, fd = doodle_base(a, v, ink, bg, rng)
            base = body + fd
            frac = sample_centres(raster(wrap(n, bg, base), (n + 2 * QUIET) * 24), n, .2)
            marks, nd, nh = doodle_marks(a, frac, mods, kind, ink, bg, noise, dot, rng)
            fix, nf = soft_repair(a, lambda b: wrap(n, bg, b), base + marks, mods, kind, bg, noise, dot, rng)
            svg = wrap(n, bg, base + marks + fix)
            info = {"added_marks": nd, "holes_in_art": nh, "blur_touchups": nf}
        ppm = max(4, round(a.px / (n + 2 * QUIET)))
        img = raster(svg, ppm * (n + 2 * QUIET)).convert("RGB")
        # Re-read the finished picture the way a scanner does, from module centres only.
        seen = sample_centres(img, n, .15) > .5
        errs, fmt_bad = Q.read_errors(view(seen, -a.k), v, a.ecc)
        res = verify.scan(np.array(img)[:, :, ::-1], n + 2 * QUIET, r.text)
        sc = verify.score(res)
        ok = all(e is not None for e, _ in errs)
        cand = dict(svg=svg, img=img, r=r, errs=errs, fmt=fmt_bad, res=res, score=sc if ok else 0, spend=spend, tune=dot, mods=mods, kind=kind, info=info)
        if best is None or cand["score"] > best["score"]:
            best = cand
        if best["score"] >= .75:
            break

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    best["img"].save(out.with_suffix(".png"))
    out.with_suffix(".svg").write_text(best["svg"])
    r, dm = best["r"], best["kind"] == 0
    strong = dm & (weight >= 1.0)
    rep = {
        "valid": bool(best["score"] > 0 and best["res"].get("zxing", best["res"]["opencv"])["clean"]),
        "decodes_to": r.text if len(r.text) < 200 else r.text[:80] + f"... ({len(r.text)} chars)",
        "symbol": f"version {v} ({n}x{n}), ECC {a.ecc}, mask {r.mask}, carrier {a.carrier}",
        "art_match": f"{(best['mods'] == target)[strong].mean():.1%} of art modules" if strong.any() else "n/a",
        "error_budget_used": [f"{'uncorrectable' if e is None else e}/{c}" for e, c in best["errs"]],
        **best["info"],
        "scan_tests": {d: f"{sum(x.values())}/{len(x)}" + ("" if all(x.values()) else "  failed: " + ", ".join(k for k, o in x.items() if not o))
                       for d, x in best["res"].items()},
        "files": [str(out.with_suffix(".png")), str(out.with_suffix(".svg"))],
    }
    if best["spend"] != a.spend:
        notes.append(f"--spend was cut from {a.spend} to {best['spend']} to keep it scannable")
    if best["tune"] != ladder[0][1]:
        notes.append("dark colours were deepened to keep it scannable" if a.style == "pixel" else "marks were thickened to keep it scannable")
    if notes:
        rep["notes"] = notes
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    if not rep["valid"]:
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
    im = ImageOps.exif_transpose(Image.open(a.image)).convert("RGBA")
    im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
    arr = np.array(im)[:, :, ::-1].copy()
    got = {k: f(arr) for k, f in verify.decoders().items()}
    ok = {k: a.expect in g for k, g in got.items()} if a.expect else {k: any(g) for k, g in got.items()}
    print(json.dumps({"decoded": got, "ok": ok}, indent=2, ensure_ascii=False))
    return 0 if any(ok.values()) else 1


def main():
    pt = lambda k: lambda s: tuple(k(x) for x in s.split(","))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--data", required=True, help="URL or text to encode")
    m.add_argument("--art", required=True, help=".txt pixel grid, .svg, .png or .jpg")
    m.add_argument("--style", choices=["pixel", "doodle"], required=True)
    m.add_argument("-o", "--out", default="qr.png", help="writes .png and .svg")
    m.add_argument("--version", type=int, choices=range(1, 41), metavar="1-40", help="symbol size (default: automatic)")
    m.add_argument("--ecc", choices=list("LMQH"), default="L", help="L leaves the most room for art")
    m.add_argument("--carrier", choices=["padding", "fragment"], default="padding", help="where art bits hide (see SKILL.md)")
    m.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="move the finder-free corner; art stays upright")
    m.add_argument("--ink", default="#111111")
    m.add_argument("--paper", default="#ffffff")
    m.add_argument("--noise", help="colour of modules that are not art (default: ink)")
    m.add_argument("--spend", type=float, help="0-1 share of error correction given to the art (default 0; rarely worth raising)")
    m.add_argument("--mask", type=int, choices=range(8))
    m.add_argument("--px", type=int, default=1200, help="approximate PNG width")
    m.add_argument("--seed", type=int, default=1, help="varies the hand-drawn wobble")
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
    g.add_argument("--marks", choices=["scribble", "dots", "mixed", "hearts", "stars", "flowers"], default="scribble")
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
    try:
        return {"make": make, "guide": guide, "check": check}[a.cmd](a)
    except ValueError as e:
        raise SystemExit(f"error: {e}")


if __name__ == "__main__":
    sys.exit(main())
