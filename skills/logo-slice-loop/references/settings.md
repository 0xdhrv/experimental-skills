# Settings

Only `logo.file` or `logo.text` is required. Leave out anything you don't change. A wrong name or value stops with a message that says what is allowed. File paths are relative to the settings file.

Contents: [Logo](#logo) · [Slab, background, blade](#slab-background-blade) · [Finishes](#finishes) · [Timing and camera](#timing-and-camera) · [Sound and music](#sound-and-music) · [Output](#output) · [Variants](#variants) · [Starting points](#starting-points)

## Logo

| Setting | Default | What it does |
|---|---|---|
| `logo.file` | none | SVG, PDF, AI, EPS, PNG, JPG, WebP, GIF (first frame), ICO, ICNS, TIFF, BMP. PDF and AI use page 1. Bitmaps should be 1000 px or more. |
| `logo.text` | none | Words or an emoji instead of a file. `\n` starts a new line. |
| `logo.font` | null | An installed family name, or the path of a .ttf or .otf. Bold is used when the font has it. |
| `logo.mode` | relief | `relief` raises the logo's shape. `picture` prints a whole image across the slab, with no shape needed: photos, album covers, screenshots, artwork. It is cropped square from the centre. |
| `logo.size` | 0.61 | Longest side as a share of the slab, 0.1 to 0.95. Wide wordmarks: about 0.78. |
| `logo.color` | null | `#RRGGBB` paints the whole logo one colour. |
| `logo.material` | gloss | See Finishes. |
| `logo.relief` | 0.075 | How far the logo rises, 0 to 0.2. |
| `logo.cutout` | auto | auto removes a plain or evenly graded background when the file has no transparency. true forces it, false forbids it. |
| `logo.holes` | true | When cutting out, also open enclosed areas in the background colour (the inside of an O). Use false if the logo has details in that same colour. |
| `logo.tile` | auto | An app icon on a rounded tile: auto makes the slab the tile and raises only the art inside. `keep` raises the whole icon. `remove` does the same as auto, but stops if no tile is found. |
| `logo.trim` | true | Crop empty margins before centring. Use false to keep the file's own optical centring. |

## Slab, background, blade

| Setting | Default | What it does |
|---|---|---|
| `slab.color` | auto | `#RRGGBB`. The flat, lit top face shows exactly this colour. auto: the icon's tile colour, else the finish's own colour, else black, or off-white under a dark logo. |
| `slab.material` | gloss | See Finishes. |
| `slab.corner` | 0.54 | Corner radius, 0.06 (nearly square) to 0.98 (round). |
| `slab.gloss` | 1.0 | Strength of reflections, 0 to 2. |
| `background` | auto | `#RRGGBB`, or auto for a light tint of the brand colour. |
| `blade.color` | auto | `#RRGGBB`, or auto for the logo's main colour. |
| `blade.shape` | bar | `bar`, `logo` (the logo's own silhouette), or any image file the logo accepts. Its bottom end cuts; wide art is turned lengthwise. Shapes 2 to 3 times longer than wide read best. |
| `blade.material` | gloss | See Finishes. |
| `blade.scale`, `blade.thickness` | 1.0, 0.026 | 0.3 to 1.6, and 0.008 to 0.08. |

## Finishes

For `slab.material`, `logo.material` and `blade.material`, in any mix. `assets/finishes.jpg` shows all of them; show it to a user who is choosing. Grain, veins and chips run through the block, so cut faces show them.

| Finish | Look | Own colour |
|---|---|---|
| `gloss` | Lacquered, crisp highlights | #1E1D1E |
| `matte` | Soft, wide highlights | #1E1D1E |
| `porcelain` | White gloss | #F6F5F1 |
| `chocolate` | Dark brown, satin | #4B2A1C |
| `clay` | Dry, slightly dimpled | #F2EDE4 |
| `felt` | Woolly fibres, soft edges | #3F6B57 |
| `metal` | Brushed steel | #C6C8CD |
| `gold`, `copper` | Brushed, warm | #E3B04B, #D08A66 |
| `chrome` | Polished, with a horizon in the reflection | #D5D8DD |
| `carbon` | Woven fibre under lacquer | #2A2B2E |
| `marble` | Veins, darker on light slabs and lighter on dark ones | #ECEAE5 |
| `concrete` | Speckled, with small pits | #B4B2AD |
| `terrazzo` | Stone chips, some tinted with the blade colour | #E8E3D9 |
| `wood` | Grain and fibres | #C99663 |
| `jelly` | Glowing edges, wet highlights | #F7B7C6 |
| `glass` | Clear and lightly tinted; the background shows through | #CFE6E4 |
| `ice` | Cloudy, with white cracks | #BFDDEE |
| `pearl` | Shifting pastel sheen | #EDEAF1 |

- On the slab, the finish's own colour is used while `slab.color` is auto. Any finish takes any colour: `"material": "marble", "color": "#1B1B1F"` is black marble, `"material": "felt", "color": "#FF6363"` is red felt.
- On the logo, `gold`, `copper`, `chocolate` and `porcelain` also set the colour while `logo.color` is empty. Other finishes keep the logo's colours. Blades work the same way.
- Flat faces match the requested colour exactly on gloss, matte, porcelain, chocolate and clay. Patterned and reflective finishes average close to it; pearl drifts, and glass mixes with the background.
- Busy finishes (wood, terrazzo, marble, carbon) need a logo in a strong, different colour.
- Good pairs: gold on dark marble, porcelain on wood, chrome on carbon, any brand colour on concrete or clay.

## Timing and camera

| Setting | Default | What it does |
|---|---|---|
| `timing.speed` | 1.0 | Cutting speed, 0.3 to 3. 1.5 is snappy, 0.7 is slow. |
| `timing.duration` | null | Total seconds, 4 to 90. Overrides speed. Exact with foley sound; with music, the closest length that stays on the beat. |
| `timing.hold` | 2.7 | Seconds the finished logo stays. |
| `timing.loop` | true | false ends on the logo, with no ripple reset. |
| `grid` | 128 | Finest blocks per side: 4, 8, 16, 32, 64 or 128. Lower is chunkier, shorter and faster to render. |
| `camera.tilt` | 24 | Degrees from straight above, 0 to 38. |
| `camera.sway` | 1.0 | Slow camera drift. 0 locks it. |
| `camera.zoom` | 1.0 | 0.5 to 1.6. |

## Sound and music

| Setting | Default | What it does |
|---|---|---|
| `sound.enabled` | true | false makes a silent video. |
| `sound.style` | foley | `foley`: slicing, pop and droplet sounds. `music`: a built-in electronic track composed from the timeline. `both`: music with the slicing sounds quietly under it. |
| `sound.file` | null | The user's own track (MP3, WAV, M4A, FLAC, or the sound of a video). It replaces the built-in music. With `style` `both`, the slicing sounds stay under it. |
| `sound.bpm` | null | Tempo of that track, 50 to 220. Leave empty to detect it. Set it when the output says the beat is unclear. |
| `sound.start` | 0 | Look for the first downbeat from this second on, to pick the best part of the song. |
| `sound.mood` | bright | Built-in music: `bright` (major) or `moody` (minor). |
| `sound.volume` | 1.0 | 0 to 1.4. |
| `sound.pitch` | 1.0 | 0.5 (heavy) to 2 (light). Changes the foley, and the key of the built-in music. Does not affect the user's track. |

With any music, every round of cuts starts on the beat, the logo pops up on a bar line and the loop is whole bars. A round lasts 1, 2 or 4 beats, so the built-in track stays between about 84 and 146 BPM at any speed. Speed, hold and duration are therefore rounded to the nearest fit; the preview prints the tempo and length. Beat detection suits music with a steady drum. For rubato, live or beatless tracks, set `sound.bpm` or use foley.

## Output

| Setting | Default | What it does |
|---|---|---|
| `output.file` | logo-slice-loop.mp4 | .mp4, .mov, .webm or .gif. GIFs are silent and at most 540 px. |
| `output.width`, `output.height` | 1080 | Even numbers up to 3840. The slab is sized by the shorter side. |
| `output.fps` | 30 | 60 is smoother and takes twice as long. |
| `output.samples` | 6 | Edge and motion-blur quality, 1 to 8. |
| `output.crf` | 16 | Compression: lower is larger and cleaner. |

## Variants

Several versions from one file. Each variant holds only what differs, and its name is added to the file name.

```json
{
  "logo": { "file": "logo.svg" },
  "output": { "file": "launch.mp4" },
  "variants": {
    "white": { "background": "#F4F4F2", "slab": { "color": "#161616" } },
    "black": { "background": "#0E0E0F", "slab": { "color": "#F1F1EF" } },
    "story": { "output": { "height": 1920 } }
  }
}
```

`preview` makes one picture with all of them side by side. `--only story` runs one.

## Starting points

- **Short social clip:** `"grid": 32, "timing": {"duration": 10, "hold": 2}`
- **Story or reel:** `"output": {"width": 1080, "height": 1920}, "camera": {"zoom": 0.95}`
- **Intro sting that ends on the logo:** `"grid": 16, "timing": {"loop": false, "speed": 1.4, "hold": 2}`
- **With built-in music:** `"sound": {"style": "music"}, "timing": {"speed": 1.1}` gives 112.5 BPM and a 21.3 s loop.
- **Black and white with one brand colour:** the variants example, plus `logo.color` and `blade.color` in the brand colour.
- **Dark scene:** `"background": "#17181C"` with a coloured slab. A black slab on a dark background loses its edges.
- **Inverted:** slab in the brand colour, `logo.color` and `blade.color` white.
