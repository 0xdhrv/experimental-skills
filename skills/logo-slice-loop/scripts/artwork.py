"""Turn whatever the user has (vector, bitmap, PDF, app icon, text, photo) into what the renderer needs."""
import shutil, subprocess, sys, tempfile
from pathlib import Path

VERSION = 1  # raise when the output of this file changes, so cached artwork is rebuilt
VECTOR = {".svg", ".svgz", ".pdf", ".ai", ".eps"}
SPAN = 8 / 3  # the map covers -4/3..4/3; the slab is 2 wide


class ArtError(Exception):
    pass


def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def lin(c):
    return [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c]


def lum(c):
    return sum(a * b for a, b in zip(lin(c), (.2126, .7152, .0722)))


def contrast(a, b):
    a, b = lum(a), lum(b)
    return (max(a, b) + .05) / (min(a, b) + .05)


# ---- reading files -----------------------------------------------------------------------------
def _svg(path, px, out):
    def cairo():
        import cairosvg
        w, h = 1, 1
        try:
            from xml.etree import ElementTree
            box = ElementTree.parse(path).getroot().get("viewBox", "").replace(",", " ").split()
            w, h = float(box[2]), float(box[3])
        except Exception:
            pass
        k = px / max(w, h)
        cairosvg.svg2png(url=path, write_to=out, output_width=round(w * k), output_height=round(h * k))

    def run(*a):
        subprocess.run(a, check=True, capture_output=True)
    tried = []
    for name, fn in (("rsvg-convert", lambda: run("rsvg-convert", "-w", str(px), "-h", str(px), "--keep-aspect-ratio", path, "-o", out)),
                     ("cairosvg", cairo),
                     ("inkscape", lambda: run("inkscape", path, "-w", str(px), "-o", out)),
                     ("magick", lambda: run("magick", "-background", "none", "-density", "1200", path, "-resize", f"{px}x{px}", out))):
        if name != "cairosvg" and not shutil.which(name):
            continue
        try:
            fn()
            return
        except (ImportError, OSError, subprocess.CalledProcessError, ValueError) as e:
            tried.append(f"{name}: {(getattr(e, 'stderr', b'') or str(e).encode()).decode(errors='replace').strip()[:160]}")
    raise ArtError("could not draw the SVG. Install librsvg (rsvg-convert) or `pip install cairosvg`, or give a large PNG." + "".join("\n  " + t for t in tried))


def open_image(path, px):
    """RGBA image, longest side about px for vector files."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    ext = Path(path).suffix.lower()
    if ext not in VECTOR:
        try:
            im = Image.open(path)
            if ext in (".ico", ".icns") and getattr(im, "size", None):
                im.load()
            else:
                im.seek(0)
            from PIL import ImageOps
            return ImageOps.exif_transpose(im).convert("RGBA")
        except Exception as e:
            hint = " HEIC needs `pip install pillow-heif`, or export it as JPG." if ext in (".heic", ".heif") else ""
            raise ArtError(f"cannot read {Path(path).name}: {e}.{hint}")
    with tempfile.TemporaryDirectory() as d:
        out = str(Path(d) / "a.png")
        if ext in (".svg", ".svgz"):
            _svg(path, px, out)
        elif ext in (".pdf", ".ai"):
            if not shutil.which("pdftocairo"):
                raise ArtError(f"{ext} files need poppler (pdftocairo). Install it, or export an SVG or PNG.")
            r = subprocess.run(["pdftocairo", "-png", "-transp", "-singlefile", "-f", "1", "-scale-to", str(px), path, out[:-4]], capture_output=True, text=True)
            if r.returncode or not Path(out).exists():
                raise ArtError(f"cannot read {Path(path).name}: {r.stderr.strip()[:200]}")
        else:
            if not shutil.which("gs"):
                raise ArtError("EPS files need Ghostscript (gs). Install it, or export an SVG or PNG.")
            r = subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dEPSCrop", "-sDEVICE=pngalpha", "-r600", f"-sOutputFile={out}", path], capture_output=True, text=True)
            if r.returncode or not Path(out).exists():
                raise ArtError(f"cannot read {Path(path).name}: {(r.stderr or r.stdout).strip()[:200]}")
        im = Image.open(out).convert("RGBA")
        im.load()
        return im


# ---- text and emoji ----------------------------------------------------------------------------
def _font_file(name, weight):
    if name and Path(name).suffix.lower() in (".ttf", ".otf", ".ttc") and Path(name).is_file():
        return name
    if shutil.which("fc-match"):
        r = subprocess.run(["fc-match", "-f", "%{file}|%{family}", f"{name or 'sans-serif'}:weight={weight}"], capture_output=True, text=True).stdout
        f, _, fam = r.partition("|")
        if name and name.lower() not in fam.lower():
            raise ArtError(f"font '{name}' is not installed (closest is {fam}). Give the path of a .ttf or .otf file, or an installed family name.")
        return f
    for f in ("/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(f).is_file() and not name:
            return f
    raise ArtError("give logo.font the path of a .ttf or .otf file")


def _is_emoji(t):
    return any(ord(c) >= 0x1F000 or 0x2600 <= ord(c) <= 0x27BF or ord(c) in (0x2B50, 0x2B55) for c in t)


def text_image(text, font, color):
    from PIL import Image, ImageDraw, ImageFont
    if _is_emoji(text):
        cand = [f for f in ("/System/Library/Fonts/Apple Color Emoji.ttc",) if Path(f).is_file()]
        if shutil.which("fc-list"):
            cand += [l.split(":")[0] for l in subprocess.run(["fc-list"], capture_output=True, text=True).stdout.splitlines() if "emoji" in l.lower()]
        for f in cand:
            for size in (160, 109, 136, 128):
                try:
                    ft = ImageFont.truetype(f, size)
                    im = Image.new("RGBA", (size * 2 * max(1, len(text)), size * 2))
                    ImageDraw.Draw(im).text((size // 2, size // 4), text, font=ft, embedded_color=True)
                    if im.getbbox():
                        im = im.crop(im.getbbox())
                        return im.resize((im.width * 8, im.height * 8), Image.BICUBIC)
                except OSError:
                    continue
        raise ArtError("no colour emoji font found. Use an SVG of the emoji instead.")
    path = _font_file(font, "bold")
    ft = ImageFont.truetype(path, 700)
    try:  # variable fonts open at Regular; a relief needs weight
        axes = ft.get_variation_axes()
        ft.set_variation_by_axes([min(a["maximum"], max(a["minimum"], 750)) if a["name"] in (b"Weight", "Weight") else a["default"] for a in axes])
    except (OSError, AttributeError):
        pass
    im = Image.new("L", (1, 1))
    box = ImageDraw.Draw(im).multiline_textbbox((0, 0), text, font=ft, align="center", spacing=60)
    im = Image.new("L", (int(box[2] - box[0]) + 80, int(box[3] - box[1]) + 80))
    ImageDraw.Draw(im).multiline_text((40 - box[0], 40 - box[1]), text, font=ft, fill=255, align="center", spacing=60)
    if not im.getbbox():
        raise ArtError("the text has no visible letters in this font")
    out = Image.new("RGB", im.size, tuple(round(v * 255) for v in rgb(color)))
    out.putalpha(im)
    return out


# ---- removing a flat or softly graded background -------------------------------------------------
def _region_from(seed, rgb_, mask, step=.045, reach=.42):
    """Pixels joined to `seed` through gentle colour change only. Follows gradients and JPEG noise, stops at edges."""
    import numpy as np
    from scipy.ndimage import gaussian_filter, label, morphological_gradient
    s = np.stack([gaussian_filter(rgb_[..., c], .8) for c in range(3)], -1)
    edge = np.max([morphological_gradient(s[..., c], size=(3, 3)) for c in range(3)], 0)
    calm = (edge < step) & mask
    lab, _ = label(calm)
    ids, cnt = np.unique(lab[seed & calm], return_counts=True)
    ids = ids[(ids > 0) & (cnt > max(3, .02 * seed.sum()))]
    if not len(ids):
        return np.zeros_like(mask), None
    reg = np.isin(lab, ids)
    base = np.median(rgb_[reg], 0)
    return reg, base


def cut_out(img, holes=True):
    """Alpha for art on a plain or graded background; None when there is no such background."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt as edt
    k = 1600 / max(img.size)
    work = img.convert("RGB")
    if k < 1 or k > 1.5:
        work = work.resize([max(1, round(v * k)) for v in work.size], Image.LANCZOS)
    a = np.asarray(work).astype(np.float32) / 255
    h, w = a.shape[:2]
    rim = np.zeros((h, w), bool)
    b = max(2, min(h, w) // 200)
    rim[:b] = rim[-b:] = True
    rim[:, :b] = rim[:, -b:] = True
    bg, base = _region_from(rim, a, np.ones((h, w), bool))
    if base is None or (bg & rim).sum() / rim.sum() < .85 or bg.mean() > .995:
        return None
    # a designed background is one colour or an even gradient; a sky or a wall in a photo is not
    y, x = np.mgrid[-1:1:h * 1j, -1:1:w * 1j].astype(np.float32)
    terms = np.stack([np.ones_like(x), x, y, x * y, x * x, y * y], -1)
    pick = np.flatnonzero(bg)[:: max(1, bg.sum() // 60000)]
    fit_, *_ = np.linalg.lstsq(terms.reshape(-1, 6)[pick], a.reshape(-1, 3)[pick], rcond=None)
    even = terms @ fit_
    if np.abs(a - even)[bg].mean() > .02:
        return None
    if holes:  # counters of letters and rings: enclosed areas that continue the background
        bg |= np.abs(a - even).max(-1) < .06
    idx = edt(~bg, return_distances=False, return_indices=True)
    near = a[idx[0], idx[1]]  # background colour next to each pixel
    dist = np.linalg.norm(a - near, axis=-1)
    core = edt(~bg) > 2.5
    if not core.any():
        core = ~bg
    d, ci = edt(~core, return_indices=True)
    full = np.linalg.norm(a[ci[0], ci[1]] - near, axis=-1)
    alpha = np.where(core, 1, np.clip(dist / np.maximum(np.where(d < 7, full, .5), .12), 0, 1))
    alpha[bg] = 0
    from scipy.ndimage import label
    lab, n = label(alpha > .5)  # drop specks
    if n > 1:
        size = np.bincount(lab.ravel())
        alpha[np.isin(lab, np.nonzero(size < max(12, size[1:].max() * .0004))[0]) & (lab > 0)] = 0
    out = np.dstack([a[ci[0], ci[1]] * (~core)[..., None] + a * core[..., None], alpha])
    return Image.fromarray((np.clip(out, 0, 1) * 255).round().astype(np.uint8), "RGBA")


def split_tile(img):
    """An app icon is art on a rounded tile. Return (art without the tile, tile colour), or None."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_erosion, binary_fill_holes
    box = img.getchannel("A").point(lambda v: 255 if v > 127 else 0).getbbox()
    if not box:
        return None
    im = img.crop(box)
    w, h = im.size
    if not .85 < w / h < 1.18:
        return None
    im = im.resize([max(1, round(v * 1200 / max(w, h))) for v in (w, h)], Image.LANCZOS)
    a = np.asarray(im).astype(np.float32) / 255
    m = a[..., 3] > .5
    if m.mean() < .76 or binary_fill_holes(m).sum() - m.sum() > .002 * m.size:
        return None
    mid = m[m.shape[0] // 2 - 200:m.shape[0] // 2 + 200], m[:, m.shape[1] // 2 - 200:m.shape[1] // 2 + 200]
    if min(mid[0][:, [6, -7]].mean(), mid[1][[6, -7]].mean()) < .95:  # straight sides: a tile, not a disc or badge
        return None
    inner = binary_erosion(m, iterations=10, border_value=0)
    ring = inner & ~binary_erosion(inner, iterations=14, border_value=0)
    reg, base = _region_from(ring, a[..., :3], inner)
    if base is None or (reg & ring).sum() / ring.sum() < .8 or not .25 < reg.sum() / inner.sum() < .97:
        return None
    rgb_ = a[..., :3].copy()
    from scipy.ndimage import distance_transform_edt as edt
    i = edt(~inner, return_distances=False, return_indices=True)  # carry the tile colour past its rounded edge
    rgb_ = rgb_[i[0], i[1]]
    pad = 40
    rgb_ = np.pad(rgb_, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    art = cut_out(Image.fromarray((rgb_ * 255).round().astype(np.uint8), "RGB"))
    if art is None:
        return None
    full = Image.new("RGBA", art.size)
    full.paste(art, (0, 0))
    return full, [float(v) for v in base]


# ---- loading with all the above ------------------------------------------------------------------
def load_shape(path, notes, cutout="auto", holes=True, px=3000, what="logo"):
    """RGBA with a real transparent background."""
    img = open_image(path, px)
    lo = img.getchannel("A").getextrema()[0]
    if cutout is True or (cutout == "auto" and lo > 200):
        flat = img.convert("RGB")
        got = cut_out(flat, holes)
        if got is None:
            raise ArtError(f"the {what} has a busy background, so its shape cannot be found. Use a version on a plain or transparent background"
                           + (", or set logo.mode to picture to print the whole image on the slab." if what == "logo" else "."))
        notes.append(f"note: removed the plain background from the {what}")
        return got
    if lo > 200:
        raise ArtError(f"the {what} has no transparency and cutout is off")
    return img


def fit(img, frac, n, trim, notes=None):
    """Centre the art in an n x n transparent square, longest side = frac * n."""
    from PIL import Image
    if trim:
        box = img.getchannel("A").point(lambda v: 255 if v > 127 else 0).getbbox()
        if not box:
            raise ArtError("the art has no opaque pixels")
        img = img.crop(box)
    k = frac * n / max(img.size)
    size = [max(1, round(s * k)) for s in img.size]
    if k > 3.2 and notes is not None:
        notes.append(f"warning: the logo is only {max(img.size)} px, so edges will be soft. An SVG or a larger image is better.")
    # premultiply, so resizing never pulls in the colour of transparent pixels
    img = img.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")
    sq = Image.new("RGBA", (n, n))
    sq.paste(img, ((n - size[0]) // 2, (n - size[1]) // 2))
    return sq


def sdf_of(mask):
    from scipy.ndimage import distance_transform_edt as edt
    return edt(mask) - edt(~mask)


def accent_of(px):
    """The most common strongly coloured value, else the average."""
    import numpy as np
    px = px[:: max(1, len(px) // 40000)]
    sat = px.max(1) - px.min(1)
    if (sat > .25).mean() > .05:
        p = px[sat > .25]
        q = (p * 7.99).astype(int)
        v, c = np.unique(q, axis=0, return_counts=True)
        return p[(q == v[c.argmax()]).all(1)].mean(0)
    return px.mean(0)


def build(cfg, folder, n, slab_guess):
    """Write logo.bin (int16 distance, then 8-bit sRGB) and blade.bin. Return colours, notes and flags."""
    import numpy as np
    from scipy.ndimage import distance_transform_edt as edt
    L, notes, tile = cfg["logo"], [], None
    picture = L["mode"] == "picture"
    if picture:
        from PIL import Image
        im = open_image(L["file"], 2400)
        under = Image.new("RGBA", im.size, tuple(round(v * 255) for v in rgb(slab_guess)) + (255,))
        im = Image.alpha_composite(under, im).convert("RGB")
        side, m = min(im.size), int(n / SPAN * 2)
        im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2)).resize((m, m), Image.LANCZOS)
        o = (n - m) // 2
        small = np.pad(np.asarray(im)[::-1].astype(np.float32) / 255, ((o, n - m - o), (o, n - m - o), (0, 0)), mode="edge")
        sd, m2 = np.full((n, n), 1.0, np.float32), np.ones((n, n), bool)
        if side < 700:
            notes.append(f"warning: the picture is only {side} px on its short side and will look soft")
    else:
        if L["text"]:
            c = L["color"]
            if not c:
                c = "#F5F5F3" if lum(rgb(slab_guess)) < .25 else "#17171A"
            raw = text_image(L["text"], L["font"], c)
        else:
            raw = load_shape(L["file"], notes, L["cutout"], L["holes"])
            got = split_tile(raw) if L["tile"] != "keep" else None
            if L["tile"] == "remove" and not got:
                raise ArtError("logo.tile is remove, but no plain rounded tile was found behind the art")
            if got:
                raw, tile = got
                notes.append("note: this is an app icon, so the slab became its tile and only the art inside is raised. Set logo.tile to keep for the whole icon.")
        img = fit(raw, L["size"] * 2 / SPAN, n * 2, L["trim"], notes)
        a = np.asarray(img)[::-1].astype(np.float32) / 255
        mask = a[..., 3] > .5
        if not mask.any():
            raise ArtError("the logo is too faint: nothing is more than half opaque")
        ys, xs = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
        if mask.sum() > .97 * (np.ptp(ys) + 1) * (np.ptp(xs) + 1):
            notes.append("warning: the logo fills its whole box, so it will be a plain slab. If it has its own background, use a version without it.")
        half = np.hypot((np.nonzero(mask)[0] - n) * SPAN / 2 / n, (np.nonzero(mask)[1] - n) * SPAN / 2 / n).max()
        if half > 1.12:
            notes.append("warning: the logo reaches past the slab's rounded corners. Lower logo.size.")
        inside = edt(mask)
        thick = 2 * np.percentile(inside[mask], 98) * SPAN / (2 * n)
        if thick < .035:
            notes.append("warning: the strokes are very thin and may vanish while the blocks are large. Raise logo.size.")
        sd = sdf_of(mask).reshape(n, 2, n, 2).mean((1, 3)) * SPAN / (2 * n)
        small, m2 = a[::2, ::2, :3], mask[::2, ::2]
        if L["color"]:
            small = np.broadcast_to(np.array(rgb(L["color"]), np.float32), small.shape).copy()
        else:  # spread the inside colours outwards so edges never pick up the background
            ins = edt(m2) > 1.5
            ins = ins if ins.any() else m2
            i = edt(~ins, return_distances=False, return_indices=True)
            small = small[i[0], i[1]]
    with open(folder / "logo.bin", "wb") as f:
        (np.clip(sd, -1.9, 1.9) * 16384).round().astype("<i2").tofile(f)
        (np.clip(small, 0, 1) * 255).round().astype(np.uint8).tofile(f)
    px = small[m2]
    accent = [float(v) for v in accent_of(px)]
    mean = [float(v) for v in px.mean(0)]

    shape = cfg["blade"]["shape"]
    if shape != "bar":
        if shape == "logo":
            if picture:
                raise ArtError("blade.shape logo needs a logo, not a picture")
            b = raw
        else:
            b = load_shape(shape, notes, px=1024, what="blade")
        box = b.getchannel("A").getbbox()
        if box and box[2] - box[0] > 1.25 * (box[3] - box[1]):  # wide art: turn it so its long side leads
            b = b.rotate(90, expand=True)
        m = np.asarray(fit(b, 1 / 1.4, 1024, True))[..., 3] > 127
        # long axis of the blade is the texture's x; the art's "up" points away from the cut
        sb = sdf_of(m[::-1].T[::-1].copy()).reshape(128, 8, 128, 8).mean((1, 3)) / 1024 * 2.8
        sb.astype("<f4").tofile(folder / "blade.bin")
    return dict(accent=accent, mean=mean, tile=tile, notes=notes, picture=picture, blade_texture=shape != "bar")
