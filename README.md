# Experimental skills

Agent skills I'm trying out, shared while they're still rough. They may change, break or disappear.

[![skills.sh](https://shieldcn.dev/badge/skills.sh-experimental--skills-111111.svg?variant=default)](https://skills.sh/0xdhrv/experimental-skills)
[![GitHub stars](https://shieldcn.dev/github/stars/0xdhrv/experimental-skills.svg?variant=secondary)](https://github.com/0xdhrv/experimental-skills/stargazers)
[![MIT license](https://shieldcn.dev/github/license/0xdhrv/experimental-skills.svg?variant=secondary)](LICENSE)

```bash
npx skills add 0xdhrv/experimental-skills
```

| [`logo-slice-loop`](#logo-slice-loop) | [`doodle-qr`](#doodle-qr) |
| :---: | :---: |
| <img src=".github/assets/logo-slice-loop.gif" width="260" alt="A glossy black tile is sliced into smaller and smaller blocks until an orange cat logo appears"> | <img src=".github/assets/doodle-qr-pixel.png" width="260" alt="A QR code with a pixel-art cat face drawn in its modules"> |
| Logo in, looping 3D video out | QR codes that are the artwork |

## Skills

### logo-slice-loop

Flying blades slice a slab into finer and finer blocks until your logo appears, then it ripples back to blank and loops. You get a video with slicing sounds, a built-in music track, or your own song with the cuts on its beat.

```bash
npx skills add 0xdhrv/experimental-skills --skill logo-slice-loop
```

Then ask your agent:

> Make the slicing video for logo.svg in marble with a gold logo, portrait, with music.

<img src="skills/logo-slice-loop/assets/finishes.jpg" width="640" alt="The same three-shape logo on 19 slabs: gloss, matte, clay, metal, marble, wood, terrazzo, jelly, pearl, chrome, glass, ice, concrete, carbon, felt, gold, copper, chocolate and porcelain">

- **Materials:** 19 finishes, in any colour, for the slab, logo and blades.
- **Takes:** SVG, PDF, PNG, JPG, app icons, text, emoji or a photo. Plain backgrounds are removed for you.
- **Makes:** MP4, MOV, WebM or GIF, in any shape, and several versions from one settings file.

- **Needs:** `ffmpeg`, a C++ compiler, and Python with numpy, scipy and Pillow. SVGs need `rsvg-convert` or `cairosvg`, and PDFs need poppler. No GPU. Run [`selftest.py`](skills/logo-slice-loop/scripts/selftest.py) to check your setup.
- **Credit:** inspired by [this post from @TrustWallet](https://x.com/TrustWallet/status/2137545100427444358).
- **More:** [skill](skills/logo-slice-loop/SKILL.md) · [all settings](skills/logo-slice-loop/references/settings.md) · [skills.sh](https://skills.sh/0xdhrv/experimental-skills/logo-slice-loop)

### doodle-qr

Draws pixel art, a freehand doodle or your own words into the code itself instead of sticking a logo on top. It can move too: every frame of the GIF opens the same link. It then runs the result through several QR readers with blur, noise and tilt to see how well it scans.

```bash
npx skills add 0xdhrv/experimental-skills --skill doodle-qr
```

Then ask your agent:

> Make a doodle QR code for https://example.com with a sleepy cat.

| Words | Animated | Doodle |
| :---: | :---: | :---: |
| <img src=".github/assets/doodle-qr-text.png" width="210" alt="A QR code with the words scan me maybe? written by hand, surrounded by small blue icons"> | <img src=".github/assets/doodle-qr-draw.gif" width="210" alt="A QR code in which the word hello and a cat draw themselves stroke by stroke"> | <img src=".github/assets/doodle-qr-doodle.png" width="210" alt="A hand-drawn QR code with a doodled cat and the word hello"> |

- **Takes:** a few words, a text pixel grid, SVG, PNG, JPG, a photo of your own sketch, or an animated GIF.
- **Makes:** PNG and SVG, or GIF, WebP and APNG that draw themselves, wobble, bounce, sway or twinkle.
- **Fills the gaps with:** squiggles, hearts, stars, or little icons such as cats, fish and mushrooms.

- **Needs:** Python and the packages in [`requirements.txt`](skills/doodle-qr/scripts/requirements.txt).
- **Before you print or post:** scan it with your own phone, at the final size.
- **Credit:** builds on [QArt by Russ Cox](https://research.swtch.com/qart) and [@rebane2001's doodled QR](https://x.com/rebane2001/status/2137633801539092532).
- **More:** [skill](skills/doodle-qr/SKILL.md) · [examples](skills/doodle-qr/examples) · [skills.sh](https://skills.sh/0xdhrv/experimental-skills/doodle-qr)

## Install options

| To | Run |
| --- | --- |
| See what's here without installing | `npx skills add 0xdhrv/experimental-skills --list` |
| Install for every project | add `-g` |
| Install for one agent | add `-a claude-code` |
| Get the latest versions | `npx skills update` |

Skills can run commands on your machine, so read a skill's `SKILL.md` and scripts before you install it.

## Feedback

Something broke, or you made something good with one of these? [Open an issue](https://github.com/0xdhrv/experimental-skills/issues) or tell me on X at [@0xdhrv](https://x.com/0xdhrv).

## License

[MIT](LICENSE), unless a skill's folder has its own license.
