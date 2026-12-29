#!/usr/bin/env python3
"""Quick check that the skill works on this computer (a minute or two). Run it after changing any script.

Covers: compiling, every input type, every finish, exact colours, beat sync, loop length, bad settings and caching.
"""
import json, math, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import numpy as np
from PIL import Image, ImageDraw
import artwork, make, timeline, track

fails = 0


def test(name, fn):
    global fails
    try:
        note = fn()
        print(f"ok    {name}" + (f"  ({note})" if note else ""))
    except (Exception, SystemExit) as e:
        fails += 1
        print(f"FAIL  {name}: {type(e).__name__} {e}")


def cli(*a, ok=True):
    r = subprocess.run([sys.executable, str(HERE / "make.py"), *map(str, a)], capture_output=True, text=True)
    if ok and r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:])
    if not ok:
        assert r.returncode and r.stderr.startswith("error:"), f"expected a clear error, got: {(r.stderr or r.stdout)[-200:]}"
    return r.stdout


with tempfile.TemporaryDirectory() as tmp:
    D = Path(tmp)
    (D / "a.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80"><rect width="60" height="80" fill="#FF6363"/><circle cx="82" cy="40" r="18" fill="#2F6BFF"/></svg>')
    art = Image.new("RGB", (900, 700), "white")
    d = ImageDraw.Draw(art)
    d.ellipse((200, 100, 700, 600), fill="#E01E5A")
    d.ellipse((330, 230, 570, 470), fill="white")
    art.save(D / "ring.jpg", quality=75)
    big = Image.new("L", (2048, 2048))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, 2047, 2047), 460, fill=255)
    icon = Image.new("RGBA", (512, 512), "#5B2BE0")
    ImageDraw.Draw(icon).polygon([(256, 110), (400, 390), (112, 390)], fill="white")
    icon.putalpha(big.resize((512, 512), Image.LANCZOS))
    icon.save(D / "icon.png")
    noise = np.random.default_rng(0).integers(0, 255, (60, 60, 3), np.uint8)
    Image.fromarray(noise).resize((900, 900), Image.NEAREST).save(D / "photo.png")

    small = ["--set", "output.width=200", "--set", "output.height=200", "--set", "output.samples=2", "--work", D / "w"]

    def shot(name, *sets):
        out = cli("preview", *small, "--set", f"output.file={D / name}.mp4", *[x for s in sets for x in ("--set", s)])
        return np.asarray(Image.open(D / f"{name}-frame.png")).astype(int), out

    test("SVG and exact colours", lambda: (lambda im: (np.abs(im[90:110, 80:95].reshape(-1, 3).mean(0) - [255, 99, 99]).max() < 7 or (_ for _ in ()).throw(AssertionError(f"red came out as {im[90:110, 80:95].reshape(-1, 3).mean(0)}"))) and None)(shot("svg", f"logo.file={D / 'a.svg'}")[0]))

    def ring():
        im, out = shot("ring", f"logo.file={D / 'ring.jpg'}")
        assert "removed the plain background" in out
        assert im[98:104, 98:104].mean() < 60, "the hole did not open"
    test("JPG background and holes", ring)

    def tile():
        _, out = shot("icon", f"logo.file={D / 'icon.png'}")
        assert "app icon" in out and "slab #5B2BE0" in out, out
    test("app icon tile becomes the slab", tile)
    test("photo as a picture", lambda: shot("pic", f"logo.file={D / 'photo.png'}", "logo.mode=picture") and None)
    test("busy photo as a logo is refused", lambda: cli("preview", *small, "--set", f"output.file={D / 'x.mp4'}", "--set", f"logo.file={D / 'photo.png'}", ok=False) and None)
    test("text", lambda: shot("text", "logo.text=Hi") and None)
    test("finishes", lambda: [shot("m", f"logo.file={D / 'a.svg'}", f"slab.material={m}") for m in make.MATERIALS] and f"{len(make.MATERIALS)} finishes")

    def beats():
        import copy
        for g in timeline.LEVELS:
            for fps in (24, 25, 29.97, 30, 60):
                for sp in (.5, 1, 1.6, 3):
                    c = copy.deepcopy(make.DEFAULTS)
                    c.update(grid=g)
                    c["sound"]["style"], c["output"]["fps"], c["timing"]["speed"] = "music", fps, sp
                    t, _ = timeline.plan(c, 1080, 1920)
                    assert timeline.BPM[0] - 2 < 60 / t["beat"] < timeline.BPM[1] + 2, f"{60 / t['beat']:.0f} BPM"
                    assert abs(t["duration"] * fps - t["frames"]) < 1e-6
                    for L, row in enumerate(t["starts"]):  # the first blade of each round bites on a beat
                        b = (min(row) + .95 / t["velocity"]) / t["beat"]
                        assert abs(b - round(b)) < .01, f"round {L} is off the beat by {b - round(b):.3f}"
    test("every round of cuts on the beat, sane tempo, whole frames", beats)

    def find():
        from scipy.io import wavfile
        sr, bpm, at = 48000, 118, .7
        x = np.zeros(sr * 40)
        t = np.arange(int(.25 * sr)) / sr
        k = 0
        while at + k * 60 / bpm < 39:
            i = int((at + k * 60 / bpm) * sr)
            x[i:i + len(t)] += np.sin(2 * np.pi * (50 * t + 4 * (1 - np.exp(-t * 30)))) * np.exp(-t * 12) * (1 if k % 4 == 0 else .7)
            j = i + int(30 / bpm * sr)
            x[j:j + 1500] += np.random.default_rng(k).normal(0, .1, 1500) * np.exp(-np.arange(1500) / 300)
            k += 1
        wavfile.write(D / "t.wav", sr, (x * 26000).astype(np.int16))
        b, s, _ = track.analyse(D / "t.wav")
        assert abs(b - bpm) < .3 and abs(s - at) < .02, f"found {b:.1f} BPM at {s:.3f} s, expected {bpm} at {at}"
        return f"{b:.0f} BPM, downbeat within {abs(s - at) * 1000:.0f} ms"
    test("beat detection", find)

    def video():
        a = ["--set", f"logo.file={D / 'a.svg'}", "--set", "grid=4", "--set", f"sound.file={D / 't.wav'}", "--set", f"output.file={D / 'v.mp4'}", *small]
        cli("render", *a)
        out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(D / "v.mp4")], capture_output=True, text=True).stdout)["streams"]
        v, s = (float(next(x for x in out if x["codec_type"] == k)["duration"]) for k in ("video", "audio"))
        assert abs(v - s) < .03, f"video {v} s, sound {s} s"
        assert "part 1/" not in cli("render", *a), "a second render did not reuse the first"
        return f"{v:.1f} s"
    test("full render with your own track, then reuse", video)
    for bad in ("sound.enabled=no", "output.file=x.avi", "grid=20", "slab.material=cheese"):
        test(f"refuses {bad}", lambda bad=bad: cli("preview", *small, "--set", f"output.file={D / 'x.mp4'}", "--set", f"logo.file={D / 'a.svg'}", "--set", bad, ok=False) and None)

print("all good" if not fails else f"{fails} failed")
sys.exit(bool(fails))
