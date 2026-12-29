# Settings

Only `logo.file` is required. Leave out anything you don't change. Unknown names and out-of-range values stop with a message that says what is allowed. File paths are relative to the settings file.

| Setting | Default | What it does |
|---|---|---|
| `logo.file` | none | SVG, or a PNG with transparency (1000 px or more on its long side). Multi-colour art keeps its colours. |
| `logo.size` | 0.61 | Longest side as a share of the slab, 0.1 to 0.9. Wide wordmarks: about 0.78. |
| `logo.color` | null | `#RRGGBB` paints the whole logo one colour. |
| `logo.trim` | true | Crop empty margins before centring. Use false to keep the file's own optical centring. |
| `logo.relief` | 0.075 | How far the logo rises, 0 to 0.2. |
| `slab.color` | #1E1D1E | Slab colour as seen on screen. |
| `slab.corner` | 0.54 | Corner radius, 0.06 (nearly square) to 0.98 (round). |
| `slab.gloss` | 1.0 | 0 is matte, 2 is wet. |
| `background` | auto | `#RRGGBB`, or auto for a light tint of the logo's main colour. |
| `blade.color` | auto | `#RRGGBB`, or auto for the logo's main colour. |
| `blade.shape` | bar | `bar`, or an SVG/PNG silhouette. Draw it upright: its bottom end is the one that cuts. Shapes 2 to 3 times taller than wide read best. |
| `blade.scale` | 1.0 | 0.3 to 1.6. |
| `blade.thickness` | 0.026 | 0.008 to 0.08. |
| `timing.speed` | 1.0 | Cutting speed. 1.5 is snappy, 0.7 is slow. |
| `timing.duration` | null | Total seconds, 4 to 90. Overrides speed: the cuts are fitted in, hold and reset keep their length. |
| `timing.hold` | 2.7 | Seconds the finished logo stays. |
| `timing.loop` | true | false ends on the logo, with no ripple reset. |
| `grid` | 128 | Finest blocks per side: 4, 8, 16, 32, 64 or 128. Lower is chunkier, shorter and faster to render. |
| `camera.tilt` | 24 | Degrees from straight above, 0 to 38. |
| `camera.sway` | 1.0 | Slow camera drift. 0 locks it. |
| `camera.zoom` | 1.0 | 0.5 to 1.6. |
| `output.file` | logo-slice-loop.mp4 | Where the video goes. |
| `output.width`, `output.height` | 1080 | Even numbers up to 3840. The slab is sized by the shorter side. |
| `output.fps` | 30 | 60 is smoother and takes twice as long. |
| `output.samples` | 6 | Edge and motion-blur quality, 1 to 8. |
| `output.crf` | 16 | Compression: lower is larger and cleaner. |
| `sound.enabled` | true | false makes a silent video. |
| `sound.style` | foley | `foley`: slicing, pop and droplet sounds. `music`: a short electronic track composed from the timeline. `both`: the track with the slicing sounds quietly under it. |
| `sound.mood` | bright | For music: `bright` (major) or `moody` (minor). |
| `sound.volume` | 1.0 | 0 to 1.4. |
| `sound.pitch` | 1.0 | 0.5 (heavy) to 2 (light). For music, this moves the key. |

## How music changes the timing

With `music` or `both`, one halving of the blocks lasts two beats, the logo pops up on a downbeat, and the loop is a whole number of bars. So `timing.speed`, `hold` and `duration` are rounded to the nearest fit, and the preview prints the tempo and final length. Switching between `foley` and `music` therefore renders the picture again; changing mood, pitch or volume does not.

## Starting points

- **Short social clip:** `"grid": 32, "timing": {"duration": 10, "hold": 2}`
- **Story or reel:** `"output": {"width": 1080, "height": 1920}, "camera": {"zoom": 0.95}`
- **Intro sting that ends on the logo:** `"grid": 16, "timing": {"loop": false, "speed": 1.4, "hold": 2}`
- **Black and white with one brand colour:** `"background": "#F4F4F2"`, slab `#161616`, `logo.color` and `blade.color` in the brand colour. Swap the first two for the dark version.
- **With music:** `"sound": {"style": "music"}, "timing": {"speed": 1.1}` gives 112.5 BPM and a 21.3 s loop.
- **Dark scene:** `"background": "#17181C"` with a coloured slab. A black slab on a dark background loses its edges.
- **Inverted:** slab in the brand colour, `logo.color` and `blade.color` white.
- **Soft clay look:** light slab such as `#F2F0EC`, `"gloss": 0.5`
