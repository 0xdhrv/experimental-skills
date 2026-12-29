"""When everything happens. The renderer, the foley and the music all read their times from here."""
import math

LEVELS = {4: 4, 8: 6, 16: 8, 32: 10, 64: 12, 128: 14}
BPM = (84, 146)  # tempos that still sound like music


def starts(levels, t0, gap, stagger):
    """Start time of every blade: starts[level][line]. Lines of a level are staggered into a diagonal."""
    out = []
    for L in range(levels):
        m = 1 << (L // 2)
        row = []
        for i in range(m):
            f = i / (m - 1) if m > 1 else 0
            if (L // 2) % 2 == L % 2:
                f = 1 - f
            row.append(t0 + gap * L + (0 if m == 1 else 2 / 3 if m == 2 else 1) * stagger * f)
        out.append(row)
    return out


def plan(cfg, w, h, track=None):
    """Return (timeline, notes). `track` is {bpm} for the user's own music."""
    levels, notes, T, fps = LEVELS[cfg["grid"]], [], cfg["timing"], cfg["output"]["fps"]
    reach = max(1.95, 1.42 * max(w, h) / min(w, h) / cfg["camera"]["zoom"] + .5)

    def at(speed):
        v, gap = 2.35 * speed, 1.17 / speed
        t0 = (.15 * 2.35 + reach - 1.95) / v
        merge = t0 + gap * (levels - 1) + .55 / speed + 3.0 / v - .2 / speed
        ripple = merge + .4 + T["hold"]
        return dict(t0=t0, gap=gap, stagger=.55 / speed, velocity=v, t_merge=merge, t_ripple=ripple, duration=ripple + 1.4 if T["loop"] else ripple)

    speed, want = T["speed"], T["duration"]
    if want:  # solve the cutting speed; hold and reset keep their own length
        rest = at(1)["duration"] - at(1)["t_merge"]
        speed = at(1)["t_merge"] / max(want - rest, .01)
        if want - rest < 2 and not musical(cfg):
            raise ValueError(f"timing.duration {want} s leaves no time to cut: shorten timing.hold or allow at least {rest + 2:.1f} s")
    if musical(cfg):
        t = on_the_beat(at, T, speed, want, track)
        notes.append(f"music: {60 / t['beat']:.1f} BPM, one round of cuts every {t['step']} beat{'s' if t['step'] > 1 else ''}, {round(t['duration'] / t['beat'])} beats")
    else:
        t = at(speed)
    if want and speed > 2.6:
        notes.append(f"warning: {want:g} s is short for a {cfg['grid']} grid. A coarser grid ({'32 or 16' if cfg['grid'] > 32 else '16 or 8'}) will read better.")
    # whole frames, so picture and sound end together at any frame rate
    frames = max(1, round(t["duration"] * fps))
    k = frames / fps / t["duration"]
    if not track:
        t = {a: (b / k if a == "velocity" else b * k if isinstance(b, float) else b) for a, b in t.items()}
    t["duration"] = frames / fps
    if want and abs(t["duration"] - want) > .3:
        notes.append(f"warning: asked for {want:g} s, the closest that stays on the beat is {t['duration']:.1f} s. Change timing.hold or grid, or use foley sound for an exact length.")
    t.update(levels=levels, reach=reach, ripple=int(T["loop"]), frames=frames)
    t["starts"] = starts(levels, t["t0"], t["gap"], t["stagger"])
    return t, notes


def musical(cfg):
    return cfg["sound"]["enabled"] and (cfg["sound"]["style"] != "foley" or bool(cfg["sound"]["file"]))


def on_the_beat(at, T, speed, want, track):
    """A round of cuts lasts 1, 2 or 4 beats, the logo pops on a downbeat, and the loop is whole bars."""
    def fit(beat, step, extra=0):
        t = at(1.17 / (step * beat))
        bite = .95 / t["velocity"]  # from a blade's start until it reaches the slab
        first = max(step, step * math.ceil((t["t0"] + bite) / beat / step - 1e-6))
        shift = first * beat - bite - t["t0"]
        pop = 4 * math.ceil((t["t_merge"] + shift + .13) / beat / 4 - 1e-6)
        hold = T["hold"] / beat
        if T["loop"]:
            reset = math.ceil(1.2 / beat)
            total = 4 * (max(math.ceil((pop + 2 + reset) / 4), round((pop + hold + reset) / 4)) + extra)
            ripple = total - reset
        else:
            reset, total = 0, pop + max(4, 4 * (round(hold / 4) + extra))
            ripple = total
        return dict(t, t0=first * beat - bite, stagger=min(1.0, step * .375) * beat, t_merge=pop * beat - .15, t_ripple=float(ripple * beat), duration=float(total * beat),
                    beat=beat, step=step, first_cut=first * beat, pop=float(pop * beat), held=(ripple - pop) * beat)

    # built-in music: a beat is a whole number of 30ths, so 15 fps drafts, 30 and 60 fps share one timeline
    beats = [60 / track["bpm"]] if track else [k / 30 for k in range(math.ceil(1800 / BPM[1]), int(1800 / BPM[0]) + 1)]
    steps = (1, 2, 4, 8) if track else (1, 2, 4)
    if want:
        opts = [fit(b, s, e) for b in beats for s in steps for e in (0, 1)]
        opts = [o for o in opts if o["gap"] > .36] or opts
        return min(opts, key=lambda t: abs(t["duration"] - want) + .25 * abs(t["held"] - T["hold"]) + .15 * abs(math.log2(t["gap"] / 1.17)) + .05 * abs(60 / t["beat"] - 112) / 28)
    gap = 1.17 / speed
    return min((fit(b, s) for b in beats for s in steps), key=lambda t: abs(math.log2(t["gap"] / gap)) + .001 * abs(60 / t["beat"] - 112) / 28)
