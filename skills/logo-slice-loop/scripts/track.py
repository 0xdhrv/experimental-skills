"""The user's own music: read it, find its beat, and cut the stretch that fits the video."""
import subprocess
import numpy as np
from scipy.io import wavfile

SR = 48000


def read(path, start=0.0, length=None):
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0, start):.6f}", "-i", str(path)] + (["-t", f"{length:.6f}"] if length else []) + ["-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    a = np.frombuffer(r.stdout, "<f4").reshape(-1, 2)
    if r.returncode or len(a) < SR:
        raise ValueError(f"cannot read music from {path}: {r.stderr.decode(errors='replace').strip()[:200] or 'less than a second of sound'}")
    return a


def onsets(x, hop=480):
    """Rise in spectral energy, 100 values a second: the whole band, and the bass by loudness,
    so that a kick outweighs an off-beat bass line."""
    m = x.mean(1)
    n = 1 + max(0, (len(m) - 2048) // hop)
    f = np.lib.stride_tricks.as_strided(m, (n, 2048), (m.strides[0] * hop, m.strides[0])) * np.hanning(2048)
    m = np.abs(np.fft.rfft(f))
    s = np.log1p(200 * m)
    up = np.maximum(0, np.diff(s, axis=0))
    k = np.ones(41) / 41

    def peaks(e):
        e = np.maximum(0, e - np.convolve(e, k, "same"))
        return e / (e.std() + 1e-9)
    return peaks(up.sum(1)), peaks(np.maximum(0, np.diff(m[:, 1:8], axis=0)).sum(1)), (1024 + hop + 80) / SR  # value i is at i/100 + offset


def analyse(path, start=0.0, bpm=None):
    """Return (bpm, time of the first downbeat at or after `start`, how sure we are 0..1)."""
    x = read(path, start, 60)
    e, bass, off = onsets(x)
    t = np.arange(len(e)) / 100 + off

    both = e + 1.5 * bass  # tempo comes from everything; the bass says which pulse is the beat

    def comb(b, phase):  # strength of the onsets on a beat grid
        return np.interp(np.arange(phase, t[-1], b), t, both)

    def best_phase(b, n=48):
        v = [comb(b, p).mean() for p in np.arange(n) * b / n + off]
        i = int(np.argmax(v))
        return off + i * b / n, v[i]
    if bpm:
        beat = 60 / bpm
    else:
        coarse = [(best_phase(60 / q, 24)[1] * q ** .25 * np.exp(-.5 * (np.log2(q / 115) / .9) ** 2), q) for q in np.arange(66, 184, .5)]
        q = max(coarse)[1]
        fine = [(best_phase(60 / r, 40)[1], r) for r in np.arange(q - .6, q + .61, .05)]
        beat = 60 / max(fine)[1]
        if abs(60 / beat - round(60 / beat)) < .12:  # most music sits on a whole number
            beat = 60 / round(60 / beat)
    phase, score = best_phase(beat, 96)
    sure = float(np.clip((score - 1.2) / 3, 0, 1))
    # downbeat: the beat of four with the most low-end weight
    from scipy.signal import butter, sosfilt
    low = sosfilt(butter(4, 140, "low", fs=SR, output="sos"), x.mean(1)) ** 2
    g = np.arange(phase, len(x) / SR - .12, beat)
    w = np.array([low[int(b * SR):int((b + .1) * SR)].sum() for b in g]) ** .5 / (low.mean() ** .5 + 1e-9) + 6 * comb(beat, phase)[:len(g)]
    d = int(np.argmax([w[i::4].mean() for i in range(4)])) if len(g) >= 8 else 0
    return 60 / beat, max(0.0, start + phase + d * beat), sure


def make(path, src, start, p, volume=1.0):
    n = round(SR * p["duration"])
    lead = min(start, .35)
    a = read(src, start - lead, lead + p["duration"] + .1)
    k = round(lead * SR)
    pre, x = a[:k], a[k:k + n]
    if len(x) < n:
        raise ValueError(f"the music has only {len(x) / SR:.1f} s left after its start point, but the video needs {p['duration']:.1f} s. Use an earlier sound.start or a longer file.")
    x = x.copy()
    m = len(pre)
    if p["ripple"] and m > SR // 50:  # end on what comes just before the start, so the loop point is a continuous wave
        r = np.linspace(0, np.pi / 2, m)[:, None]
        x[-m:] = x[-m:] * np.cos(r) + pre * np.sin(r)
    else:
        m = round((.03 if p["ripple"] else .8) * SR)
        x[-m:] *= np.linspace(1, 0, m)[:, None]
        x[:240] *= np.linspace(0, 1, 240)[:, None]
    x = x / max(1e-6, np.sqrt((x ** 2).mean())) * .14
    knee = .6
    over = np.maximum(np.abs(x) - knee, 0)
    x = np.where(np.abs(x) > knee, np.sign(x) * (knee + .29 * np.tanh(over / .29)), x)
    wavfile.write(path, SR, (np.clip(x * volume, -1, 1) * 32767).astype(np.int16))
