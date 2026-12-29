---
name: "logo-slice-loop"
description: Make a looping 3D logo video in which a glossy app-icon slab is sliced again and again by flying blades, the blocks sharpen like pixels until the logo appears and pops up, then it ripples back to blank. Use this for logo animations, logo reveals or loops, satisfying or ASMR-style slicing videos, app-icon motion posts for X or Reels, an intro sting built from an SVG logo, or a request for "the slicing video" for another brand, even if the user only shares a logo and asks for something cool to post. Outputs an MP4 with synced slicing sounds or a beat-matched music track; colours, blade shape, grid, speed, length, camera and aspect ratio are all adjustable. Not for editing existing footage, flat 2D logo animations or static mockups.
---

# Logo slice loop

One command turns a logo and a small settings file into a finished MP4. The 3D renderer, timeline and sound are in `scripts/`; you choose the look and check the result. Do not rewrite the renderer for a colour, timing or shape change, because a setting already covers it.

The slicing idea is inspired by [this post from @TrustWallet](https://x.com/TrustWallet/status/2137545100427444358).

Needs `ffmpeg`, a C++ compiler, and Python with numpy, scipy and Pillow. SVGs also need `rsvg-convert`, `cairosvg`, Inkscape or ImageMagick. No GPU.

## Steps

1. **Write the settings.** Copy `assets/example.json` into the working folder next to the logo and set only what the user asked for. `references/settings.md` lists every setting, with starting points for shorts, portrait, dark and light looks. Read it when a request goes beyond logo and colours.
2. **Preview.** `python3 <skill>/scripts/make.py preview settings.json` takes seconds. It writes `<name>-sheet.png` (the key moments in order) and `<name>-frame.png` (the finished logo at full size). Look at both.
3. **Fix what the pictures show,** then preview again. Use `--set blade.color=#00AAFF` to try a value without editing the file.
4. **Render once.** `python3 <skill>/scripts/make.py render settings.json`. Run it in the background if it may outlast the command limit. It prints the time left, and running it again continues where it stopped.
5. **Deliver** the MP4 with its length and size. Say that the sound is synthesised and that you have not heard it, so the user should play it once before posting.

Sound is slicing foley by default. If the user wants music, set `sound.style` to `music`: the cuts then land on the beat and the track builds with the picture.

`make.py draft` makes a small 15 fps video with sound. Use it when the user wants to approve the timing first.

## Look for these in the preview

- **The logo is right.** Compare `-frame.png` with the source file: all parts present, holes open, colours correct. If the art has its own background tile, the tile becomes the shape, so use a version without it.
- **The logo reads on the slab.** Act on the contrast warning. Black logos need a light slab or `logo.color`.
- **The blade suits the brand.** A piece of the logo itself (a bar, a leaf, a spark) makes the video feel made for it. Save that piece as its own small SVG, upright, and set `blade.shape`. Its bottom end does the cutting.
- **Thin strokes survive.** Hairline logos vanish until the last cuts: raise `logo.size` and keep `grid` at 128.

## Time and cost

Measured on 2 cores at 30 fps: a 21.5 s, 1080×1080 loop with a dark slab and bar blades took 7.5 minutes; a 12 s loop with a light slab and a custom blade took about 5 minutes, square or portrait. So allow 0.7 to 0.85 s per frame. Time falls roughly in line with more cores, and 60 fps doubles it. Preview first, so there is only one full render.

Work is kept in `.slice-loop/` and reused when the picture settings have not changed:

- Sound changes only (mood, pitch, volume): `make.py sound settings.json` finishes in seconds. Switching between slicing sounds and music moves the cuts onto a beat, so that renders again.
- Any change to the picture, size, fps or timing renders again.
- Delete `.slice-loop/` when the user is happy; it holds only intermediate files.

## If the user wants something no setting covers

Copy the skill's `scripts/` folder into the working folder and change the copy. In `renderer.cpp`: `build()` shapes the slab, cuts, merge and ripple; `blades()` moves the blades; `env()` and `lit()` are the lights and material. `lineT()` there and the matching lines in `sound.py` and `music.py` must stay the same, or the sound drifts from the cuts.

Use logos the user owns or has the right to use. If the idea came from someone else's post, suggest crediting it.
