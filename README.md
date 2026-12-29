# Experimental skills

Agent skills I'm trying out, shared while they're still rough. They may change, break or disappear.

## Skills

| Skill | What it does |
| --- | --- |
| [`doodle-qr`](skills/doodle-qr) | Makes QR codes that are the artwork, as pixel art or freehand doodles, and checks they still scan. Needs Python and the packages in its `requirements.txt`. |
| [`logo-slice-loop`](skills/logo-slice-loop) | Turns a logo into a looping 3D video where blades slice a glossy slab until the logo appears, with synced sound. Inspired by [this post from @TrustWallet](https://x.com/TrustWallet/status/2137545100427444358). Needs `ffmpeg`, a C++ compiler, and Python with numpy, scipy and Pillow. |

## Install

These commands use the [`skills`](https://github.com/vercel-labs/skills) CLI.

```bash
# See what's here
npx skills add 0xdhrv/experimental-skills --list

# Pick skills interactively
npx skills add 0xdhrv/experimental-skills

# Install one skill
npx skills add 0xdhrv/experimental-skills --skill logo-slice-loop
```

Add `-g` to install for every project instead of the current one.

Skills can run commands on your machine, so read a skill's `SKILL.md` and scripts before you install it.

## Layout

Each skill is a folder in `skills/`:

```
skills/
└── my-skill/
    ├── SKILL.md      required
    ├── scripts/      optional
    └── references/   optional
```

`SKILL.md` starts with a name that matches the folder and a description of when to use it:

```markdown
---
name: my-skill
description: What it does and when an agent should use it.
---
```

## License

[MIT](LICENSE), unless a skill's folder has its own license.
