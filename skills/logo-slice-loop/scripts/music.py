"""A short electronic track composed from the video's own timeline.

One halving of the blocks lasts two beats, so every cut lands on the beat. The arrangement mirrors the picture:
the arpeggio subdivides as the grid does, each blade plucks a note, the logo pops up on a downbeat, and the
ripple washes the mix back into the opening bar.
"""
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

SR = 48000
# chords as semitones above the key; one per two bars, the last pair builds tension
CHORDS = {
    "bright": [(0, 4, 7, 11, 14), (-3, 0, 4, 7, 11), (-7, -3, 0, 4, 7), (-5, 0, 2, 7, 9)],
    "moody": [(0, 3, 7, 10, 14), (-4, 0, 3, 7, 10), (-9, -5, -2, 3, 5), (-2, 3, 5, 8, 12)],
}
HOME = {"bright": (0, 4, 7, 11, 14), "moody": (0, 3, 7, 10, 14)}


def make(path, p, volume=1.0, pitch=1.0, mood="bright", seed=7):
    beat = p["beat"]
    n = round(SR * p["duration"])
    beats = round(p["duration"] / beat)
    first, pop, rip = (round(p[k] / beat) for k in ("first_cut", "pop", "t_ripple"))
    last = first + 2 * int(p["levels"])
    rng = np.random.default_rng(seed)
    key = 62 + 12 * np.log2(pitch)  # D
    buses = {k: np.zeros((n + SR * 4, 2)) for k in ("pad", "bass", "arp", "drum", "fx")}

    def hz(semi):
        return 440 * 2 ** ((key + semi - 69) / 12)

    def filt(x, f, kind="low", order=2):
        return sosfilt(butter(order, f, kind, fs=SR, output="sos"), x, axis=0)

    def add(bus, t, x, g=1.0, pan=0.0):
        i = max(0, round(t * SR))
        b = buses[bus]
        x = x[: max(0, len(b) - i)]
        if x.ndim == 2:
            b[i:i + len(x)] += x * g
        else:
            a = (np.clip(pan, -1, 1) + 1) * np.pi / 4
            b[i:i + len(x), 0] += x * g * np.cos(a) * 1.414
            b[i:i + len(x), 1] += x * g * np.sin(a) * 1.414

    def ax(sec):
        return np.arange(round(sec * SR)) / SR

    def chord(b):
        if b >= pop:
            return HOME[mood]
        c = CHORDS[mood]
        return c[min(len(c) - 1, int(b / pop * len(c)))]

    def pluck(semi, bright, sec=.7):  # soft FM mallet
        t, f = ax(sec), hz(semi)
        mod = np.sin(2 * np.pi * f * 2 * t) * bright * np.exp(-t * 22)
        tick = np.sin(2 * np.pi * f * 5.02 * t) * .12 * bright * np.exp(-t * 45)
        fade = np.minimum(1, (sec - t) / .03)
        return (np.sin(2 * np.pi * f * t + mod) * np.exp(-t * 7.5) + tick) * np.minimum(1, t * 700) * fade

    # ---- pad: detuned saws whose filter opens as the picture sharpens
    b = 0
    while b < beats:
        e = b + 1
        while e < beats and chord(e) == chord(b) and e != pop:
            e += 1
        t = ax((e - b) * beat + .5)
        env = np.minimum(1, t / .18) * np.clip(((e - b) * beat + .5 - t) / .5, 0, 1)
        st = np.zeros((len(t), 2))
        for s in chord(b):
            for k, d in enumerate((-.09, -.03, .04, .1)):
                ph = (hz(s + d) * t + rng.random()) % 1
                st[:, k % 2] += 2 * ph - 1
        add("pad", b * beat, st * env[:, None], .042)
        b = e
    pad = buses["pad"]
    tt = np.arange(len(pad)) / SR / beat
    cut = np.interp(tt, [0, first, last, pop - .05, pop, rip, rip + 1.6, beats, beats + 9], [420, 460, 2600, 3400, 5200, 4200, 700, 420, 420])
    out, z, hop = np.zeros_like(pad), np.zeros((2, 2)), 512
    for i in range(0, len(pad), hop):  # moving low-pass
        a = np.exp(-2 * np.pi * cut[i] / SR)
        y = pad[i:i + hop]
        for s in range(2):
            y, zz = lfilter([1 - a], [1, -a], y, axis=0, zi=z[s][None])
            z[s] = zz[0]
        out[i:i + hop] = y
    buses["pad"] = filt(out, 130, "high")

    # ---- arpeggio: the note grid halves with the blocks, up to sixteenths
    pat = [0, 2, 4, 1, 3, 2, 4, 3]
    k = 0
    for L in range(int(p["levels"])):
        div = min(8, 2 ** (L // 2))  # notes per two beats
        for i in range(div):
            b = first + 2 * L + i * 2 / div
            c = chord(b)
            s = c[pat[k % 8] % len(c)] + (12 if (k // 8) % 2 and L > 3 else 0)
            add("arp", b * beat, pluck(s + 12, .7 + 1.1 * L / p["levels"]), (.17 + .07 * L / p["levels"]) * (1.15 if i == 0 else .8), .45 * np.sin(k * 1.9))
            k += 1
    # ---- one note per blade, panned to its line, at the moment it bites
    for L in range(int(p["levels"])):
        m = 1 << (L // 2)
        idx = np.unique(np.linspace(0, m - 1, min(m, 10)).round().astype(int))
        for i in idx:
            f = i / (m - 1) if m > 1 else 0
            order = 1 - f if (L // 2) % 2 == L % 2 else f  # as lineT() in renderer.cpp
            t = p["first_cut"] + p["gap"] * L + (0 if m == 1 else 2 / 3 if m == 2 else 1) * p["stagger"] * order
            c = chord(first + 2 * L)
            deg = round((order if L % 2 == 0 else 1 - order) * (min(m, 10) - 1))
            s = c[deg % 5] + 12 * (deg // 5) + 24
            pan = (-1 + (2 * i + 1) / m) * .8 if L % 2 == 0 else 0
            add("arp", t, pluck(s, 1.3, .5), .24 / len(idx) ** .45, pan)

    # ---- drums and bass
    t = ax(.38)
    kick = np.sin(2 * np.pi * np.cumsum(47 + 120 * np.exp(-t * 38)) / SR) * np.exp(-t * 9) * np.minimum(1, t * 900) * np.minimum(1, (.38 - t) / .05)
    kick += filt(rng.standard_normal(len(t)), [1800, 6000], "band") * np.exp(-t * 260) * .25
    t = ax(.22)
    clap = filt(rng.standard_normal((len(t), 2)), [900, 5200], "band") * (np.exp(-t * 26) + .7 * np.exp(-((t - .012) / .004) ** 2))[:, None]
    clap *= np.minimum(1, (.22 - t) / .03)[:, None]
    t = ax(.09)
    hat = filt(rng.standard_normal(len(t)), 7500, "high") * np.exp(-t * 62)
    drop = pop - 2  # the drums step back before the logo
    k_on, h_on, c_on, s_on = (4 * max(1, round(x * pop / 32)) for x in (2, 3, 4, 5))  # layers enter bar by bar

    def swell(b):  # everything rhythmic grows towards the pop
        return 1.0 if b >= pop else .5 + .4 * np.clip((b - k_on) / max(1, drop - k_on), 0, 1)

    kicks = [b for b in range(k_on, drop)] + [b for b in range(pop, rip)]
    for b in kicks:
        add("drum", b * beat, kick, .50 * swell(b))
    for b in range(k_on, rip):
        if drop <= b < pop:
            continue
        if b >= h_on:
            add("drum", (b + .5) * beat, hat, .30 * swell(b), .15)
        if b >= s_on:
            for q in (.25, .75):
                add("drum", (b + q) * beat, hat, .13 * swell(b), -.3)
        if b >= c_on and b % 2 == 1:
            add("drum", b * beat, clap, .26 * swell(b))
        c = chord(b)
        root = c[0] - 24
        root += 12 if hz(root) < 36.7 else 0
        for q, g in ((.5, 1.0), (.75, .6)) if b < pop else ((0, .8), (.5, 1), (.75, .7)):
            t = ax(beat * .42)
            f = hz(root)
            x = np.sin(2 * np.pi * f * t) + .28 * np.sin(4 * np.pi * f * t) + .1 * np.sin(6 * np.pi * f * t)
            add("bass", (b + q) * beat, np.tanh(1.4 * x) * np.minimum(1, t * 250) * np.minimum(1, (t[-1] - t) / .04), .135 * g * swell(b))

    # ---- into the pop: a riser, then impact and full chord
    span = pop - drop + 2
    t = ax(span * beat)
    u = t / t[-1]
    nz = rng.standard_normal((len(t), 2))
    rise = filt(nz, [500, 2500], "band") * (1 - u)[:, None] + filt(nz, 3000, "high") * u[:, None]
    add("fx", (pop - span) * beat, rise * (u ** 2.6 * np.minimum(1, (1 - u) * 60))[:, None], .085)
    for i in range(8):
        add("drum", (drop + i / 4) * beat, clap, .035 + .012 * i)
    t = ax(1.5)
    boom = np.sin(2 * np.pi * np.cumsum(hz(-24) * (1 + 1.2 * np.exp(-t * 20))) / SR) * np.exp(-t * 3) * np.minimum(1, t * 600) * np.minimum(1, (1.5 - t) / .2)
    add("bass", pop * beat, boom, .22)
    crash = filt(rng.standard_normal((len(t), 2)), 4500, "high") * (np.exp(-t * 3.4) * np.minimum(1, (1.5 - t) / .2))[:, None]
    add("fx", pop * beat, crash, .05)
    for i, s in enumerate(HOME[mood]):
        add("arp", pop * beat + i * .012, pluck(s + 12, 1.8, 1.6), .2, (i - 2) * .35)
        add("arp", pop * beat + i * .012, pluck(s + 24, 1.4, 1.6), .1, (2 - i) * .35)
    motif = [(1, 4, 0), (1.5, 2, 1), (2, 3, 1), (2.75, 4, 1), (3.5, 2, 1), (4, 1, 1), (4.5, 3, 0)]
    for q, deg, o in motif:
        if pop + q < rip:
            add("arp", (pop + q) * beat, pluck(HOME[mood][deg] + 12 + 12 * o, 1.7), .19, .4 * np.sin(q * 3))

    # ---- the ripple: a falling run and a soft wash, then the loop starts over
    if p["ripple"]:
        run = [s + o for o in (36, 24, 12) for s in HOME[mood][:4][::-1]]
        for i, s in enumerate(run):
            add("arp", (rip + i / 8) * beat, pluck(s, 1.2 - .07 * i, .8), .12 * (1 - i / 18), .7 * np.sin(i * 1.3))
        t = ax(2.2 * beat)
        u = t / t[-1]
        add("fx", rip * beat, filt(rng.standard_normal((len(t), 2)), [300, 1800], "band") * (np.sin(np.pi * u ** .5) ** 2)[:, None], .06)

    # ---- mix: ping-pong echo and a small hall on the plucks, kick ducks everything else
    arp = buses["arp"]
    d = round(.75 * beat * SR)
    echo = arp.copy()
    wet = np.zeros_like(arp)
    for r in range(1, 5):
        echo = np.roll(filt(echo, 3800), d, 0)[:, ::-1]
        echo[:d] = 0
        wet += echo * .36 ** r * 1.25
    arp = arp + wet
    m = ax(1.7)
    ir = filt(rng.standard_normal((len(m), 2)), [250, 6500], "band") * np.exp(-m * 3.6)[:, None]
    ir /= np.sqrt((ir ** 2).sum(0))
    send = arp * .5 + buses["pad"] * .25 + buses["fx"] * .5
    hall = np.stack([fftconvolve(send[:, c], ir[:, c])[: len(send)] for c in (0, 1)], 1)
    duck = np.ones(len(arp))
    shape = 1 - .55 * np.exp(-ax(beat) / .11)
    for b in kicks:
        i = round(b * beat * SR)
        duck[i:i + len(shape)] = np.minimum(duck[i:i + len(shape)], shape[: len(duck) - i])
    duck = duck[:, None]
    mix = (buses["pad"] * 1.0 + buses["bass"]) * duck + (arp + hall * .55) * (.5 + .5 * duck) + buses["drum"] + buses["fx"]
    if p["ripple"]:  # tails wrap round, so the loop has no seam
        out = mix[:n].copy()
        tail = mix[n:]
        out[: min(n, len(tail))] += tail[:n]
    else:
        out = mix[:n] * np.clip((n - np.arange(n)) / (.8 * SR), 0, 1)[:, None]
    out = filt(np.concatenate([out[-SR:], out]), 28, "high")[SR:]
    # about -14 LUFS, with a soft ceiling
    lv = out / np.sqrt((filt(out, 60, "high") ** 2).mean()) * .125
    knee = .6
    over = np.maximum(np.abs(lv) - knee, 0)
    lv = np.where(np.abs(lv) > knee, np.sign(lv) * (knee + (.89 - knee) * np.tanh(over / (.89 - knee))), lv)
    wavfile.write(path, SR, (np.clip(lv * volume, -1, 1) * 32767).astype(np.int16))
