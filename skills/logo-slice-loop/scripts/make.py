#!/usr/bin/env python3
"""Logo slice loop: a glossy slab is sliced into ever finer blocks until a logo appears, then resets.

  make.py preview  config.json   contact sheet of the key moments, plus one full-size frame (seconds)
  make.py draft    config.json   small 15 fps video with sound, to judge the timing
  make.py render   config.json   the finished MP4 (resumes if interrupted)
  make.py sound    config.json   redo only the sound on the existing render
  make.py config                 print every setting with its default

Any setting can be overridden: --set blade.color=#00AAFF --set timing.speed=1.4
"""
import argparse, colorsys, copy, hashlib, json, os, platform, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "logo": {"file": None, "size": 0.61, "color": None, "trim": True, "relief": 0.075},
    "slab": {"color": "#1E1D1E", "corner": 0.54, "gloss": 1.0},
    "background": "auto",
    "blade": {"color": "auto", "shape": "bar", "scale": 1.0, "thickness": 0.026},
    "timing": {"speed": 1.0, "hold": 2.7, "loop": True, "duration": None},
    "grid": 128,
    "camera": {"tilt": 24, "sway": 1.0, "zoom": 1.0},
    "output": {"file": "logo-slice-loop.mp4", "width": 1080, "height": 1080, "fps": 30, "samples": 6, "crf": 16},
    "sound": {"enabled": True, "style": "foley", "mood": "bright", "volume": 1.0, "pitch": 1.0},
}


def die(msg):
    sys.exit("error: " + msg)


# ---- settings ----------------------------------------------------------------------------------
def merge(base, new, path=""):
    for k, v in new.items():
        if k not in base:
            die(f"unknown setting '{path}{k}'. Known here: {', '.join(base)}")
        if isinstance(base[k], dict):
            if not isinstance(v, dict):
                die(f"'{path}{k}' needs a group of settings, e.g. {json.dumps(base[k])}")
            merge(base[k], v, path + k + ".")
        else:
            base[k] = v
    return base


def load(path, sets):
    cfg = copy.deepcopy(DEFAULTS)
    root = Path.cwd()
    if path:
        root = Path(path).resolve().parent
        try:
            merge(cfg, json.loads(Path(path).read_text()))
        except json.JSONDecodeError as e:
            die(f"{path} is not valid JSON: {e}")
    for s in sets:
        k, _, v = s.partition("=")
        try:
            v = json.loads(v)
        except json.JSONDecodeError:
            pass
        d = v
        for part in reversed(k.split(".")):
            d = {part: d}
        merge(cfg, d)
    if not cfg["logo"]["file"]:
        die("set logo.file to an SVG or a PNG with transparency")
    for sect, key in (("logo", "file"), ("blade", "shape"), ("output", "file")):
        v = cfg[sect][key]
        if not (sect == "blade" and v == "bar"):
            cfg[sect][key] = str((root / v).resolve())
    check(cfg)
    return cfg


def check(c):
    def rng(name, v, a, b):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not a <= v <= b:
            die(f"{name} must be a number from {a} to {b} (got {v!r})")
    if c["grid"] not in (4, 8, 16, 32, 64, 128):
        die("grid must be 4, 8, 16, 32, 64 or 128")
    for n, a, b in (("logo.size", .1, .9), ("logo.relief", 0, .2), ("slab.corner", .06, .98), ("slab.gloss", 0, 2), ("blade.scale", .3, 1.6),
                    ("blade.thickness", .008, .08), ("timing.speed", .3, 3), ("timing.hold", .5, 30), ("camera.tilt", 0, 38),
                    ("camera.sway", 0, 2.5), ("camera.zoom", .5, 1.6), ("output.width", 64, 3840), ("output.height", 64, 3840), ("output.fps", 1, 120),
                    ("output.samples", 1, 8), ("output.crf", 0, 40), ("sound.volume", 0, 1.4), ("sound.pitch", .5, 2)):
        s, k = n.split(".")
        rng(n, c[s][k], a, b)
    if c["timing"]["duration"] is not None:
        rng("timing.duration", c["timing"]["duration"], 4, 90)
    for k, ok in (("style", ("foley", "music", "both")), ("mood", ("bright", "moody"))):
        if c["sound"][k] not in ok:
            die(f"sound.{k} must be one of: {', '.join(ok)}")
    for v, n in ((c["slab"]["color"], "slab.color"), (c["background"], "background"), (c["blade"]["color"], "blade.color"), (c["logo"]["color"], "logo.color")):
        if v not in (None, "auto") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
            die(f"{n} must look like #RRGGBB (got {v!r})")
    if c["slab"]["color"] == "auto":
        die("slab.color must be a colour")
    for f in (c["logo"]["file"], c["blade"]["shape"]):
        if f != "bar" and not Path(f).is_file():
            die(f"file not found: {f}")
    if c["output"]["width"] % 2 or c["output"]["height"] % 2:
        die("output width and height must be even")


# ---- colour ------------------------------------------------------------------------------------
def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def lin(c):
    return [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c]


def hexc(c):
    return "#" + "".join(f"{round(max(0, min(1, v)) * 255):02X}" for v in c)


# ---- artwork -----------------------------------------------------------------------------------
def rasterise(path, px):
    """RGBA image with its longest side about px."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    if Path(path).suffix.lower() != ".svg":
        return Image.open(path).convert("RGBA")
    out = str(Path(os.environ["LSL_WORK"]) / "raster.png")
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-w", str(px), "-h", str(px), "--keep-aspect-ratio", path, "-o", out], check=True)
    else:
        try:
            import cairosvg
            cairosvg.svg2png(url=path, write_to=out, output_width=px)
        except ImportError:
            tool = next((t for t in ("inkscape", "magick") if shutil.which(t)), None)
            if not tool:
                die("no SVG converter: install librsvg (rsvg-convert) or `pip install cairosvg`, or give a large PNG")
            subprocess.run([tool, path, "-w", str(px), "-o", out] if tool == "inkscape" else [tool, "-background", "none", "-density", "1200", path, "-resize", f"{px}x{px}", out], check=True)
    return Image.open(out).convert("RGBA")


def fit(img, frac, n, trim):
    """Centre the art in an n x n transparent square, longest side = frac * n."""
    from PIL import Image
    if trim:
        box = img.getchannel("A").point(lambda v: 255 if v > 127 else 0).getbbox()
        if not box:
            die("the logo has no opaque pixels")
        img = img.crop(box)
    k = frac * n / max(img.size)
    size = [max(1, round(s * k)) for s in img.size]
    if k > 2:
        print(f"warning: the logo is only {max(img.size)} px; edges will be soft. An SVG or a larger PNG is better.")
    img = img.resize(size, Image.LANCZOS)
    sq = Image.new("RGBA", (n, n))
    sq.paste(img, ((n - size[0]) // 2, (n - size[1]) // 2))
    return sq


def sdf_of(mask):
    from scipy.ndimage import distance_transform_edt as edt
    return edt(mask) - edt(~mask)


def artwork(cfg, work, n):
    """Write logo.bin (signed distance + colour per texel) and return the logo's accent colour."""
    import numpy as np
    from scipy.ndimage import distance_transform_edt as edt
    span = 2.5  # the map covers -1.25..1.25, the slab is 2 wide
    raw = rasterise(cfg["logo"]["file"], 3000)
    if min(raw.getchannel("A").getextrema()) > 200:
        die("the logo has no transparent background, so there is no shape to cut out. Remove the background first.")
    img = fit(raw, cfg["logo"]["size"] * 2 / span, n * 2, cfg["logo"]["trim"])
    a = np.asarray(img)[::-1].astype(np.float32) / 255
    mask = a[..., 3] > .5
    fill = mask.sum() / max(1, np.ptp(np.nonzero(mask.any(0))[0]) * np.ptp(np.nonzero(mask.any(1))[0]))
    if fill > .97:
        print("warning: the logo fills its whole box. If it has its own background tile, use a version without it.")
    sd = sdf_of(mask).reshape(n, 2, n, 2).mean((1, 3)) * span / (2 * n)
    small, m2 = a[::2, ::2, :3], mask[::2, ::2]
    if cfg["logo"]["color"]:
        small = np.broadcast_to(np.array(rgb(cfg["logo"]["color"]), np.float32), small.shape).copy()
    elif m2.any():  # spread the inside colours outwards so edges never pick up the matte
        ins = edt(m2) > 1.5
        ins = ins if ins.any() else m2
        idx = edt(~ins, return_distances=False, return_indices=True)
        small = small[idx[0], idx[1]]
    linear = np.where(small <= .04045, small / 12.92, ((small + .055) / 1.055) ** 2.4)
    with open(work / "logo.bin", "wb") as f:
        sd.astype("<f4").tofile(f)
        (linear * .95).astype("<f4").tofile(f)
    # accent: the most common strongly coloured value, else the average
    px = small[m2][:: max(1, m2.sum() // 40000)]
    sat = px.max(1) - px.min(1)
    if (sat > .25).mean() > .05:
        q = (px[sat > .25] * 7.99).astype(int)
        v, c = np.unique(q, axis=0, return_counts=True)
        accent = px[sat > .25][(q == v[c.argmax()]).all(1)].mean(0)
    else:
        accent = px.mean(0)
    lum = float((linear[m2] @ [.2126, .7152, .0722]).mean())
    slab = sum(x * y for x, y in zip(lin(rgb(cfg["slab"]["color"])), [.2126, .7152, .0722]))
    if (max(lum, slab) + .05) / (min(lum, slab) + .05) < 1.8:
        print("warning: the logo is hard to see on this slab. Change slab.color or set logo.color.")
    return [float(v) for v in accent]


def blade_texture(cfg, work):
    import numpy as np
    if cfg["blade"]["shape"] == "bar":
        return False
    img = fit(rasterise(cfg["blade"]["shape"], 1024), 1 / 1.4, 1024, True)
    # long axis of the blade is the texture's x; the art's "up" points away from the cut
    mask = (np.asarray(img)[..., 3] > 127)[::-1].T[::-1]
    if mask.all() or not mask.any():
        die("blade.shape needs an SVG or PNG with a transparent background")
    sd = sdf_of(mask.copy()).reshape(128, 8, 128, 8).mean((1, 3)) / 1024 * 2.8
    sd.astype("<f4").tofile(work / "blade.bin")
    return True


# ---- timeline ----------------------------------------------------------------------------------
def timeline(cfg, w, h):
    levels = {4: 4, 8: 6, 16: 8, 32: 10, 64: 12, 128: 14}[cfg["grid"]]
    reach = max(1.95, 1.42 * max(w, h) / min(w, h) / cfg["camera"]["zoom"] + .5)

    def at(speed):
        v, gap = 2.35 * speed, 1.17 / speed
        t0 = (.15 * 2.35 + reach - 1.95) / v
        merge = t0 + gap * (levels - 1) + .55 / speed + 3.0 / v - .2 / speed
        ripple = merge + .4 + cfg["timing"]["hold"]
        end = ripple + 1.4 if cfg["timing"]["loop"] else ripple
        return dict(t0=t0, gap=gap, stagger=.55 / speed, velocity=v, t_merge=merge, t_ripple=ripple, duration=end)

    speed, want = cfg["timing"]["speed"], cfg["timing"]["duration"]
    if want:  # solve the cutting speed; hold and reset keep their own length
        rest = at(1)["duration"] - at(1)["t_merge"]
        if want - rest < 2:
            die(f"timing.duration {want}s leaves no time to cut: shorten timing.hold or allow at least {rest + 2:.1f}s")
        speed = at(1)["t_merge"] / (want - rest)
        if speed > 3:
            print(f"warning: cuts run {speed:.1f}x normal speed; a coarser grid (64 or 32) reads better this short")
    if cfg["sound"]["enabled"] and cfg["sound"]["style"] != "foley":
        t = on_the_beat(at, cfg, speed, want)
        print(f"music: {60 / t['beat']:.1f} BPM, {round(t['duration'] / t['beat'])} beats")
    else:
        t = at(speed)
        t["duration"] = round(t["duration"] * cfg["output"]["fps"]) / cfg["output"]["fps"]
    return dict(t, levels=levels, reach=reach, ripple=int(cfg["timing"]["loop"]))


def on_the_beat(at, cfg, speed, want):
    """Fit the timeline to a tempo: one halving = two beats, the logo pops on a downbeat, the loop is whole bars.
    A beat is a whole number of 30ths of a second, so the 15 fps draft, 30 and 60 fps all share the same timeline."""
    import math

    def fit(k):
        beat = k / 30
        t = at(1.17 / (2 * beat))
        bite = .95 / t["velocity"]  # from a blade's start until it reaches the slab
        first = 2 * math.ceil((t["t0"] + bite) / beat / 2 - 1e-6)
        shift = first * beat - bite - t["t0"]
        pop = 4 * math.ceil((t["t_merge"] + shift + .13) / beat / 4 - 1e-6)
        hold = cfg["timing"]["hold"] / beat
        if cfg["timing"]["loop"]:
            reset = math.ceil(1.2 / beat)
            total = 4 * max(math.ceil((pop + 2 + reset) / 4), round((pop + hold + reset) / 4))
            ripple = total - reset
        else:
            total = ripple = pop + max(4, 4 * round(hold / 4))
        return dict(t, t0=first * beat - bite, stagger=.75 * beat, t_merge=pop * beat - .15, t_ripple=ripple * beat, duration=total * beat,
                    beat=beat, first_cut=first * beat, pop=pop * beat)
    if want:
        return min((fit(k) for k in range(6, 41)), key=lambda t: abs(t["duration"] - want))
    return fit(max(6, round(1.17 / speed / 2 * 30)))


# ---- build -------------------------------------------------------------------------------------
def compiled():
    src = HERE / "renderer.cpp"
    cxx = os.environ.get("CXX") or next((c for c in ("g++", "clang++", "c++") if shutil.which(c)), None)
    if not cxx:
        die("a C++ compiler is needed: apt install g++, or xcode-select --install on a Mac")
    tag = hashlib.sha1(src.read_bytes() + (platform.node() + platform.machine() + cxx).encode()).hexdigest()[:12]
    exe = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "logo-slice-loop" / f"renderer-{tag}"
    if not exe.exists():
        exe.parent.mkdir(parents=True, exist_ok=True)
        tmp = exe.with_suffix(".tmp%d" % os.getpid())
        base = [cxx, "-std=c++17", "-O3", "-ffast-math", str(src), "-o", str(tmp)]
        if subprocess.run(base + ["-march=native"], capture_output=True).returncode:
            r = subprocess.run(base, capture_output=True, text=True)
            if r.returncode:
                die("could not compile the renderer:\n" + r.stderr[-2000:])
        tmp.replace(exe)
    return str(exe)


def prepare(cfg, root, w, h, samples):
    """Everything the renderer needs, in a folder named by its content, so unchanged work is reused."""
    n = 2048 if min(w, h) >= 700 else 1024
    pic = {k: cfg[k] for k in ("logo", "slab", "background", "blade", "timing", "grid", "camera")}
    pic["on_beat"] = cfg["sound"]["enabled"] and cfg["sound"]["style"] != "foley"
    files = [Path(cfg["logo"]["file"]).read_bytes()] + ([] if cfg["blade"]["shape"] == "bar" else [Path(cfg["blade"]["shape"]).read_bytes()])
    code = (HERE / "renderer.cpp").read_bytes() + Path(__file__).read_bytes()
    key = hashlib.sha1(json.dumps([pic, w, h, cfg["output"]["fps"], samples, cfg["output"]["crf"]], sort_keys=True).encode() + b"".join(files) + code).hexdigest()[:12]
    work = root / key
    work.mkdir(parents=True, exist_ok=True)
    os.environ["LSL_WORK"] = str(work)
    p = timeline(cfg, w, h)
    if not (work / "params.txt").exists():
        accent = artwork(cfg, work, n)
        tex = blade_texture(cfg, work)
        blade = rgb(cfg["blade"]["color"]) if cfg["blade"]["color"] != "auto" else accent
        if cfg["background"] != "auto":
            bg = rgb(cfg["background"])
        else:  # a light, slightly calmer tint of the accent
            hh, l, s = colorsys.rgb_to_hls(*accent)
            bg = list(colorsys.hls_to_rgb(hh, .84, min(s, .85) if s > .08 else 0))
        slab = [max(.003, (v - .0065) / 1.09) for v in lin(rgb(cfg["slab"]["color"]))]
        q = dict(p, map=n, width=w, height=h, samples=samples, fps=cfg["output"]["fps"], relief=cfg["logo"]["relief"], corner=cfg["slab"]["corner"],
                 gloss=cfg["slab"]["gloss"], blade_scale=cfg["blade"]["scale"], blade_thickness=cfg["blade"]["thickness"], blade_texture=int(tex),
                 tilt=cfg["camera"]["tilt"], sway=cfg["camera"]["sway"], zoom=.188 / cfg["camera"]["zoom"])
        for name, c in (("slab", slab), ("bg", lin(bg)), ("blade", lin(blade))):
            q.update({f"{name}_{ch}": v for ch, v in zip("rgb", c)})
        (work / "colors.json").write_text(json.dumps({"background": hexc(bg), "blade": hexc(blade)}))
        tmp = work / "params.tmp"
        tmp.write_text("".join(f"{k} {float(v):.8g}\n" for k, v in q.items()))
        tmp.replace(work / "params.txt")
    print("colours used:", (work / "colors.json").read_text())
    return work, p


def cores():
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1


def stills(exe, work, frames, w, h):
    from PIL import Image
    def one(f):
        return Image.frombytes("RGB", (w, h), subprocess.run([exe, str(work), str(f)], check=True, capture_output=True).stdout)
    with ThreadPoolExecutor(cores()) as ex:
        return list(ex.map(one, frames))


def key_times(p):
    """The moments worth looking at: each stage of cutting, the merge, the pop, the reset."""
    t = [p["t0"] + 1.75 / p["velocity"]]
    n = p["levels"]
    t += [p["t0"] + p["gap"] * L + p["stagger"] * .6 + 1.8 / p["velocity"] for L in sorted({1, 3, 5, 7, n // 2 + 2, n - 3, n - 1}) if L < n]
    t += [p["t_merge"] + .22, p["t_merge"] + 1.2]
    if p["ripple"]:
        t += [p["t_ripple"] + .16, p["t_ripple"] + .42]
    return [x for x in t if x < p["duration"]]


def preview(cfg, root, out):
    from PIL import Image
    exe, W, H = compiled(), cfg["output"]["width"], cfg["output"]["height"]
    k = 360 / min(W, H)
    w, h = round(W * k / 2) * 2, round(H * k / 2) * 2
    work, p = prepare(cfg, root, w, h, 4)
    fps = cfg["output"]["fps"]
    ims = stills(exe, work, [round(t * fps) for t in key_times(p)], w, h)
    cols = 4 if W >= H else 6
    sheet = Image.new("RGB", (cols * w, -(-len(ims) // cols) * h))
    for i, im in enumerate(ims):
        sheet.paste(im, (i % cols * w, i // cols * h))
    base = Path(out).with_suffix("")
    base.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(f"{base}-sheet.png")
    work, p = prepare(cfg, root, W, H, cfg["output"]["samples"])
    stills(exe, work, [round((p["t_merge"] + 1.2) * fps)], W, H)[0].save(f"{base}-frame.png")
    print(f"length {p['duration']:.2f} s\nwrote {base}-sheet.png and {base}-frame.png")


def sound_and_join(cfg, p, work, parts, out):
    lst = work / "parts.txt"
    lst.write_text("".join(f"file '{x.name}'\n" for x in parts))
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(lst)]
    if cfg["sound"]["enabled"]:
        sys.path.insert(0, str(HERE))
        snd, wav = cfg["sound"], work / "sound.wav"
        if snd["style"] != "foley":
            import music
            music.make(wav, p, snd["volume"], snd["pitch"], snd["mood"])
        if snd["style"] != "music":
            import sound
            sound.make(work / "foley.wav", p, snd["volume"], snd["pitch"])
            if snd["style"] == "both":
                import numpy as np
                from scipy.io import wavfile
                (sr, a), (_, b) = wavfile.read(wav), wavfile.read(work / "foley.wav")
                m = min(len(a), len(b))
                wavfile.write(wav, sr, np.clip(a[:m] * .85 + b[:m] * .3, -32767, 32767).astype(np.int16))
            else:
                wav = work / "foley.wav"
        cmd += ["-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(out).with_name("." + Path(out).stem + ".tmp.mp4")
    subprocess.run(cmd + ["-c:v", "copy", "-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(out)


def render(cfg, root, out, only_sound=False):
    if not shutil.which("ffmpeg"):
        die("ffmpeg is needed to write the video")
    exe, o = compiled(), cfg["output"]
    work, p = prepare(cfg, root, o["width"], o["height"], o["samples"])
    total, size = round(p["duration"] * o["fps"]), max(12, round(o["fps"]))
    jobs = [(a, min(total, a + size)) for a in range(0, total, size)]
    parts = [work / f"part-{a:05d}.mp4" for a, _ in jobs]
    todo = [(j, f) for j, f in zip(jobs, parts) if not f.exists()]
    if only_sound and todo:
        die("this exact picture has not been rendered yet; run render first")
    began, done = time.time(), 0
    if todo:
        print(f"{total} frames, {p['duration']:.2f} s, {cores()} cores; {len(parts) - len(todo)}/{len(parts)} parts already done", flush=True)

    def one(job):
        (a, b), dst = job
        tmp = dst.with_name("tmp-" + dst.name)
        src = subprocess.Popen([exe, str(work), f"{a}-{b}"], stdout=subprocess.PIPE)
        enc = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{o['width']}x{o['height']}", "-r", str(o["fps"]), "-i", "-",
                              "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(o["crf"]), "-threads", "1",
                              "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(tmp)], stdin=src.stdout)
        src.stdout.close()
        if src.wait() or enc.returncode:
            raise RuntimeError(f"frames {a}-{b} failed")
        tmp.replace(dst)
        return b - a

    with ThreadPoolExecutor(cores()) as ex:
        for i, n in enumerate(ex.map(one, todo), 1):
            done += n
            left = (time.time() - began) / i * (len(todo) - i)
            print(f"part {i}/{len(todo)}, about {left:.0f} s left", flush=True)
    sound_and_join(cfg, p, work, parts, out)
    print(f"wrote {out} ({p['duration']:.2f} s, {Path(out).stat().st_size / 1e6:.1f} MB) in {time.time() - began:.0f} s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["preview", "draft", "render", "sound", "config"])
    ap.add_argument("config", nargs="?")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--work", default=".slice-loop", help="folder for reusable intermediate files")
    a = ap.parse_args()
    if a.command == "config":
        return print(json.dumps(DEFAULTS, indent=2))
    cfg = load(a.config, a.set)
    root = Path(a.work).resolve()
    out = cfg["output"]["file"]
    if a.command == "preview":
        return preview(cfg, root, out)
    if a.command == "draft":
        k = 400 / min(cfg["output"]["width"], cfg["output"]["height"])
        cfg["output"].update(width=round(cfg["output"]["width"] * k / 2) * 2, height=round(cfg["output"]["height"] * k / 2) * 2, fps=15, samples=3, crf=22)
        return render(cfg, root, str(Path(out).with_suffix("")) + "-draft.mp4")
    render(cfg, root, out, a.command == "sound")


if __name__ == "__main__":
    main()
