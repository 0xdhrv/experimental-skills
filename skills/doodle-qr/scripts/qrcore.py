"""QR encoder with a GF(2) solver that picks the *free* data bits so the symbol matches a picture.

Everything here produces real Reed-Solomon codewords. Nothing is painted over unless `spend` > 0,
in which case a counted number of codewords per block is deliberately given up to error correction.
"""
import math
import re
import numpy as np
from qr_tables import BLOCKS, ALIGN

EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 256:
        _x ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def rs_generator(n):
    g = [1]
    for i in range(n):
        ng = g + [0]
        for j, c in enumerate(g):
            if c:
                ng[j + 1] ^= EXP[LOG[c] + i]
        g = ng
    return g


def rs_ecc(data, n):
    g = rs_generator(n)
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            lc = LOG[c]
            for j in range(1, n + 1):
                rem[i + j] ^= EXP[lc + LOG[g[j]]]
    return rem[len(data):]


def size_of(version):
    return 17 + 4 * version


def data_codewords(version, level):
    return sum(c * d for c, _, d in BLOCKS[version][level])


# ---------------------------------------------------------------- layout

def function_patterns(version):
    """(reserved mask, dark values, kind) where kind: 0 data, 1 finder, 2 timing, 3 alignment, 4 format/version."""
    n = size_of(version)
    res = np.zeros((n, n), bool)
    val = np.zeros((n, n), bool)
    kind = np.zeros((n, n), np.uint8)

    def put(r, c, v, k):
        res[r, c], val[r, c], kind[r, c] = True, v, k

    for i in range(n):
        for r, c in ((6, i), (i, 6)):
            put(r, c, i % 2 == 0, 2)
    for r0, c0 in ((3, 3), (3, n - 4), (n - 4, 3)):
        for dr in range(-4, 5):
            for dc in range(-4, 5):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < n and 0 <= c < n:
                    put(r, c, max(abs(dr), abs(dc)) not in (2, 4), 1)
    pos = ALIGN[version]
    for r0 in pos:
        for c0 in pos:
            if (r0, c0) in ((6, 6), (6, pos[-1]), (pos[-1], 6)):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    put(r0 + dr, c0 + dc, max(abs(dr), abs(dc)) != 1, 3)
    for i in range(9):
        for r, c in ((8, i), (i, 8)):
            if not res[r, c]:
                put(r, c, False, 4)
    for i in range(8):
        put(8, n - 1 - i, False, 4)
        put(n - 1 - i, 8, False, 4)
    put(n - 8, 8, True, 4)
    if version >= 7:
        for i in range(18):
            a, b = n - 11 + i % 3, i // 3
            put(a, b, False, 4)
            put(b, a, False, 4)
    return res, val, kind


def write_format(val, version, level, mask):
    n = len(val)
    data = {"L": 1, "M": 0, "Q": 3, "H": 2}[level] << 3 | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    bits = (data << 10 | rem) ^ 0x5412
    b = lambda i: bool(bits >> i & 1)
    for i in range(6):
        val[i, 8] = b(i)
    val[7, 8], val[8, 8], val[8, 7] = b(6), b(7), b(8)
    for i in range(9, 15):
        val[8, 14 - i] = b(i)
    for i in range(8):
        val[8, n - 1 - i] = b(i)
    for i in range(8, 15):
        val[n - 15 + i, 8] = b(i)
    val[n - 8, 8] = True
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        vb = version << 12 | rem
        for i in range(18):
            bit = bool(vb >> i & 1)
            a, c = n - 11 + i % 3, i // 3
            val[a, c] = val[c, a] = bit


def data_path(version, res):
    """Module coordinates in the order codeword bits are placed."""
    n = size_of(version)
    out = []
    right = n - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = (right + 1) & 2 == 0
        for v in range(n):
            r = n - 1 - v if upward else v
            for c in (right, right - 1):
                if not res[r, c]:
                    out.append((r, c))
        right -= 2
    return out


def mask_bit(m, r, c):
    return (
        (r + c) % 2 == 0, r % 2 == 0, c % 3 == 0, (r + c) % 3 == 0,
        (r // 2 + c // 3) % 2 == 0, r * c % 2 + r * c % 3 == 0,
        (r * c % 2 + r * c % 3) % 2 == 0, ((r + c) % 2 + r * c % 3) % 2 == 0,
    )[m]


def blocks_of(version, level):
    """Per block: list of codeword indices in the final interleaved stream, plus its data length."""
    shape = [(t, d) for c, t, d in BLOCKS[version][level] for _ in range(c)]
    out = [[] for _ in shape]
    idx = 0
    for i in range(max(d for _, d in shape)):
        for b, (_, d) in enumerate(shape):
            if i < d:
                out[b].append(idx)
                idx += 1
    for i in range(shape[0][0] - shape[0][1]):
        for b in range(len(shape)):
            out[b].append(idx)
            idx += 1
    return [(o, d) for o, (_, d) in zip(out, shape)]


# ---------------------------------------------------------------- payload

def _bits(v, n):
    return [v >> i & 1 for i in range(n - 1, -1, -1)]


ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


def compact_url(url):
    """HTTPS://EXAMPLE.COM/Path: scheme and domain ignore case, everything after them may not."""
    m = re.match(r"(?i)https?://[a-z0-9.-]+(:\d+)?(?=[/?#]|$)", url)
    return url[:m.end()].upper() + url[m.end():] if m else url


def compact_head(payload):
    """The leading HTTP(S)://DOMAIN of a link that has already been through compact_url, else ''."""
    m = re.match(r"HTTPS?://[A-Z0-9.-]+(:\d+)?(?=[/?#]|$)", payload)
    return m.group() if m else ""


def make_bits(payload, version, level, carrier):
    """Return (bits, free mask, numeric group starts). `carrier`:

    padding  - payload is exactly what was asked for; the art lives in the pad codewords that follow
               the terminator, which decoders discard. The spec asks for alternating EC/11 there.
    fragment - payload gets '#' plus a long number; the art lives in the digits. Fully conforming,
               but the number is visible in the scanned link.
    """
    cap = data_codewords(version, level) * 8
    cc = 8 if version < 10 else 16
    front = []
    head_part = compact_head(payload)
    if head_part:
        # Capitals fit QR's 5.5-bit alphanumeric mode, so the scheme and domain take a third less room.
        front = [0, 0, 1, 0] + _bits(len(head_part), 9 if version < 10 else 11 if version < 27 else 13)
        v = [ALNUM.index(c) for c in head_part]
        for i in range(0, len(v) - 1, 2):
            front += _bits(v[i] * 45 + v[i + 1], 11)
        if len(v) % 2:
            front += _bits(v[-1], 6)
    raw = payload[len(head_part):].encode("utf-8")
    if carrier == "fragment":
        if not re.match(r"(?i)https?://[^#]+$", payload):
            raise ValueError("--carrier fragment needs a web link without a '#'; use padding")
        raw += b"#"
    eci = [] if all(b < 128 for b in raw) else [0, 1, 1, 1] + _bits(26, 8)
    bits = front + (eci + [0, 1, 0, 0] + _bits(len(raw), cc) if raw or not front else [])
    for b in raw:
        bits += _bits(b, 8)
    if len(bits) > cap:
        raise ValueError(f"payload does not fit in version {version}-{level}")
    free = [False] * len(bits)
    groups = []
    if carrier == "fragment":
        cn = 10 if version < 10 else 12 if version < 27 else 14
        g = (cap - len(bits) - 4 - cn) // 10
        if g < 1:
            raise ValueError(f"no room for art in version {version}-{level}")
        head = [0, 0, 0, 1] + _bits(g * 3, cn)
        bits += head
        free += [False] * len(head)
        for _ in range(g):
            groups.append(len(bits))
            bits += [0] * 10
            free += [True] * 10
    term = min(4, cap - len(bits))
    bits += [0] * term
    fill = -len(bits) % 8
    bits += [0] * fill
    free += [False] * (term + fill)
    pad = 0
    while len(bits) < cap:
        bits += _bits((0xEC, 0x11)[pad % 2], 8)
        free += [carrier == "padding"] * 8
        pad += 1
    return bits, free, groups


def free_fraction(payload, version, level, carrier):
    try:
        _, free, _ = make_bits(payload, version, level, carrier)
    except ValueError:
        return 0.0
    return sum(free) / 8 / sum(c * t for c, t, _ in BLOCKS[version][level])


def fixed_modules(payload, version, level, carrier):
    """Modules holding the message itself. No choice of free bits can change these, so art should avoid them."""
    res, _, _ = function_patterns(version)
    path = data_path(version, res)
    _, free, _ = make_bits(payload, version, level, carrier)
    out, start = np.zeros(res.shape, bool), 0
    for stream, nd in blocks_of(version, level):
        for i, s in enumerate(stream[:nd]):
            for k in range(8):
                if not free[(start + i) * 8 + k]:
                    out[path[s * 8 + k]] = True
        start += nd
    return out


# ---------------------------------------------------------------- solver

class Block:
    """One RS block as bit-vectors (python ints, bit i = codeword bit i in block order)."""

    def __init__(self, base, free_pos, ndata, necc):
        self.nd, self.ne = ndata, necc
        self.nbits = (ndata + necc) * 8
        self.base = self._encode(base)
        self.rows = []
        cache = {}
        for p in free_pos:
            byte, bit = divmod(p, 8)
            # RS is GF(256)-linear, so encode unit bytes once per position and bit
            if (byte, bit) not in cache:
                d = [0] * ndata
                d[byte] = 0x80 >> bit
                cache[(byte, bit)] = self._pack(d + rs_ecc(d, necc))
            self.rows.append(cache[(byte, bit)])

    @staticmethod
    def _pack(cw):
        v = 0
        for i, b in enumerate(cw):
            for k in range(8):
                if b >> (7 - k) & 1:
                    v |= 1 << (i * 8 + k)
        return v

    def _encode(self, data):
        return self._pack(list(data) + rs_ecc(data, self.ne))

    def eliminate(self, order):
        """Gauss-Jordan in priority order -> [(bit, row)] where each row alone controls its bit."""
        rows = list(self.rows)
        done = []
        for p in order:
            if not rows:
                break
            m = 1 << p
            hit = next((i for i, r in enumerate(rows) if r & m), None)
            if hit is None:
                continue
            piv = rows.pop(hit)
            rows = [r ^ piv if r & m else r for r in rows]
            done = [(q, r ^ piv if r & m else r) for q, r in done]
            done.append((p, piv))
        return done

    def solve(self, pivots, want):
        v = self.base
        for p, row in pivots:
            if (v >> p & 1) != want[p]:
                v ^= row
        return v


def to_bytes(v, n):
    return [sum((v >> (i * 8 + k) & 1) << (7 - k) for k in range(8)) for i in range(n)]


class Result:
    pass


def solve(payload, version, level, target, weight, carrier="padding", spend=0.0, mask=None):
    """target: bool array (True = want dark). weight: float array, 0 = don't care."""
    res, fval, kind = function_patterns(version)
    path = data_path(version, res)
    bits, free, groups = make_bits(payload, version, level, carrier)
    layout = blocks_of(version, level)
    masks = range(8) if mask is None else [mask]
    rng = np.random.default_rng(7)

    # data codeword index (stream before interleaving) of every block's data
    start = 0
    parts = []
    for stream, nd in layout:
        ne = len(stream) - nd
        dbits = bits[start * 8:(start + nd) * 8]
        fpos = [i for i in range(nd * 8) if free[start * 8 + i]]
        base = [int("".join(map(str, dbits[i * 8:i * 8 + 8])), 2) for i in range(nd)]
        blk = Block(base, fpos, nd, ne)
        coords = [path[s * 8 + k] for s in stream for k in range(8)]
        w = np.array([weight[r, c] for r, c in coords], float)
        t = np.array([target[r, c] for r, c in coords], bool)
        # Version 1-L/2-L/1-M reserve codewords for misdecode protection; staying at floor(ne/2) minus
        # that reserve keeps strict decoders happy.
        reserve = {(1, "L"): 3, (1, "M"): 2, (2, "L"): 2, (1, "Q"): 1, (1, "H"): 1, (3, "L"): 1}.get((version, level), 0)
        cap = (ne - reserve) // 2
        budget = int(math.floor(cap * spend))
        parts.append(dict(blk=blk, start=start, nd=nd, coords=coords, w=w, t=t, cap=cap, budget=budget,
                          stream=stream, fpos=set(fpos), jitter=rng.random(len(coords)) * 1e-3))
        start += nd

    for p in parts:
        # Codewords we intend to overwrite need no control, so move them to the back of the queue
        # and spend the scarce free bits elsewhere. Uncontrollable header bytes go first.
        ncw = len(p["stream"])
        w = p["w"].reshape(ncw, 8)
        fixed = np.array([[i * 8 + k not in p["fpos"] and i < p["nd"] for k in range(8)] for i in range(ncw)])
        score = (w * fixed).sum(1) * 10 + w.sum(1)
        given = np.argsort(-score, kind="stable")[:p["budget"]]
        pr = p["w"] + p["jitter"]
        for g in given:
            pr[g * 8:g * 8 + 8] = -1
        p["order"] = [int(i) for i in np.argsort(-pr, kind="stable")]
        p["pivots"] = p["blk"].eliminate(p["order"])

    def run(m, forced):
        val = fval.copy()
        write_format(val, version, level, m)
        cost, used, solved = 0.0, [], []
        for bi, p in enumerate(parts):
            mb = np.array([mask_bit(m, r, c) for r, c in p["coords"]], bool)
            want = [int(x) for x in p["t"] ^ mb]
            pivots = p["pivots"]
            if forced[bi]:
                for b in forced[bi]:
                    want[b] = 0
                pivots = p["blk"].eliminate(sorted(forced[bi]) + [i for i in p["order"] if i not in forced[bi]])
            v = p["blk"].solve(pivots, want)
            solved.append(v)
            nb = p["blk"].nbits
            got = np.array([v >> i & 1 for i in range(nb)], bool) ^ mb
            bad = (got != p["t"]) & (p["w"] > 0)
            loss = (bad * p["w"]).reshape(-1, 8).sum(1)
            spent = 0
            for cw in np.argsort(-loss, kind="stable")[:p["budget"]]:
                if loss[cw] <= 0:
                    break
                s = slice(cw * 8, cw * 8 + 8)
                got[s] = np.where(p["w"][s] > 0, p["t"][s], got[s])
                loss[cw] = 0
                spent += 1
            used.append((spent, p["cap"]))
            cost += loss.sum()
            for (r, c), g in zip(p["coords"], got):
                val[r, c] = g
        for r, c in path[sum(len(p["stream"]) for p in parts) * 8:]:
            val[r, c] = mask_bit(m, r, c)  # remainder bits
        return cost, val, used, solved

    forced = [set() for _ in parts]
    best = min((run(m, forced) + (m,) for m in masks), key=lambda x: x[0])
    m = best[4]

    def data_bits(solved):
        out = []
        for p, v in zip(parts, solved):
            out += [v >> i & 1 for i in range(p["nd"] * 8)]
        return out

    for _ in range(40):
        db = data_bits(best[3])
        over = [g for g in groups if int("".join(map(str, db[g:g + 10])), 2) > 999]
        if not over:
            break
        for g in over:
            # Values above 999 all start 11111; clearing any one of those bits is enough.
            for k in rng.permutation(5):
                pos = g + int(k)
                bi = max(i for i, p in enumerate(parts) if p["start"] * 8 <= pos)
                local = pos - parts[bi]["start"] * 8
                if local not in forced[bi]:
                    forced[bi].add(local)
                    break
        best = run(m, forced) + (m,)
    else:
        raise RuntimeError("could not make every digit group valid; try another version")

    out = Result()
    out.version, out.level, out.mask, out.modules = version, level, m, best[1]
    out.kind, out.spent, out.size = kind, best[2], size_of(version)
    out.controlled = sum(len(p["pivots"]) for p in parts) / (len(path))
    db = data_bits(best[3])
    digits = "".join(f"{int(''.join(map(str, db[g:g + 10])), 2):03d}" for g in groups)
    out.text = payload + ("#" + digits if carrier == "fragment" else "")
    return out


def read_errors(modules, version, level, truth_modules=None):
    """Independently RS-decode a module grid: codeword errors per block, or None if uncorrectable.

    Uses syndromes + Berlekamp-Massey + Chien search, so it does not trust the solver's own accounting.
    """
    res, _, _ = function_patterns(version)
    n = size_of(version)
    fmt = None
    for lv in "LMQH":
        for m in range(8):
            v = np.zeros((n, n), bool)
            write_format(v, version, lv, m)
            d = sum(v[8, c] != modules[8, c] for c in range(n - 8, n)) + \
                sum(v[r, 8] != modules[r, 8] for r in range(n - 7, n))
            if fmt is None or d < fmt[0]:
                fmt = (d, lv, m)
    m = fmt[2]
    path = data_path(version, res)
    stream = [int(modules[r, c]) ^ int(mask_bit(m, r, c)) for r, c in path]
    report = []
    for idx, nd in blocks_of(version, fmt[1]):
        cw = [int("".join(map(str, stream[i * 8:i * 8 + 8])), 2) for i in idx]
        ne = len(cw) - nd
        syn = []
        for i in range(ne):
            s = 0
            for b in cw:
                s = (EXP[LOG[s] + i] if s else 0) ^ b
            syn.append(s)
        C, B, L, mm, b = [1], [1], 0, 1, 1
        for k in range(ne):
            d = syn[k]
            for i in range(1, L + 1):
                if i < len(C) and C[i] and syn[k - i]:
                    d ^= EXP[LOG[C[i]] + LOG[syn[k - i]]]
            if d == 0:
                mm += 1
                continue
            coef = EXP[(LOG[d] - LOG[b]) % 255]
            T = list(C)
            C += [0] * (len(B) + mm - len(C))
            for i, x in enumerate(B):
                if x:
                    C[i + mm] ^= EXP[LOG[coef] + LOG[x]]
            if 2 * L <= k:
                L, B, b, mm = k + 1 - L, T, d, 1
            else:
                mm += 1
        roots = 0
        for pos in range(len(cw)):
            x = (255 - pos) % 255
            s = 0
            for i, c in enumerate(C):
                if c:
                    s ^= EXP[(LOG[c] + x * i) % 255]
            roots += s == 0
        report.append((L if roots == L and L <= ne // 2 else None, ne // 2))
    return report, fmt[0]
