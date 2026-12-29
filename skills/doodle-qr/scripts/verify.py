"""Scan stress test: does the finished picture decode to exactly the expected text, on several decoders?"""
import cv2
import numpy as np

try:
    import zxingcpp
except ImportError:
    zxingcpp = None
try:
    from pyzbar import pyzbar
except Exception:  # needs the libzbar shared library
    pyzbar = None


def _zxing(im):
    return [r.text for r in zxingcpp.read_barcodes(im, formats=zxingcpp.BarcodeFormat.QRCode)]


def _zbar(im):
    return [r.data.decode("utf-8", "replace") for r in pyzbar.decode(im, symbols=[pyzbar.ZBarSymbol.QRCODE])]


def _opencv(im):
    return [cv2.QRCodeDetector().detectAndDecode(im)[0]]


def decoders():
    d = {}
    if zxingcpp:
        d["zxing"] = _zxing
    if pyzbar:
        d["zbar"] = _zbar
    d["opencv"] = _opencv
    return d


def conditions(img, modules):
    """Yield (name, image) for camera-like distortions. `modules` = width in modules incl. quiet zone."""
    h, w = img.shape[:2]
    rng = np.random.default_rng(1)

    def at(ppm):
        s = ppm * modules / w
        return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)

    base = at(10)
    n = base.shape[0]
    yield "clean", base
    yield "small (4px/module)", at(4)
    yield "tiny (3px/module)", at(3)
    yield "soft focus", cv2.GaussianBlur(base, (0, 0), 2.5)
    yield "blurry", cv2.GaussianBlur(base, (0, 0), 4)
    yield "low contrast", (base * 0.45 + 90).astype(np.uint8)
    yield "noisy", np.clip(cv2.GaussianBlur(base, (0, 0), 1.5) + rng.normal(0, 22, base.shape), 0, 255).astype(np.uint8)
    pad = cv2.copyMakeBorder(base, n // 4, n // 4, n // 4, n // 4, cv2.BORDER_CONSTANT, value=(225, 225, 225))
    m = pad.shape[0]
    for deg in (12, 90, 200):
        M = cv2.getRotationMatrix2D((m / 2, m / 2), deg, 0.95)
        yield f"rotated {deg}°", cv2.warpAffine(pad, M, (m, m), borderValue=(225, 225, 225))
    src = np.float32([[0, 0], [m, 0], [m, m], [0, m]])
    dst = np.float32([[m * .14, m * .10], [m * .90, m * .02], [m * .98, m * .95], [m * .03, m * .88]])
    yield "tilted", cv2.warpPerspective(pad, cv2.getPerspectiveTransform(src, dst), (m, m), borderValue=(225, 225, 225))
    grad = np.linspace(0.45, 1.05, n)[None, :, None]
    yield "uneven light", np.clip(base * grad, 0, 255).astype(np.uint8)


def scan(img, modules, expect, quick=False):
    """Return {decoder: {condition: True/False}}. A decode to any *other* text counts as a failure."""
    use = decoders()
    if quick and len(use) > 1:      # animations: many frames, so skip the reader that is not scored anyway
        use.pop("opencv")
    out = {k: {} for k in use}
    for name, im in conditions(img, modules):
        im = np.ascontiguousarray(im)
        for d, f in use.items():
            try:
                out[d][name] = expect in f(im)
            except Exception:
                out[d][name] = False
    return out


def between(frames, modules, expect):
    """A camera may catch the screen half way through a frame change (top half new, bottom half old).
    Those shots are allowed to fail, since the next one lands on a whole frame, but it is good to know."""
    f = next(iter(decoders().values()))
    hit = 0
    for a, b in zip(frames, frames[1:] + frames[:1]):
        x, y = np.array(a), np.array(b)
        x[: len(x) // 2] = y[: len(y) // 2]
        hit += expect in f(np.ascontiguousarray(x[:, :, ::-1]))
    return f"{hit}/{len(frames)} still decode"


def score(result):
    """Phone-like readers sample module centres, as zxing and zbar do. OpenCV's detector averages whole
    cells, so freehand strokes defeat it by design: it is reported but only scored if nothing else is installed."""
    refs = [result[k] for k in ("zxing", "zbar") if k in result] or [result["opencv"]]
    return sum(sum(r.values()) / len(r) for r in refs) / len(refs)
