"""Slicing foley, synthesised from the same timeline the renderer uses."""
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000


def make(path, p, volume=1.0, pitch=1.0, seed=4):
    n = int(SR * p["duration"])
    mix = np.zeros((n + SR * 2, 2))
    rng = np.random.default_rng(seed)

    def bp(x, a, b):
        return sosfilt(butter(2, [max(30, a * pitch), min(b * pitch, 16000)], "band", fs=SR, output="sos"), x)

    def add(t, x, g, pan=0.0):
        i = max(0, int(t * SR))
        x = x[: max(0, len(mix) - i)]
        a = (pan + 1) * np.pi / 4
        mix[i:i + len(x), 0] += x * g * np.cos(a)
        mix[i:i + len(x), 1] += x * g * np.sin(a)

    def tone(f):
        return np.sin(2 * np.pi * np.cumsum(f * pitch) / SR)

    def start(L, i):  # must match lineT() in renderer.cpp
        m = 1 << (L // 2)
        f = i / (m - 1) if m > 1 else 0
        if (L // 2) % 2 == L % 2:
            f = 1 - f
        return p["t0"] + p["gap"] * L + (0 if m == 1 else 2 / 3 if m == 2 else 1) * p["stagger"] * f

    dur = 2 / p["velocity"]
    N = int(dur * SR)
    u = np.linspace(0, 1, N)
    env = np.minimum(1, u * 14) * (1 - u) ** .35 * (1 - np.clip((u - .94) / .06, 0, 1))
    tb = np.arange(int(.12 * SR)) / SR
    te = np.arange(int(.07 * SR)) / SR
    for L in range(int(p["levels"])):
        j = L // 2 + 1
        m = 1 << (j - 1)
        k = 2 ** (-(j - 1) * .42)
        f0 = 1500 + 430 * j
        # more than 16 simultaneous blades sound the same as 16, so voice a subset
        step = max(1, m // 16)
        lines = range(0, m, step)
        g = m ** -.62 * step ** .5
        for i in lines:
            t = start(L, i) + .95 / p["velocity"]
            grain = env * (.55 + .45 * np.interp(np.arange(N) / SR, np.linspace(0, dur, 60), rng.random(60)))
            w = rng.standard_normal(N)
            pan = (-1 + (2 * i + 1) / m) * .6 if L % 2 == 0 else 0
            add(t, bp(w, f0 * .55, f0 * 1.9) * grain * .5 + bp(w, 140 + 60 * j, 420 + 90 * j) * grain * 1.3 * k, .17 * g, pan)
            add(t, tone((150 + 70 * j) * (1 + 1.6 * np.exp(-tb * 60))) * np.exp(-tb * 38) * np.minimum(1, tb * 900), .3 * m ** -.7 * step ** .5, pan)
            if m <= 16:
                add(t + dur, np.sin(2 * np.pi * (700 + 260 * j) * pitch * te * (1 + te * 4)) * np.exp(-te * 70) * np.minimum(1, te * 1500), .12 * m ** -.7, pan)
    # the logo pops up
    tt = np.arange(int(.7 * SR)) / SR
    pop = p["t_merge"] + .13
    add(pop, tone(90 + 230 * (1 - np.exp(-tt * 26))) * np.exp(-tt * 9) * np.minimum(1, tt * 300), .3)
    add(pop + .03, sum(np.sin(2 * np.pi * a * pitch * tt) * np.exp(-tt * b) for a, b in ((1318.5, 9), (1975.5, 12), (2637, 16))) * np.minimum(1, tt * 600), .045)
    if p["ripple"]:  # a droplet, then a wet swell outwards
        tt = np.arange(int(.35 * SR)) / SR
        add(p["t_ripple"] - .02, tone(330 + 900 * np.exp(-((tt - .09) / .05) ** 2)) * np.exp(-tt * 13) * np.minimum(1, tt * 300), .24)
        N = int(.8 * SR)
        u = np.linspace(0, 1, N)
        add(p["t_ripple"] + .02, bp(rng.standard_normal(N), 180, 1100) * np.sin(np.pi * u ** .6) ** 2, .3)
    ir = rng.standard_normal((int(.45 * SR), 2)) * np.exp(-np.arange(int(.45 * SR)) / SR * 14)[:, None]
    wet = np.stack([bp(fftconvolve(mix[:, c], ir[:, c])[: len(mix)], 250, 6000) for c in (0, 1)], 1)
    out = mix + wet * .32 * np.sqrt((mix ** 2).mean() / ((wet ** 2).mean() + 1e-12))
    if p["ripple"]:
        m = min(SR, n)
        out[:m] += out[n:n + m]  # tail wraps round the loop
    out = out[:n]
    out = np.tanh(out / np.abs(out).max() * 1.6)
    out *= .7 * min(volume, 1.4) / np.abs(out).max()
    wavfile.write(path, SR, (out * 32767).astype(np.int16))
