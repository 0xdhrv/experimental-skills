"""Original little drawings that fill a doodle QR: BIG ones go into empty space before solving, MINI ones stand in
for single leftover dark modules. Coordinates run -1..1; `K` = ink, `W` = paper."""
import numpy as np

_s = lambda d, w=.24: f'<path d="{d}" fill="none" stroke="K" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
_f = lambda d: f'<path d="{d}" fill="K"/>'
_w = lambda d: f'<path d="{d}" fill="W"/>'
_c = lambda x, y, r, k="K": f'<circle cx="{x}" cy="{y}" r="{r}" fill="{k}"/>'
_r = lambda x, y, r, w=.24: f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="K" stroke-width="{w}"/>'

HEART = "M0 .9C-1.5 -.1 -.95 -1 -.42 -.9C-.12 -.85 0 -.6 0 -.45C0 -.6 .12 -.85 .42 -.9C.95 -1 1.5 -.1 0 .9Z"
STAR = "M0 -1L.29 -.36L.98 -.28L.47 .19L.6 .88L0 .53L-.6 .88L-.47 .19L-.98 -.28L-.29 -.36Z"
BOLT = "M.25 -1L-.65 .2L-.1 .2L-.3 1L.65 -.3L.1 -.3Z"
CAT = "M-.9 -.95L-.4 -.55C-.15 -.62 .15 -.62 .4 -.55L.9 -.95C1 -.3 1 .2 .75 .5C.4 .95 -.4 .95 -.75 .5C-1 .2 -1 -.3 -.9 -.95Z"
MOON = "M.3 -.95C-.5 -.95 -1 -.4 -.9 .2C-.8 .9 .1 1.15 .8 .55C.2 .55 -.2 .2 -.2 -.25C-.2 -.55 0 -.8 .3 -.95Z"
DROP = "M0 -1C.3 -.4 .7 0 .7 .4C.7 .8 .35 1 0 1C-.35 1 -.7 .8 -.7 .4C-.7 0 -.3 -.4 0 -1Z"
HOUSE = "M0 -.95L1 -.1L.72 -.1L.72 .85L-.72 .85L-.72 -.1L-1 -.1Z"
CLOUD = "M-.6 .55C-1.1 .5 -1.1 -.1 -.65 -.15C-.6 -.7 .1 -.8 .3 -.35C.65 -.5 .95 -.2 .8 .05C1.1 .2 1 .55 .65 .55Z"
TREE = "M0 -1L.6 -.25L.3 -.25L.8 .5L.2 .5L.2 .95L-.2 .95L-.2 .5L-.8 .5L-.3 -.25L-.6 -.25Z"
FISH = "M-.95 0C-.5 -.7 .2 -.65 .5 -.12L.95 -.55L.95 .55L.5 .12C.2 .65 -.5 .7 -.95 0Z"
SHROOM = "M-.95 .1C-.95 -1.2 .95 -1.2 .95 .1L.35 .15L.4 .9L-.4 .9L-.35 .15Z"
APPLE = "M0 -.45C.4 -.8 1 -.5 .9 .1C.8 .7 .4 1.05 0 .85C-.4 1.05 -.8 .7 -.9 .1C-1 -.5 -.4 -.8 0 -.45Z"
CROWN = "M-.9 .75L-1 -.6L-.45 0L0 -.8L.45 0L1 -.6L.9 .75Z"
LEAF = "M-.85 .85C-1.1 -.4 -.2 -1 .95 -.95C1 .3 .3 1.1 -.85 .85Z"
GEM = "M-.55 -.7L.55 -.7L1 -.15L0 .95L-1 -.15Z"
GHOST = "M-.75 .95L-.75 -.2C-.75 -1.2 .75 -1.2 .75 -.2L.75 .95L.35 .65L0 .95L-.35 .65Z"

MINI = dict(heart=HEART, star=STAR, bolt=BOLT, cat=CAT, moon=MOON, drop=DROP, house=HOUSE, cloud=CLOUD, tree=TREE,
            fish=FISH, mushroom=SHROOM, apple=APPLE, crown=CROWN, leaf=LEAF, gem=GEM, ghost=GHOST)

BIG = dict(
    heart=_f(HEART), star=_f(STAR), moon=_f(MOON), bolt=_f(BOLT),
    sun=_r(0, 0, .42) + "".join(_s(f"M{.7 * np.cos(a):.2f} {.7 * np.sin(a):.2f}L{.9 * np.cos(a):.2f} {.9 * np.sin(a):.2f}", .18) for a in np.arange(8) * np.pi / 4),
    cloud=_s(CLOUD),
    cat=_s(CAT, .22) + _c(-.38, -.02, .13) + _c(.38, -.02, .13) + _s("M-.22 .38C-.1 .5 0 .45 0 .32C0 .45 .1 .5 .22 .38", .14),
    flower="".join(_c(round(.56 * np.cos(a), 2), round(.56 * np.sin(a), 2), .38) for a in np.arange(5) * 2 * np.pi / 5 - np.pi / 2) + _c(0, 0, .24, "W"),
    mushroom=_f("M-.95 .1C-.95 -1.2 .95 -1.2 .95 .1Z") + _c(-.4, -.32, .2, "W") + _c(.35, -.42, .2, "W") + _s("M-.32 .2L-.36 .85L.36 .85L.32 .2", .2),
    apple=_f(APPLE) + _s("M0 -.5C0 -.75 .1 -.9 .25 -.98", .16) + _w("M-.6 .0C-.6 -.3 -.4 -.4 -.3 -.35C-.45 -.2 -.45 .1 -.5 .2Z"),
    house=_s("M-.75 -.1L-.75 .85L.75 .85L.75 -.1M-.95 .05L0 -.85L.95 .05", .22) + _f("M-.2 .85L-.2 .25L.2 .25L.2 .85Z"),
    note=_c(-.55, .62, .32) + _c(.6, .45, .32) + _s("M-.3 .6L-.3 -.65L.85 -.85L.85 .4", .2) + _s("M-.3 -.45L.85 -.65", .26),
    smile=_r(0, 0, .85, .2) + _c(-.32, -.2, .13) + _c(.32, -.2, .13) + _s("M-.42 .25C-.2 .55 .2 .55 .42 .25", .17),
    cup=_f("M-.8 -.25L.45 -.25L.35 .8L-.7 .8Z") + _s("M.45 0C1 -.1 1 .55 .42 .5", .18) + _s("M-.45 -.5C-.6 -.7 -.3 -.75 -.45 -.95M.05 -.5C-.1 -.7 .2 -.75 .05 -.95", .14),
    fish=_f(FISH) + _c(-.5, -.12, .11, "W"),
    paw=_f("M0 .0C.45 0 .75 .5 .55 .78C.35 1 .2 .8 0 .8C-.2 .8 -.35 1 -.55 .78C-.75 .5 -.45 0 0 0Z") + _c(-.75, -.1, .22) + _c(-.3, -.55, .24) + _c(.3, -.55, .24) + _c(.75, -.1, .22),
    balloon=_f("M0 -.95C.55 -.95 .7 -.5 .6 -.15C.5 .15 .2 .35 0 .4C-.2 .35 -.5 .15 -.6 -.15C-.7 -.5 -.55 -.95 0 -.95Z") + _s("M0 .4C.2 .6 -.2 .75 0 .98", .13),
    ghost=_f(GHOST) + _c(-.26, -.25, .15, "W") + _c(.26, -.25, .15, "W"),
    planet=_c(0, 0, .52) + _s("M-.95 .38C-.6 .6 .7 .05 .95 -.38", .17),
    leaf=_f(LEAF) + '<path d="M-.7 .7L.4 -.4" fill="none" stroke="W" stroke-width=".14" stroke-linecap="round"/>',
)
NAMES = sorted(set(BIG) | set(MINI))


def big(name, x, y, half, angle, ink, paper):
    body = BIG[name].replace('"K"', f'"{ink}"').replace('"W"', f'"{paper}"')
    return f'<g transform="translate({x:g} {y:g}) rotate({angle:.0f}) scale({half * .94:.3f})">{body}</g>'


def pack(free, rng, names, fill=.6):
    """Drop icons of mixed sizes into free squares, big ones first. Returns [(name, x, y, half, angle)]."""
    free = free.copy()
    n, budget, out = len(free), free.sum() * fill, []
    order = []
    for size, cap in ((7, 2), (6, 2), (5, 5), (4, 12)):
        placed = 0
        spots = [(y, x) for y in range(n - size + 1) for x in range(n - size + 1)]
        rng.shuffle(spots)
        for y, x in spots:
            if placed == cap or budget < size * size:
                break
            if free[y:y + size, x:x + size].all():
                order = order or rng.sample(names, len(names))
                out.append((order.pop(), x + size / 2, y + size / 2, size / 2, rng.uniform(-12, 12)))
                free[max(0, y - 0):y + size, max(0, x - 0):x + size] = False
                budget -= size * size
                placed += 1
    return out
