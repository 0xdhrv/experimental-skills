#!/usr/bin/env python3
"""Logo slice loop: a glossy slab is sliced into ever finer blocks until a logo appears, then resets.

  make.py preview  settings.json   contact sheet of the key moments, plus one full-size frame (seconds)
  make.py draft    settings.json   small 15 fps video with sound, to judge the timing
  make.py render   settings.json   the finished video (resumes if interrupted)
  make.py sound    settings.json   redo only the sound on the existing render
  make.py config                   print every setting with its default
  make.py clean    settings.json   delete the reusable intermediate files

Any setting can be overridden: --set blade.color=#00AAFF --set timing.speed=1.4
With "variants" in the settings, every command runs for each one; --only NAME picks one.
"""
import argparse, colorsys, copy, hashlib, json, os, platform, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import artwork, timeline
from artwork import contrast, lin, rgb

# finish: (look, numbered as in renderer.cpp; its own slab colour)
MATERIALS = {
    "gloss": (0, "#1E1D1E"), "matte": (1, "#1E1D1E"), "clay": (2, "#F2EDE4"), "metal": (3, "#C6C8CD"), "marble": (4, "#ECEAE5"), "wood": (5, "#C99663"),
    "terrazzo": (6, "#E8E3D9"), "jelly": (7, "#F7B7C6"), "pearl": (8, "#EDEAF1"), "chrome": (9, "#D5D8DD"), "glass": (10, "#CFE6E4"), "ice": (11, "#BFDDEE"),
    "concrete": (12, "#B4B2AD"), "carbon": (13, "#2A2B2E"), "felt": (14, "#3F6B57"),
    "gold": (3, "#E3B04B"), "copper": (3, "#D08A66"), "chocolate": (1, "#4B2A1C"), "porcelain": (0, "#F6F5F1"),
}
OWN_COLOR = {"gold", "copper", "chocolate", "porcelain"}  # these set the logo's or blade's colour too, when that is left open
DEFAULTS = {
    "logo": {"file": None, "text": None, "font": None, "mode": "relief", "size": 0.61, "color": None, "material": "gloss", "relief": 0.075,
             "trim": True, "cutout": "auto", "holes": True, "tile": "auto"},
    "slab": {"color": "auto", "material": "gloss", "corner": 0.54, "gloss": 1.0},
    "background": "auto",
    "blade": {"color": "auto", "shape": "bar", "material": "gloss", "scale": 1.0, "thickness": 0.026},
    "timing": {"speed": 1.0, "hold": 2.7, "loop": True, "duration": None},
    "grid": 128,
    "camera": {"tilt": 24, "sway": 1.0, "zoom": 1.0},
    "output": {"file": "logo-slice-loop.mp4", "width": 1080, "height": 1080, "fps": 30, "samples": 6, "crf": 16},
    "sound": {"enabled": True, "style": "foley", "mood": "bright", "file": None, "bpm": None, "start": 0, "volume": 1.0, "pitch": 1.0},
}
ENCODER = 1  # raise when the encoding below changes


def die(msg):
    sys.exit("error: " + str(msg))


# ---- settings ----------------------------------------------------------------------------------
def merge(base, new, path=""):
    if not isinstance(new, dict):
        die(f"the settings{' for ' + path[:-1] if path else ''} must be a group in curly brackets")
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


def value(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        try:
            return float(text)  # .9 and 1. are fine on a command line
        except ValueError:
            return text


def load(path, sets, only=None):
    """Return [(variant name or None, checked settings)]."""
    root, raw = Path.cwd(), {}
    if path:
        if not Path(path).is_file():
            die(f"no settings file at {path}")
        root = Path(path).resolve().parent
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            die(f"{path} is not valid JSON: {e}")
        if not isinstance(raw, dict):
            die(f"{path} must hold a group of settings in curly brackets")
    variants = raw.pop("variants", None) or {None: {}}
    if not isinstance(variants, dict):
        die('variants must look like {"white": {...}, "black": {...}}')
    if only:
        if only not in variants:
            die(f"no variant '{only}'. There are: {', '.join(str(v) for v in variants if v) or 'none'}")
        variants = {only: variants[only]}
    out = []
    for name, extra in variants.items():
        if name and not re.fullmatch(r"[\w.-]+", name):
            die(f"variant name '{name}' may use only letters, digits, . _ and -")
        cfg = merge(copy.deepcopy(DEFAULTS), raw)
        named = isinstance(extra, dict) and isinstance(extra.get("output"), dict) and "file" in extra["output"]
        merge(cfg, extra, f"variants.{name}.") if extra else None
        for s in sets:
            k, eq, v = s.partition("=")
            if not eq:
                die(f"--set needs KEY=VALUE (got {s!r})")
            d = value(v)
            for part in reversed(k.split(".")):
                d = {part: d}
            merge(cfg, d)
        if name and not named and isinstance(cfg["output"]["file"], str):
            f = Path(cfg["output"]["file"])
            cfg["output"]["file"] = str(f.with_name(f"{f.stem}-{name}{f.suffix}"))
        check(cfg)
        for sect, key, words in (("logo", "file", ()), ("logo", "font", ()), ("blade", "shape", ("bar", "logo")), ("sound", "file", ()), ("output", "file", ())):
            v = cfg[sect][key]
            if v is None or v in words:
                continue
            full = (root / Path(v).expanduser()).resolve()
            if key == "font" and not full.suffix:
                continue  # a family name
            if sect != "output" and not full.is_file():
                die(f"{sect}.{key}: file not found: {full}")
            cfg[sect][key] = str(full)
        out.append((name, cfg))
    files = [c["output"]["file"] for _, c in out]
    if len(set(files)) < len(files):
        die("two variants write to the same output.file")
    return root, out


def check(c):
    def get(n):
        s, _, k = n.partition(".")
        return c[s][k] if k else c[s]

    def number(n, a, b, whole=False):
        v = get(n)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not a <= v <= b or (whole and v != int(v)):
            die(f"{n} must be a {'whole ' if whole else ''}number from {a} to {b} (got {v!r})")
        if whole:
            s, _, k = n.partition(".")
            c[s][k] = int(v)
    for n, a, b in (("logo.size", .1, .95), ("logo.relief", 0, .2), ("slab.corner", .06, .98), ("slab.gloss", 0, 2), ("blade.scale", .3, 1.6), ("blade.thickness", .008, .08),
                    ("timing.speed", .3, 3), ("timing.hold", .5, 30), ("camera.tilt", 0, 38), ("camera.sway", 0, 2.5), ("camera.zoom", .5, 1.6), ("output.fps", 1, 120),
                    ("sound.start", 0, 36000), ("sound.volume", 0, 1.4), ("sound.pitch", .5, 2)):
        number(n, a, b)
    for n, a, b in (("output.width", 64, 3840), ("output.height", 64, 3840), ("output.samples", 1, 8), ("output.crf", 0, 40)):
        number(n, a, b, True)
    if c["timing"]["duration"] is not None:
        number("timing.duration", 4, 90)
    if c["sound"]["bpm"] is not None:
        number("sound.bpm", 50, 220)
    for n in ("logo.trim", "logo.holes", "timing.loop", "sound.enabled"):
        if not isinstance(get(n), bool):
            die(f"{n} must be true or false (got {get(n)!r})")
    for n, ok in (("grid", (4, 8, 16, 32, 64, 128)), ("logo.mode", ("relief", "picture")), ("logo.tile", ("auto", "keep", "remove")), ("logo.cutout", ("auto", True, False)),
                  ("logo.material", tuple(MATERIALS)), ("slab.material", tuple(MATERIALS)), ("blade.material", tuple(MATERIALS)), ("sound.style", ("foley", "music", "both")), ("sound.mood", ("bright", "moody"))):
        v = get(n)
        if not any(v == o and type(v) is type(o) for o in ok):
            die(f"{n} must be one of: {', '.join(str(o).lower() for o in ok)} (got {v!r})")
    for n, none in (("slab.color", "auto"), ("background", "auto"), ("blade.color", "auto"), ("logo.color", None)):
        v = get(n)
        if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{3}", v):
            v = "#" + "".join(ch * 2 for ch in v[1:])
            s, _, k = n.partition(".")
            if k:
                c[s][k] = v
            else:
                c[s] = v
        if v != none and not (isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)):
            die(f"{n} must look like #RRGGBB (got {v!r})")
    for n in ("logo.file", "logo.text", "logo.font", "sound.file", "output.file", "blade.shape"):
        v = get(n)
        if not isinstance(v, str) and not (v is None and n not in ("output.file", "blade.shape")):
            die(f"{n} must be text in quotes (got {v!r})")
    if c["logo"]["material"] in OWN_COLOR and not c["logo"]["color"] and c["logo"]["mode"] == "relief":
        c["logo"]["color"] = MATERIALS[c["logo"]["material"]][1]
    if c["blade"]["material"] in OWN_COLOR and c["blade"]["color"] == "auto":
        c["blade"]["color"] = MATERIALS[c["blade"]["material"]][1]
    if bool(c["logo"]["file"]) == bool(c["logo"]["text"]):
        die("set either logo.file (an image, icon or PDF) or logo.text" + (", not both" if c["logo"]["file"] else ""))
    if c["logo"]["mode"] == "picture" and not c["logo"]["file"]:
        die("logo.mode picture needs logo.file")
    if c["output"]["width"] % 2 or c["output"]["height"] % 2:
        die("output width and height must be even")
    if Path(c["output"]["file"]).suffix.lower() not in (".mp4", ".mov", ".webm", ".gif"):
        die("output.file must end in .mp4, .mov, .webm or .gif")
    if c["sound"]["file"] and c["sound"]["style"] == "music":
        c["sound"]["style"] = "foley"  # the user's track replaces the built-in one


def hexc(c):
    return "#" + "".join(f"{round(max(0, min(1, v)) * 255):02X}" for v in c)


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
        for old in sorted(exe.parent.glob("renderer-*"), key=lambda f: f.stat().st_mtime)[:-4]:
            old.unlink(missing_ok=True)
    return str(exe)


def digest(*parts):
    h = hashlib.sha1()
    for x in parts:
        h.update(x if isinstance(x, bytes) else json.dumps(x, sort_keys=True).encode())
        h.update(b"|")
    return h.hexdigest()[:12]


def folder(root, name, fill):
    """A finished folder called `name`, built once by fill(dir) and kept for reuse."""
    d = root / name
    if not d.is_dir():
        tmp = root / f"tmp-{os.getpid()}-{name}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        try:
            fill(tmp)
            try:
                tmp.replace(d)
            except OSError:  # another run finished it first
                if not d.is_dir():
                    raise
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    os.utime(d)
    return d


def prune(root, keep):
    for kind, n in (("art-", 6), ("pic-", 12)):
        for old in sorted((d for d in root.glob(kind + "*") if d not in keep), key=lambda d: d.stat().st_mtime)[:-n]:
            shutil.rmtree(old, ignore_errors=True)


def track_of(cfg):
    s = cfg["sound"]
    if not (s["enabled"] and s["file"]):
        return None
    import track
    if not shutil.which("ffmpeg"):
        die("ffmpeg is needed to read the music")
    try:
        bpm, start, sure = track.analyse(s["file"], s["start"], s["bpm"])
    except ValueError as e:
        die(e)
    return dict(bpm=bpm, start=start, sure=sure)


def prepare(cfg, root, w, h, samples, quiet=False):
    """Everything the renderer needs. Folders are named by what is in them, so unchanged work is reused."""
    n = 1024 if min(w, h) < 700 else 2048 if min(w, h) < 1600 else 3072
    guess = cfg["slab"]["color"] if cfg["slab"]["color"] != "auto" else MATERIALS[cfg["slab"]["material"]][1]
    logo = {k: v for k, v in cfg["logo"].items() if k not in ("relief", "material", "file", "font")}
    data = [Path(f).read_bytes() for f in (cfg["logo"]["file"], cfg["blade"]["shape"], cfg["logo"]["font"]) if f and Path(f).is_file()]
    shape = cfg["blade"]["shape"] if cfg["blade"]["shape"] in ("bar", "logo") else "file"

    def fill_art(d):
        try:
            info = artwork.build(cfg, d, n, guess)
        except artwork.ArtError as e:
            die(e)
        (d / "info.json").write_text(json.dumps(info))
    art = folder(root, "art-" + digest(logo, shape, guess, cfg["logo"]["font"] or "", n, artwork.VERSION, *data), fill_art)
    info = json.loads((art / "info.json").read_text())
    notes = list(info["notes"])

    tr = track_of(cfg)
    try:
        p, more = timeline.plan(cfg, w, h, tr)
    except ValueError as e:
        die(e)
    notes += more
    if tr:
        p["track_start"] = tr["start"]
        notes.append(f"your track: {tr['bpm']:.1f} BPM, starting on the downbeat at {tr['start']:.2f} s" + ("" if cfg["sound"]["bpm"] or tr["sure"] > .45 else ". The beat is unclear, so set sound.bpm if the cuts feel off."))

    # colours left on auto
    accent, tile = info["accent"], info["tile"]
    slab = rgb(guess)
    if cfg["slab"]["color"] == "auto":
        if tile:
            slab = tile
        elif not info["picture"] and cfg["slab"]["material"] in ("gloss", "matte") and contrast(info["mean"], slab) < 1.8:
            slab = rgb("#F2F0EC")
            notes.append("note: the logo is dark, so the slab is light. Set slab.color to choose.")
    if not info["picture"] and contrast(info["mean"], slab) < 1.6:
        notes.append("warning: the logo is hard to see on this slab. Change slab.color or set logo.color.")
    blade = rgb(cfg["blade"]["color"]) if cfg["blade"]["color"] != "auto" else accent
    if cfg["background"] != "auto":
        bg = rgb(cfg["background"])
    else:  # a light, slightly calmer tint of the brand colour, kept apart from the slab
        hh, _, s = colorsys.rgb_to_hls(*(tile if tile and max(tile) - min(tile) > .15 else accent))
        for l in (.84, .70, .55, .30):
            bg = list(colorsys.hls_to_rgb(hh, l, min(s, .85 if l > .8 else .5) if s > .08 else 0))
            if contrast(bg, slab) > 1.25 or max(abs(x - y) for x, y in zip(bg, slab)) > .12:
                break
    def kind(name):
        return MATERIALS[name][0]
    q = dict(map=n, width=w, height=h, samples=samples, fps=cfg["output"]["fps"], relief=0 if info["picture"] else cfg["logo"]["relief"], corner=cfg["slab"]["corner"], gloss=cfg["slab"]["gloss"],
             blade_scale=cfg["blade"]["scale"], blade_thickness=cfg["blade"]["thickness"], blade_texture=int(info["blade_texture"]), tilt=cfg["camera"]["tilt"], sway=cfg["camera"]["sway"],
             zoom=.188 / cfg["camera"]["zoom"], m_slab=kind(cfg["slab"]["material"]), m_logo=kind(cfg["logo"]["material"]), m_blade=kind(cfg["blade"]["material"]), picture=int(info["picture"]),
             **{k: p[k] for k in ("levels", "velocity", "t_merge", "t_ripple", "duration", "reach", "ripple")})
    for L, row in enumerate(p["starts"]):
        q.update({f"s_{L}_{i}": t for i, t in enumerate(row)})
    for name, c in (("slab", slab), ("bg", bg), ("blade", blade)):
        q.update({f"{name}_{ch}": v for ch, v in zip("rgb", lin(c))})
    text = "".join(f"{k} {float(v):.8g}\n" for k, v in q.items())

    def fill_pic(d):
        (d / "params.txt").write_text(text)
        for f in ("logo.bin", "blade.bin"):
            if (art / f).exists():
                try:
                    os.link(art / f, d / f)
                except OSError:
                    shutil.copy(art / f, d / f)
    pic = folder(root, "pic-" + digest(text, art.name, (HERE / "renderer.cpp").read_bytes(), cfg["output"]["crf"], ENCODER), fill_pic)
    prune(root, {art, pic})
    if not quiet:
        for x in notes:
            print(x)
        print(f"colours: slab {hexc(slab)}, background {hexc(bg)}, blade {hexc(blade)}")
    return pic, p


def cores():
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1


def stills(exe, work, frames, w, h):
    from PIL import Image

    def one(f):
        r = subprocess.run([exe, str(work), str(f)], capture_output=True)
        if r.returncode:
            raise RuntimeError(f"the renderer failed on frame {f}: {r.stderr.decode(errors='replace')[:300]}")
        return Image.frombytes("RGB", (w, h), r.stdout)
    with ThreadPoolExecutor(cores()) as ex:
        return list(ex.map(one, frames))


def key_times(p):
    """The moments worth looking at: each stage of cutting, the merge, the pop, the reset."""
    n, v = p["levels"], p["velocity"]
    t = [p["starts"][0][0] + 1.75 / v]
    t += [p["starts"][L][0] * .5 + p["starts"][L][-1] * .5 + 1.9 / v for L in sorted({1, 3, 5, 7, n // 2 + 2, n - 3, n - 1}) if L < n]
    t += [p["t_merge"] + .22, p["t_merge"] + 1.2]
    if p["ripple"]:
        t += [p["t_ripple"] + .16, p["t_ripple"] + .42]
    return sorted(x for x in t if x < p["duration"])


def preview(cfg, root, out):
    from PIL import Image
    exe, W, H = compiled(), cfg["output"]["width"], cfg["output"]["height"]
    k = 360 / min(W, H)
    w, h = round(W * k / 2) * 2, round(H * k / 2) * 2
    work, p = prepare(cfg, root, w, h, 4, quiet=True)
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
    still = stills(exe, work, [min(p["frames"] - 1, round((p["t_merge"] + 1.2) * fps))], W, H)[0]
    still.save(f"{base}-frame.png")
    print(f"length {p['duration']:.2f} s\nwrote {base}-sheet.png and {base}-frame.png")
    return still


def make_sound(cfg, p, work):
    """The wav for this video, or None."""
    s = cfg["sound"]
    if not s["enabled"]:
        return None
    import numpy as np
    from scipy.io import wavfile
    main, foley = work / f"music-{os.getpid()}.wav", work / f"foley-{os.getpid()}.wav"
    if s["file"]:
        import track
        try:
            track.make(main, s["file"], p["track_start"], p, s["volume"])
        except ValueError as e:
            die(e)
    elif s["style"] != "foley":
        import music
        music.make(main, p, s["volume"], s["pitch"], s["mood"])
    if s["style"] == "music" or (s["file"] and s["style"] != "both"):
        return main
    import sound
    sound.make(foley, p, s["volume"], s["pitch"])
    if s["style"] == "foley":
        return foley
    (sr, a), (_, b) = wavfile.read(main), wavfile.read(foley)
    m = min(len(a), len(b))
    wavfile.write(main, sr, np.clip(a[:m] * .85 + b[:m] * .3, -32767, 32767).astype(np.int16))
    foley.unlink()
    return main


def join(cfg, p, work, parts, out):
    out, lst = Path(out), work / "parts.txt"
    lst.write_text("".join(f"file '{x.name}'\n" for x in parts))
    kind = out.suffix.lower()
    src = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(lst)]
    wav = make_sound(cfg, p, work) if kind != ".gif" else None
    snd = ["-i", str(wav), "-map", "0:v", "-map", "1:a"] if wav else []
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.{os.getpid()}.tmp{kind}")
    if kind == ".gif":
        side = min(540, max(cfg["output"]["width"], cfg["output"]["height"]))
        cmd = src + ["-vf", f"fps={min(25, cfg['output']['fps'])},scale={side}:{side}:force_original_aspect_ratio=decrease:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"]
    elif kind == ".webm":
        cmd = src + snd + ["-c:v", "libvpx-vp9", "-crf", "24", "-b:v", "0", "-row-mt", "1", "-cpu-used", "4"] + (["-c:a", "libopus", "-b:a", "160k"] if wav else [])
    else:
        cmd = src + snd + ["-c:v", "copy", "-movflags", "+faststart"] + (["-c:a", "aac", "-b:a", "192k"] if wav else [])
    try:
        subprocess.run(cmd + [str(tmp)], check=True)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
        if wav:
            wav.unlink(missing_ok=True)


def render(cfg, root, out, only_sound=False):
    if not shutil.which("ffmpeg"):
        die("ffmpeg is needed to write the video")
    exe, o = compiled(), cfg["output"]
    work, p = prepare(cfg, root, o["width"], o["height"], o["samples"])
    total, size = p["frames"], max(12, round(o["fps"]))
    jobs = [(a, min(total, a + size)) for a in range(0, total, size)]
    parts = [work / f"part-{a:05d}.mp4" for a, _ in jobs]
    todo = [(j, f) for j, f in zip(jobs, parts) if not f.exists()]
    if only_sound and todo:
        die("this exact picture has not been rendered yet. Run render first. (Switching between foley and music, or changing the track or tempo, moves the cuts.)")
    began = time.time()
    if todo:
        print(f"{total} frames, {p['duration']:.2f} s, {cores()} cores; {len(parts) - len(todo)}/{len(parts)} parts already done", flush=True)

    def one(job):
        (a, b), dst = job
        tmp = dst.with_name(f"tmp-{os.getpid()}-{dst.name}")
        src = subprocess.Popen([exe, str(work), f"{a}-{b}"], stdout=subprocess.PIPE)
        enc = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{o['width']}x{o['height']}", "-r", str(o["fps"]), "-i", "-",
                              "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(o["crf"]), "-threads", "1",
                              "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(tmp)], stdin=src.stdout)
        src.stdout.close()
        if src.wait() or enc.returncode:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"frames {a}-{b} failed")
        tmp.replace(dst)

    with ThreadPoolExecutor(cores()) as ex:
        for i, _ in enumerate(ex.map(one, todo), 1):
            print(f"part {i}/{len(todo)}, about {(time.time() - began) / i * (len(todo) - i):.0f} s left", flush=True)
    join(cfg, p, work, parts, out)
    print(f"wrote {out} ({p['duration']:.2f} s, {Path(out).stat().st_size / 1e6:.1f} MB) in {time.time() - began:.0f} s", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["preview", "draft", "render", "sound", "config", "clean"])
    ap.add_argument("settings", nargs="?")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--only", metavar="VARIANT")
    ap.add_argument("--work", help="folder for reusable intermediate files (default: .slice-loop beside the settings file)")
    a = ap.parse_args()
    if a.command == "config":
        return print(json.dumps(DEFAULTS, indent=2))
    here = Path(a.settings).resolve().parent if a.settings else Path.cwd()
    root = Path(a.work).resolve() if a.work else here / ".slice-loop"
    if a.command == "clean":
        shutil.rmtree(root, ignore_errors=True)
        return print(f"removed {root}")
    _, runs = load(a.settings, a.set, a.only)
    root.mkdir(parents=True, exist_ok=True)
    frames = []
    for name, cfg in runs:
        if len(runs) > 1:
            print(f"== {name}", flush=True)
        out = cfg["output"]["file"]
        if a.command == "preview":
            frames.append(preview(cfg, root, out))
        elif a.command == "draft":
            o = cfg["output"]
            k = 400 / min(o["width"], o["height"])
            o.update(width=round(o["width"] * k / 2) * 2, height=round(o["height"] * k / 2) * 2, fps=15, samples=3, crf=22)
            render(cfg, root, str(Path(out).with_suffix("")) + "-draft.mp4")
        else:
            render(cfg, root, out, a.command == "sound")
    if len(frames) > 1:
        from PIL import Image
        ims = [f.resize((round(f.width * 540 / f.height), 540), Image.LANCZOS) for f in frames]
        both = Image.new("RGB", (sum(i.width for i in ims), 540))
        x = 0
        for i in ims:
            both.paste(i, (x, 0))
            x += i.width
        f = Path(a.settings).resolve().with_name(Path(a.settings).stem + "-variants.png")
        both.save(f)
        print(f"wrote {f} with all {len(ims)} side by side")


if __name__ == "__main__":
    main()
