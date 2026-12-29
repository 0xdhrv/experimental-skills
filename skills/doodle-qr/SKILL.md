---
name: doodle-qr
description: Make QR codes that ARE the artwork, as pixel art or freehand doodles, still or animated (GIF, WebP, APNG), and prove they still scan. Use whenever the user wants a custom, artistic, cute, hand-drawn, doodled, pixel-art, branded or "QArt"-style QR code, wants a picture, face, logo, handwriting or their own sketch turned into or hidden inside a QR code, wants words or a message handwritten inside a QR code, wants a moving, animated or GIF QR code, or asks for a QR code that doesn't look boring, even if they only say "make a nice QR for my link". Also use to check whether a stylised or animated QR code actually decodes.
---

# Doodle QR

Two tricks combined, so the drawing is part of the code rather than a sticker on top of it:

1. **Choose the bits** ([QArt, Russ Cox](https://research.swtch.com/qart)). A short link leaves most of the symbol's data unused. The script solves for unused bits that make modules match the picture, with real error-correction bytes. No errors are introduced.
2. **Only centres count** ([doodled QR, @rebane2001](https://x.com/rebane2001/status/2137633801539092532)). Scanners read a spot in the middle of each module. Ink may wander anywhere as long as it covers the dark centres and avoids the light ones.

Your job is the drawing and the taste. `scripts/doodleqr.py` handles the maths, touch-ups and scan testing.

## Setup

```bash
pip install -r <skill>/scripts/requirements.txt    # add --break-system-packages if pip asks
```

`pyzbar` is an optional second reader; if `libzbar` is missing the script carries on without it.

## Workflow

1. **Get the exact payload.** Never guess or "tidy" a link; a wrong QR gets printed. Shorter is better: every byte saved is a byte of art. If no link was given, ask for it. Everything else (subject, style, colours) you can choose and say so.
2. **Pick a style.** `pixel` for sprites, icons, logos, photos. `doodle` for line art, anything that should look drawn by a person. Just words? Use `--text` and skip the drawing. Unclear? Make one of each.
3. **Draw the art** (below), or use the user's file.
4. **Run `make`**, then **open the PNG and look at it**. The report proves it scans, not that it looks good. Expect two or three rounds: nudge the art, change marks or colour, try another `--rotate`.
5. **Deliver** the PNG and SVG (the SVG is for print), or the GIF for animations, using the reporting rules at the end.

```bash
S=<skill>/scripts/doodleqr.py
python3 $S guide --version 5 -o guide.png       # map: where you can draw
python3 $S make --data https://example.com --text "hi! come say hello" --noise "#1e3a8a" -o qr.png
python3 $S make --data https://example.com --art cat.txt --style pixel --module round --noise "#7a3b0c" -o qr.png
python3 $S make --data https://example.com --art hello.svg --style doodle --version 5 --marks mixed --noise "#1e3a8a" -o qr.png
python3 $S make --data https://example.com --art hello.svg --style doodle --version 5 --motion draw -o qr.gif
python3 $S check photo.png --expect https://example.com
```

`make` exits 0 = good, 1 = not valid (never deliver it), 2 = decodes but fragile (improve it first).

## Handwritten words (`--text`)

`--text "..."` letters the words by hand, wraps them round the corner squares, and picks the symbol size and the largest lettering that fits. Leftover space fills with little icons.

- **Keep it short.** One to four words look best; about 40 characters is comfortable. More words means a bigger symbol and smaller modules. Use a newline to force a line break.
- Letters, digits and common punctuation are built in, plus a heart. Accents are dropped (the report says so) and other scripts are refused: draw those as an SVG instead.
- `--text-size 1|1.5|2|2.5|3` and `--version` override the automatic fit. `--seed` changes the wobble and the icons.
- `--motion draw` writes the words out stroke by stroke. `--motion boil` makes them wobble.

## Icon filler (`--marks icons`)

The default with `--text`, and available for any doodle. Large icons go into empty space before solving, and small ones replace single leftover modules. Large icons the code cannot draw cleanly are dropped, because patched-up solid shapes scan badly, so how many survive varies: try a few `--seed` values and choose. `--icons cat,paw,fish` limits the set to a theme; an unknown name lists them all.

## Drawing pixel art (`--style pixel`)

Write a text grid, one character per module. Colours go in header lines, then a blank line, then rows:

```
r: #c1121f
p: #ff8fab

.###...###.
#rrr#.#rrr#
#rppr#rrrr#
```

`#` ink, `.` paper that should stay clean, space or `?` don't care (gives the solver freedom). See `examples/cat.txt`.

- **Size.** 15-21 modules wide sits well in the centre of version 5-7. Without `--version` the script grows the symbol until the art clears the corner squares. `--scale 2` doubles chunky sprites.
- **Every colour ends up as clearly dark or clearly light**, because that is what a module is. Mid-tones are pushed to pastels or deep shades, so pick colours already at one end: cream, blush, mint / maroon, navy, forest. A strong black outline carries the shape.
- **Large deep fill touching a black outline** (a red heart) may get deepened, because readers threshold locally and would see the fill as light. To keep the hue, set `--ink` to a shade close in brightness to the fill (`#8f0d18` outline round a `#c1121f` heart) instead of black.
- PNG/JPG/SVG also work: images up to 64px are used pixel for pixel, larger ones are resampled to `--art-width`. For photos use `--dither` with a big symbol (`--version 9` or more, `--art-width` equal to its size, 17 + 4 x version). Crop tight and raise contrast first; faces need size.

## Drawing doodles (`--style doodle`)

Write an SVG whose viewBox is the module grid: version V is N = 17 + 4V, so `viewBox="0 0 37 37"` for version 5. Run `guide` first and keep out of the red corners. See `examples/hello-cat.svg`.

- **Put straight strokes on half coordinates** (x or y = 10.5, 14.5). That runs through the middle of a module. A line on a whole number straddles two columns and gets nibbled on both sides.
- **Stroke width 0.8-1.1**, round caps and joins, no fill. Thinner misses centres; thicker floods neighbours and collects holes.
- **Your own handwriting** (instead of `--text`) needs letters 4+ modules tall, about 1 module clear between strokes, and small counters (e, a, o) at least 2 modules wide.
- **Draw like a person**: curves, slight tilt, uneven lengths. Leave air round the subject; the solver keeps empty space near and inside the art cleanest and pushes leftovers outwards.
- The **row and column at 6.5** (timing, blue on the guide) always alternate dots. Fit art between them or let a line follow them. The right edge holds the link itself and can never be changed, so keep art out of it.
- `--marks` sets how leftover dark modules are drawn: `scribble` (pen squiggles, default), `mixed`, `dots`, `hearts`, `stars`, `flowers`, `icons`, or `--mark-path "<svg path>"` for a themed one, drawn within -1..1 and solid at its centre. Keep it a simple silhouette (leaf, drop, bolt); fine detail like paw toes turns to mush.
- `--noise` in a second deep colour is the strongest trick for making the drawing stand out. Keep its luma under 0.30: `#1e3a8a`, `#7a1240`, `#14532d`, `#7a3b0c`.
- `--finders sketch|round|square`, and `--seed` for a different wobble.
- **User's own sketch or photo of one**: `--ink-only` removes paper and shadows and recolours the ink. Position with `--place x,y,width` in modules.

Both styles: `--rotate 90|180|270` moves the empty corner while the art stays upright, useful when the drawing needs a particular corner. QR codes scan at any angle.

## Animating it (GIF, WebP, APNG)

Every frame is solved as its own complete QR code for the **same** payload, so the picture moves and the scanned value never changes. Pick the format with the output extension: `.gif` works everywhere, `.webp` is smaller, `.apng` keeps full colour. A still `.png` and `.svg` of the best frame are written too; use those for print.

**From one drawing**, add `--motion`:

| `--motion` | Effect | Works with |
|---|---|---|
| `boil` | hand-drawn line wobble; safest to scan, since all frames share one QR pattern | doodle |
| `draw` | the drawing appears stroke by stroke (top to bottom for pixel art), then holds | SVG doodle, pixel |
| `bounce`, `sway` | hop, or tilt / side-step | both |
| `twinkle` | art stays still while the code around it sparkles | both |

**From several frames** (blinks, walk cycles, anything custom):
- Pixel grid: put frames in one `.txt`, separated by a line of `---`. Repeat a frame to hold it. See `examples/cat-blink.txt`.
- Doodle: one SVG per frame, `--art a.svg b.svg c.svg`.
- An existing animated GIF/WebP: pass it as `--art`. Up to 24 frames are kept unless `--frames` says otherwise.

Tuning: `--frames`, `--fps` (capped at 12), `--amount` for the strength of boil, bounce and sway.

What makes a good one:
- **Move little, hold long.** Any change to the art reshuffles some of the modules around it, because the error-correction bytes must be recomputed. That flicker is kept to the outer areas; it can't be removed (only `boil` avoids it). Small motions such as a blink look calmest, and 4-8 fps gives cameras time.
- For `draw`, order the SVG the way a hand would draw it. Separate strokes with an absolute `M`.
- Look at several frames, not just the poster: extract them with Pillow and view a sheet.
- `--carrier fragment` is refused, since each frame would scan as a different link.

In the report, `frames_that_decode` must be all of them (tested on frames read back out of the finished file), and `scan_tests (worst frame)` is the weakest one. `caught_mid_change` is for information only: a camera that lands between two frames usually fails that shot and reads the next.

An animation only lives on screens. Remind the user that some apps flatten GIFs to one frame or recompress them to video; the first still works, the second should be re-checked. `check file.gif --expect ...` tests every frame.

## Where the art bits hide (`--carrier`)

| | `padding` (default) | `fragment` |
|---|---|---|
| Scans as | exactly the link given | link + `#` + long number |
| Hidden in | filler bytes after the end-of-message marker | the digits |
| Trade-off | The standard prescribes fixed filler bytes. Readers ignore them, but a strict print verifier may complain | Fully standard, but the number shows, and it breaks sites that route on `#` |

Use `padding` unless the user needs strict conformance (packaging, certification). `fragment` is for URLs without a `#` only, never for Wi-Fi, vCard or plain text.

## Shorter links with `--compact`

Stores `https://example.com/Path` as `HTTPS://EXAMPLE.COM/Path`. Capitals take a third less room, which leaves more bits for art. It opens the same page, since schemes and domains ignore case, and the path is left exactly as given. The phone may show the domain in capitals, so tell the user you used it. Worth it at version 5 and below or with a long domain. Does nothing to payloads that are not plain web links.

## If it scans badly

Read `scan_tests` and `notes` in the report, then in this order:

1. Fails with colour but fine without: deepen `--noise`, lighten fills. Raising `--light-min` to 0.92 does the latter globally.
2. Fails when small or blurry: lower `--version`, or thin out crowded strokes; for doodles try `--dot 0.36`.
3. Payload too long: shorten the link, or add `--compact` (below).
4. `--spend` above 0 lets art use up error correction. It gains little and costs reliability, so leave it at 0.

`opencv` failing on doodles is expected: it averages whole cells instead of reading centres. `zxing` and `zbar` are the ones that count. Don't invert colours (light on dark) or crop the white margin; both break phones.

## Reporting back

Say what link it opens, and how it did on the stress test in plain words. These are software readers, so do not claim it was tested on a phone: ask the user to scan it with theirs before printing or posting, at the final size. For print, suggest at least 3 cm wide, more for version 7 and up.
