---
name: logo-slice-loop
description: Make a looping 3D video in which an app-icon slab is sliced again and again by flying blades, the blocks sharpen like pixels until a logo, word, emoji or photo appears, then it ripples back to blank. Use this for logo animations, logo reveals or loops, satisfying or ASMR-style slicing videos, app-icon motion posts for X or Reels, an intro sting, a photo or album cover revealed block by block, or a request for "the slicing video" for another brand, even if the user only shares a logo and asks for something cool to post. Takes SVG, PDF, PNG, JPG, app icons, text or photos; 19 finishes for slab, logo and blades, such as metal, gold, chrome, marble, wood, concrete, felt, jelly, glass and ice; sound is synced slicing, a built-in track, or the user's own music with cuts on its beat. Outputs MP4, MOV, WebM or GIF. Not for editing existing footage, flat 2D logo animations or static mockups.
---

# Logo slice loop

One command turns a logo and a small settings file into a finished video. The 3D renderer, timeline and sound are in `scripts/`; you choose the look and check the result. Do not rewrite the renderer for a colour, finish, timing or shape change, because a setting already covers it.

> The slicing idea is inspired by [this post from @TrustWallet](https://x.com/TrustWallet/status/2137545100427444358).

Needs `ffmpeg`, a C++ compiler, and Python with numpy, scipy and Pillow. SVGs also need `rsvg-convert`, `cairosvg`, Inkscape or ImageMagick; PDF and AI need `pdftocairo` (poppler). No GPU. On a computer where it has not run before, `scripts/selftest.py` checks everything in a minute or two.

## Steps

1. **Write the settings.** Copy `assets/example.json` into the working folder next to the logo and set only what the user asked for. Read `references/settings.md` when the request goes beyond logo and colours: it has every setting, the finishes, music, variants and starting points.
2. **Preview.** `python3 <skill>/scripts/make.py preview settings.json` takes seconds. It writes `<name>-sheet.png` (the key moments in order) and `<name>-frame.png` (the finished logo at full size). Look at both, and act on any `warning` or `note` it prints.
3. **Fix what the pictures show,** then preview again. Use `--set blade.color=#00AAFF` to try a value without editing the file.
4. **Render once.** `python3 <skill>/scripts/make.py render settings.json`. Run it in the background if it may outlast the command limit. It prints the time left, and running it again continues where it stopped.
5. **Deliver** the video with its length and size. Say that you have not heard the sound, so the user should play it once before posting.

`make.py draft` makes a small 15 fps video with sound. Use it when the user wants to approve the timing or music first.

## Which input to use

- **A logo file of any kind:** `logo.file`. Prefer the SVG when there is a choice. A plain background is removed automatically.
- **An app icon:** give the whole icon. The slab becomes the icon's tile and only the art inside rises.
- **A name with no logo:** `logo.text`, with the brand's font file if they have one.
- **A photo, album cover, screenshot or illustration:** `logo.mode` `picture`. Use this too when a logo is refused for its busy background and there is no cleaner version.
- **Their own music:** `sound.file`, with `sound.start` near the part they like. If the output says the beat is unclear, ask for the BPM.
- **A material the user names** (metal, stone, sweets, fabric): the closest finish in `slab.material`, with `slab.color` for the shade. `assets/finishes.jpg` shows all of them.
- **Several looks or sizes:** `variants`, so one file and one command make them all.

## Look for these in the preview

- **The logo is right.** Compare `-frame.png` with the source file: all parts present, holes open, colours correct. After a background was removed, check the inside of letters; `logo.holes` false keeps them filled.
- **The logo reads on the slab.** Busy finishes and close colours hide it: change `slab.color`, `slab.material` or `logo.color`.
- **The blade suits the brand.** A piece of the logo itself (a bar, a leaf, a spark) makes the video feel made for it. Save that piece as its own small SVG and set `blade.shape`.
- **Thin strokes survive.** Hairline logos vanish until the last cuts: raise `logo.size` and keep `grid` at 128.

## Time and cost

Measured on 2 cores: a 21.3 s, 1080×1080, 30 fps loop takes about 8 minutes, or 0.7 s per frame. Patterned finishes such as wood add up to a quarter. Time falls roughly in line with more cores, and 60 fps doubles it. Preview first, so there is only one full render.

Work is kept in `.slice-loop/` beside the settings file and reused when the picture has not changed:

- `make.py sound settings.json` redoes only the sound, in seconds: mood, pitch, volume, or slicing sounds added under music.
- Switching between slicing sounds and music, or changing the track or tempo, moves the cuts, so that renders again. So does any change to the picture, size or fps.
- `make.py clean settings.json` deletes it when the user is happy.

## If the user wants something no setting covers

Copy the skill's `scripts/` folder into the working folder, change the copy, and run its `selftest.py`. `renderer.cpp`: `build()` shapes the slab, cuts, merge and ripple; `blades()` moves the blades; `grain()`, `env()` and `lit()` are the finishes and lights. `timeline.py` holds every start time, and the picture and both kinds of sound read it from there. `artwork.py` loads files; raise its `VERSION` when its output changes.

Use logos, photos and music the user owns or has the right to use, and mention licensing when they plan to post someone else's song. If the idea came from someone else's post, suggest crediting it.
