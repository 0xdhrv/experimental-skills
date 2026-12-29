"""A single-stroke hand lettering set drawn for QR modules, plus the layout that fits words round the corner squares.

Units are modules at scale 1: capitals span y 0-4, small letters 2-4, tails reach 5.5. Straight strokes sit on
whole numbers, which the layout puts on module centres, so letters cost few touch-ups.
Each glyph is (width, strokes). '~' = smooth curve, 'o cx cy rx ry' = loop, a single point = dot.
"""
import math
import random
import unicodedata

G = {
    "a": (2, "~2,2.4 1,1.95 0,3 1,4.05 2,3.4|2,2 2,4"),
    "b": (2, "0,0 0,4|~0,2.6 1.1,1.95 2,3 1.1,4.05 0,3.5"),
    "c": (2, "~2,2.4 1,1.95 0,3 1,4.05 2,3.6"),
    "d": (2, "~2,2.6 .9,1.95 0,3 .9,4.05 2,3.5|2,0 2,4"),
    "e": (2, "~0,3.05 1,3 2,2.95 1.7,2.15 1,1.9 .1,2.5 .1,3.5 1,4.1 2,3.75"),
    "f": (2, "~2,.3 1.3,-.05 1,.8 1,2.4 1,4|0,2 2,2"),
    "g": (2, "~2,2.5 1,1.95 0,2.9 1,3.8 2,3.2|~2,2 2,4.4 1.3,5.5 .1,5.2"),
    "h": (2, "0,0 0,4|~0,2.8 1.1,1.95 2,2.8 2,4"),
    "i": (0, "0,2 0,4|0,.5"),
    "j": (1, "~1,2 1,4.6 .7,5.4 0,5.4|1,.5"),
    "k": (2, "0,0 0,4|1.8,2 0,3.2|.6,2.9 2,4"),
    "l": (0, "0,0 0,4"),
    "m": (4, "0,2 0,4|~0,2.8 1,1.95 2,2.8 2,4|~2,2.8 3,1.95 4,2.8 4,4"),
    "n": (2, "0,2 0,4|~0,2.8 1.1,1.95 2,2.8 2,4"),
    "o": (2, "o 1 3 1 1.05"),
    "p": (2, "0,2 0,5.6|~0,2.6 1.1,1.95 2,3 1.1,4.05 0,3.5"),
    "q": (2, "~2,2.6 .9,1.95 0,3 .9,4.05 2,3.5|2,2 2,5.6"),
    "r": (2, "0,2 0,4|~0,3 .8,2.1 1.9,2.05"),
    "s": (2, "~2,2.35 1,1.9 .05,2.45 1,3 1.95,3.6 1,4.1 0,3.7"),
    "t": (2, "~1,.8 1,2.4 1,3.5 1.4,4.05 2,3.85|0,2 2,2"),
    "u": (2, "~0,2 0,3.4 1,4.05 2,3.3|2,2 2,4"),
    "v": (2, "0,2 1,4 2,2"),
    "w": (4, "0,2 1,4 2,2.3 3,4 4,2"),
    "x": (2, "0,2 2,4|2,2 0,4"),
    "y": (2, "0,2 1.1,3.9|2,2 .5,5.5"),
    "z": (2, "0,2 2,2 0,4 2,4"),
    "A": (3, "0,4 1.5,0 3,4|.6,2.8 2.4,2.8"),
    "B": (3, "0,0 0,4|~0,0 1.8,.05 2.3,1 1.6,1.9 0,2|~0,2 2.1,2.05 2.9,3 2,3.95 0,4"),
    "C": (3, "~3,.7 1.6,-.05 0,2 1.6,4.05 3,3.3"),
    "D": (3, "0,0 0,4|~0,0 1.9,.2 3,2 1.9,3.8 0,4"),
    "E": (2, "2,0 0,0 0,4 2,4|0,2 1.7,2"),
    "F": (2, "2,0 0,0 0,4|0,2 1.7,2"),
    "G": (3, "~3,.7 1.6,-.05 0,2 1.5,4.05 3,3.4|1.8,2.4 3,2.4 3,4"),
    "H": (3, "0,0 0,4|3,0 3,4|0,2 3,2"),
    "I": (0, "0,0 0,4"),
    "J": (2, "~2,0 2,3 1.2,4.05 0,3.4"),
    "K": (3, "0,0 0,4|2.8,0 0,2.4|.9,1.7 3,4"),
    "L": (2, "0,0 0,4 2,4"),
    "M": (4, "0,4 0,0 2,2.6 4,0 4,4"),
    "N": (3, "0,4 0,0 3,4 3,0"),
    "O": (3, "o 1.5 2 1.5 2.05"),
    "P": (3, "0,0 0,4|~0,0 1.9,0 2.9,1.1 1.9,2.2 0,2.3"),
    "Q": (3, "o 1.5 2 1.5 2.05|1.9,2.9 3.2,4.4"),
    "R": (3, "0,0 0,4|~0,0 1.9,0 2.8,1 1.9,2 0,2.1|1.2,2.1 3,4"),
    "S": (3, "~2.9,.6 1.6,-.1 .1,.9 1.5,2 2.95,3 1.5,4.1 0,3.4"),
    "T": (2, "0,0 2,0|1,0 1,4"),
    "U": (3, "~0,0 0,2.8 1.5,4.05 3,2.8 3,0"),
    "V": (3, "0,0 1.5,4 3,0"),
    "W": (4, "0,0 1,4 2,1 3,4 4,0"),
    "X": (3, "0,0 3,4|3,0 0,4"),
    "Y": (2, "0,0 1,2 2,0|1,2 1,4"),
    "Z": (3, "0,0 3,0 0,4 3,4"),
    "0": (2, "o 1 2 1.05 2.05"),
    "1": (1, "0,.8 1,0 1,4"),
    "2": (2, "~0,.8 1,-.05 2,1 1.2,2.5 0,4|0,4 2,4"),
    "3": (2, "~0,.3 1.2,-.05 2,.9 1,1.9|~1,1.9 2.1,2.9 1.2,4.05 0,3.7"),
    "4": (3, "2,4 2,0 0,3 3,3"),
    "5": (2, "2,0 0,0 0,1.8|~0,1.8 1.2,1.5 2,2.8 1.2,4.05 0,3.7"),
    "6": (2, "~1.8,0 .4,1.4 0,3 1,4.05 2,3 1,2 .1,2.7"),
    "7": (2, "0,0 2,0 .7,4"),
    "8": (2, "o 1 1 .9 1|o 1 3 1.05 1.05"),
    "9": (2, "~1.9,1.2 1,2.05 0,1 1,-.05 2,1 1.8,2.6 1.2,4"),
    ".": (0, "0,4"), ",": (1, "1,3.8 .4,5"), "!": (0, "0,0 0,2.6|0,4"), "?": (2, "~0,.6 1,-.1 2,.9 1,1.9 1,2.6|1,4"),
    "'": (0, "0,0 0,1"), '"': (1, "0,0 0,1|1,0 1,1"), "-": (2, "0,2.9 2,2.9"), "+": (2, "1,2 1,4|0,3 2,3"),
    ":": (0, "0,2|0,4"), ";": (1, "1,2|1,3.8 .4,5"), "/": (2, "2,0 0,4"), "=": (2, "0,2 2,2|0,4 2,4"),
    "(": (1, "~1,-.2 0,2 1,4.3"), ")": (1, "~0,-.2 1,2 0,4.3"), "_": (2, "0,4 2,4"), "*": (2, "1,0 1,2|0,.5 2,1.5|2,.5 0,1.5"),
    "&": (3, "~3,4 .6,1.2 1.2,0 2,.8 0,3 1.2,4.05 3,2.4"), "#": (4, "1,0 1,4|3,0 3,4|0,1 4,1|0,3 4,3"),
    "@": (4, "~3,2.6 2,1.6 1.2,2.4 2,3 3,2 3.3,3 4,2 2.4,0 0,1.8 1.6,4 3.4,3.9"),
    "%": (3, "3,0 0,4|0,.5|3,3.6"), "<": (2, "2,1.8 0,3 2,4.2"), ">": (2, "0,1.8 2,3 0,4.2"), "$": (2, "~2,.8 1,.3 0,1.2 1,2 2,2.9 1,3.7 0,3.2|1,-.4 1,4.5"),
    "♥": (4, "~2,4 0,2 .3,.7 1.3,.6 2,1.6 2.7,.6 3.7,.7 4,2 2,4"),
}
SWAP = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "❤": "♥", "\ufe0f": ""}


def clean(text):
    text = "".join(SWAP.get(c, c) for c in text)
    out, missing = "", set()
    for c in text:
        if c in G or c.isspace():
            out += c
            continue
        base = unicodedata.normalize("NFKD", c)[0]
        if base in G:
            out += base          # é -> e: better than refusing, and the caller is told
        missing.add(c)
    bad = {c for c in missing if unicodedata.normalize("NFKD", c)[0] not in G}
    if bad:
        raise ValueError(f"the built-in handwriting has no {' '.join(sorted(bad))}; draw that text as an SVG and use --art")
    return out, sorted(missing)


def word_width(w):
    return sum(math.ceil(G[c][0]) + 2 for c in w) - 2


def layout(text, n, blocked, scale):
    """Place words line by line. Returns [(line, x, y)] in modules (integers) or None if it does not fit."""
    paras = [p.split() for p in text.splitlines() if p.split()]
    rows, pitch = int(4 * scale) + 1, int(math.ceil(6 * scale)) + (scale > 1)

    def room(y, tail):
        """Widest free run of columns for a line whose letters start at row y."""
        span = range(y, min(n, y + rows + int(tail * scale)))
        free = [not any(blocked[r][c] for r in span) for c in range(n)]
        # Column 6 is the timing track. Text beside it reads better than text across it.
        best, start = (0, 0), None
        for c in range(n + 1):
            if c < n and free[c]:
                start = c if start is None else start
            elif start is not None:
                a, b = start, c
                if a < 7 and b > 8:
                    a = 8
                best = max(best, (b - a, a))
                start = None
        return best

    def attempt(y):
        out = []
        for para in paras:
            words = list(para)
            while words:
                while True:
                    if y + rows > n:
                        return None
                    crosses = scale < 1.5 and y <= 6 < y + rows
                    width, x = room(y, 0)
                    if not crosses and word_width(words[0]) * scale + 1 <= width:
                        break
                    y += 1
                line = [words.pop(0)]
                size = word_width(line[0])
                while words and (size + 4 + word_width(words[0])) * scale + 1 <= width:
                    size += 4 + word_width(words[0])
                    line.append(words.pop(0))
                w = size * scale + 1
                at = min(max(round((n - w) / 2), x), int(x + width - w))
                out.append((" ".join(line), at, y))
                y += pitch + (scale == 1 and any(c in "gjpqy,;Q$(" for c in out[-1][0]))    # keep tails off the next line
        return out

    fits = [l for l in (attempt(y) for y in range(n)) if l]
    if not fits:
        return None
    mid = lambda l: abs((l[0][2] + l[-1][2] + rows) / 2 - n / 2)
    return min(fits, key=lambda l: (len(l), mid(l)))


def loop(cx, cy, rx, ry, rng):
    a0, turn = rng.uniform(-2.0, -1.4), 2 * math.pi + .25
    return [(cx + rx * math.cos(a0 - turn * i / 9), cy + ry * math.sin(a0 - turn * i / 9)) for i in range(10)]


def to_svg(lines, scale, colour, seed, smooth):
    """Every stroke is its own <path>, in writing order, so `--motion draw` writes the words out."""
    body, width = [], min(1.5, .82 + .3 * (scale - 1))
    for text, x0, y0 in lines:
        x = 0
        for i, c in enumerate(text):
            if c == " ":
                x += 2
                continue
            rng = random.Random(f"{seed}:{x0}:{y0}:{i}")
            w, strokes = G[c]
            tilt = math.radians(rng.uniform(-3, 3))
            for s in strokes.split("|"):
                if s[0] == "o":
                    pts, curve = loop(*map(float, s.split()[1:]), rng), True
                else:
                    curve = s[0] == "~"
                    pts = [tuple(map(float, p.split(","))) for p in s.lstrip("~").split()]
                pts = [(px - w / 2, py - 2 + rng.uniform(-.06, .06)) for px, py in pts]
                pts = [(px * math.cos(tilt) - py * math.sin(tilt) + rng.uniform(-.06, .06), px * math.sin(tilt) + py * math.cos(tilt)) for px, py in pts]
                pts = [(x0 + .5 + (x + w / 2 + px) * scale, y0 + .5 + (py + 2) * scale) for px, py in pts]
                if len(pts) == 1:
                    d = f"M{pts[0][0]:.3f} {pts[0][1]:.3f}L{pts[0][0] + .01:.3f} {pts[0][1]:.3f}"
                elif curve:
                    d = smooth(pts)
                else:
                    d = "M" + "L".join(f"{a:.3f} {b:.3f}" for a, b in pts)
                body.append(f'<path d="{d}"/>')
            x += math.ceil(w) + 2
    return (f'<g fill="none" stroke="{colour}" stroke-width="{width:.2f}" stroke-linecap="round" '
            f'stroke-linejoin="round">{"".join(body)}</g>')
