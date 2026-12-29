# Experimental skills

Agent skills I'm trying out, shared while they're still rough. They may change, break or disappear.

No skills are published yet.

## Install

These commands use the [`skills`](https://github.com/vercel-labs/skills) CLI and will work once the first skill lands.

```bash
# See what's here
npx skills add 0xdhrv/experimental-skills --list

# Pick skills interactively
npx skills add 0xdhrv/experimental-skills

# Install one skill
npx skills add 0xdhrv/experimental-skills --skill <name>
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
