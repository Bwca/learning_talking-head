"""Moving eyes: the iris as its own layer, slid inside the eye's white.

The set supplies `eyes_empty`: the face with plain white eyeballs. Its eye region is
the empty eye the page draws over the base's; the irises are cut from the base and
drawn on top, shifted by the gaze, through a mask of the empty eye's whites, so they
slide under the lids instead of over them.

Cutting the iris: below the lid line (its lower edge fitted as one smooth curve, so a
dark band at the top of the iris isn't mistaken for it) and inside the eye's outline,
the white is the unsaturated part and the iris the coloured one. An ellipse is fitted
to the iris, which brings its outline and highlights with it; its top, hidden under
the lid, is drawn in from its own colours (see _complete_top), so it can move without showing
a flat cut. Everything is measured in eye-distance units (k), as elsewhere.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .imaging import FaceGeometry, _components, _fit_curve, eye_curves, find_brows, skin_colour


def _sat(arr: np.ndarray) -> np.ndarray:
    mx, mn = arr.max(axis=2), arr.min(axis=2)
    return (mx - mn) / np.maximum(mx, 1)


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """mask plus every region it encloses (highlights inside the iris, the pupil)."""
    outside = np.zeros_like(mask)
    free = ~mask
    border = np.zeros_like(mask)
    border[0, :] = border[-1, :] = True
    border[:, 0] = border[:, -1] = True
    for comp in _components(free):
        ys, xs = comp[:, 0], comp[:, 1]
        if border[ys, xs].any():
            outside[ys, xs] = True
    return ~outside


def _nearest_big(mask: np.ndarray, near: tuple[float, float], min_px: int) -> np.ndarray:
    """The component closest to `near` (x, y), preferring big ones."""
    best, score = None, None
    for comp in _components(mask):
        if len(comp) < min_px:
            continue
        d = np.hypot(comp[:, 0].mean() - near[1], comp[:, 1].mean() - near[0]) - 0.02 * len(comp)
        if score is None or d < score:
            best, score = comp, d
    out = np.zeros_like(mask)
    if best is not None:
        out[best[:, 0], best[:, 1]] = True
    return out


def _eye_box(geo: FaceGeometry, ex: float, ey: float, shape) -> tuple[int, int, int, int]:
    k = geo.k
    h, w = shape[:2]
    return (max(0, int(ex - 40 * k)), max(0, int(ey - 28 * k)), min(w, int(ex + 40 * k)), min(h, int(ey + 26 * k)))


def _hue(arr: np.ndarray) -> np.ndarray:
    """Hue in degrees (0-360) of RGB pixels (..., 3)."""
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    mx, mn = arr.max(axis=-1), arr.min(axis=-1)
    d = np.maximum(mx - mn, 1e-3)
    h = np.where(mx == r, (g - b) / d % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4))
    return h * 60


def _spread(rgb: np.ndarray, known: np.ndarray, todo: np.ndarray) -> np.ndarray:
    """rgb with the `todo` pixels filled from their known neighbours, ring by ring inwards."""
    out, known = rgb.copy(), known.copy()
    todo = todo & ~known
    while todo.any():
        acc = np.zeros_like(out)
        n = np.zeros(known.shape, np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            k_ = np.roll(known, (dy, dx), axis=(0, 1))
            acc += np.roll(out * known[..., None], (dy, dx), axis=(0, 1))
            n += k_
        step = todo & (n > 0)
        if not step.any():
            break
        out[step] = acc[step] / n[step][:, None]
        known |= step
        todo &= ~step
    return out


def _complete_top(base: np.ndarray, rgb: np.ndarray, visible: np.ndarray, ell: np.ndarray, dist: np.ndarray,
                  cy: float, ry: float, k: float) -> tuple[np.ndarray, np.ndarray]:
    """The iris with its top, hidden under the lid, drawn in: (colour, alpha 0-1).

    Wide-open eyes show it. A flat cap with a straight edge read as a cut, with the lid's
    line and reddish shading, and some of the eye's white, along its edges. So what is
    kept is what is clearly iris: its colour (by hue), dark pixels (pupil, line work)
    and highlights away from its edge, and the small gaps they enclose. The rest inside
    the outline, down to a little past the middle, is drawn in with the iris's own top
    colour, a little darker towards the top (anime irises are darkest there), and the
    outline ring is redrawn round it in the darker shade it has where it shows.
    """
    h, w = visible.shape
    yy = np.arange(h)[:, None]
    sat, lum = _sat(base), base.mean(axis=2)
    hue = _hue(base)
    colour = visible & (sat > 0.25)
    if colour.sum() < 10:
        return rgb, visible.astype(np.float32)
    h0 = float(np.median(hue[colour]))
    near = np.abs((hue - h0 + 180) % 360 - 180) < 30
    top_band = yy < cy - 0.35 * ry
    inner = dist <= -2.0 * k
    keep = visible & (
        (near & (sat > 0.2)) |
        ((lum < 0.3 * 255) & inner & ~top_band & (near | (sat < 0.3))) |
        ((lum > 0.9 * 255) & (sat < 0.12) & inner))
    # the iris's main body, with the small gaps it encloses (anti-aliased edges)
    keep = _nearest_big(keep, (float(np.nonzero(ell.any(axis=0))[0].mean()), cy), 10) | \
        (keep & ~top_band & inner)
    low = yy >= cy + 0.3 * ry               # the lower part shows in the base as it is
    keep = (_fill_holes(keep) | low) & visible
    # but not the lid's reddish strokes it encloses, nor the eye's white at its edge
    white = (sat < 0.1) & (lum > 0.8 * 255)
    edge_white = np.zeros_like(white)
    for comp in _components(white):
        if (~ell[comp[:, 0], comp[:, 1]]).any():          # runs on out of the iris: the eye's white
            edge_white[comp[:, 0], comp[:, 1]] = True
    keep &= ~edge_white
    hidden = ell & ~keep & ~low
    # the lid's reddish strokes the iris encloses are painted over from around them
    patch = keep & ~low & ~near & (sat > 0.15) & (lum > 0.15 * 255)
    keep &= ~patch
    # where the iris is drawn narrower than its ellipse, low down, it is drawn out to it
    pale = (sat < 0.15) & (lum > 0.45 * 255)
    gap = ell & low & (~keep | (pale & (dist > -4 * k)))
    keep &= ~gap
    out = rgb.copy()
    band = keep & near & (sat > 0.2) & (yy < cy - 0.2 * ry)
    if band.sum() < 5:
        band = keep & near & (sat > 0.2)
    top_colour = np.median(base[band], axis=0)
    ytop = cy - ry
    shade = 0.82 + 0.18 * np.clip((yy - ytop) / max(1.0, 0.65 * ry), 0, 1)
    out[hidden] = np.broadcast_to(top_colour[None, None, :] * shade[..., None], (h, w, 3))[hidden]
    ring = (dist > -1.5 * k) & (dist <= 0.5)
    shown_ring = ring & keep & (yy > cy)
    if shown_ring.sum() > 5:
        dark = base[shown_ring][lum[shown_ring] <= np.percentile(lum[shown_ring], 40)]
        out[ring & (hidden | gap)] = np.median(dark, axis=0)
    # filled from the clean iris around them, not from pale anti-aliased edge pixels
    clean = keep & ~pale
    out = _spread(out, clean | hidden | (ring & gap), patch | gap)
    # no hard seam where the drawn-in part meets what shows: blur across it
    seam = np.zeros_like(hidden)
    seam[1:] |= hidden[1:] & keep[:-1]
    seam[:-1] |= hidden[:-1] & keep[1:]
    seam[:, 1:] |= hidden[:, 1:] & keep[:, :-1]
    seam[:, :-1] |= hidden[:, :-1] & keep[:, 1:]
    r = max(1, int(1.5 * k))
    near_seam = np.asarray(Image.fromarray((seam * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(r * 2 + 1))) > 0
    soft = np.stack([np.asarray(Image.fromarray(np.clip(out[..., c], 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(0.8 * k)), np.float32) for c in range(3)], axis=-1)
    blend = near_seam & (keep | hidden) & ~ring
    out[blend] = soft[blend]
    return out, ell.astype(np.float32)


def _fit_outline(white: np.ndarray, guess: tuple[float, float, float, float],
                 k: float) -> tuple[float, float, float, float] | None:
    """The iris's ellipse (cx, cy, rx, ry), fitted to its edge against the eye's white:
    along rays from the guessed centre, inwards from the white to the first pixel that
    isn't. Rays that meet no white (under the lid) are left out. None when too few rays meet it, or the fit is
    far from the guess."""
    cx, cy, rx, ry = guess
    h, w = white.shape
    P = []
    for a in np.linspace(0, 2 * np.pi, 180, endpoint=False):
        dx, dy = np.cos(a), np.sin(a)
        # inwards from the white just outside the guess, to the first pixel that isn't
        # white (from inside, the highlights would stop the ray first)
        inside_white = False
        for t in np.arange(1.35, 0.6, -0.02):
            x, y = cx + dx * rx * t, cy + dy * ry * t
            xi, yi = int(round(x)), int(round(y))
            if not (0 <= xi < w and 0 <= yi < h):
                break
            if white[yi, xi]:
                inside_white = True
            elif inside_white:
                P.append((x + dx * 0.5, y + dy * 0.5))
                break
    if len(P) < 40:
        return None
    P = np.array(P)
    for _ in range(3):                          # least squares, then again without outliers
        X, Y = P[:, 0], P[:, 1]
        # a circle in coordinates squeezed by the guess's height/width: the top, under
        # the lid, gives no points, so the height is held to the width
        U, V = (X - cx) / rx, (Y - cy) / ry
        A = np.stack([U, V, np.ones_like(U)], axis=1)
        sol, *_ = np.linalg.lstsq(A, U * U + V * V, rcond=None)
        c, d, e = sol
        g = e + c * c / 4 + d * d / 4
        if g <= 0:
            return None
        fx, fy = cx + c / 2 * rx, cy + d / 2 * ry
        frx, fry = np.sqrt(g) * rx, np.sqrt(g) * ry
        r = np.sqrt(((X - fx) / frx) ** 2 + ((Y - fy) / fry) ** 2)
        P = P[np.abs(r - 1) < 0.06] if (np.abs(r - 1) < 0.06).sum() >= 30 else P
    if abs(fx - cx) > 0.3 * rx or abs(frx - rx) > 0.3 * rx or abs(fry - ry) > 0.35 * ry:
        return None
    return float(fx), float(fy), float(frx), float(fry)


def irises(base: np.ndarray, geo: FaceGeometry) -> tuple[list[dict], str]:
    """Per eye, the iris cut from the base: {layer (RGBA, full size), visible (the part
    the base shows), ellipse (cx, cy, rx, ry)}, left eye first. Returns ([], why) when the eyes don't show one."""
    k = geo.k
    h, w = base.shape[:2]
    lum = base.mean(axis=2)
    sat = _sat(base)
    skin = skin_colour(base, geo)
    sl = float(skin.mean())
    line = (lum < 0.08 * sl) | ((lum < 0.45 * sl) & (sat < 0.35))     # line work: black or dark grey
    curves = eye_curves(base, geo)
    if len(curves) != 2:
        return [], "the lid lines of both eyes weren't found"
    yy, xx = np.mgrid[0:h, 0:w]
    out = []
    for (ct, cb, xl, xr, th), (ex, ey) in zip(curves, (geo.lm.eye_left, geo.lm.eye_right)):
        # the lid line's lower edge: the run of line pixels down from its top, fitted
        X, E = [], []
        for x in range(xl, xr + 1):
            t, n = int(round(np.polyval(ct, x))), 0
            while t + n < h and line[t + n, x] and n < 12 * k:
                n += 1
            X.append(x)
            E.append(t + max(n, 1))
        ce, _ = _fit_curve(X, E, 1.0 * k)
        # the opening: under that edge, above the eye's lowest line, not skin
        opening = np.zeros((h, w), bool)
        ext = int(12 * k)
        for x in range(max(0, xl - ext), min(w, xr + ext + 1)):
            t, b = int(np.ceil(np.polyval(ce, x))), int(round(np.polyval(cb, x)))
            if b > t:
                opening[t:b, x] = np.abs(base[t:b, x] - skin).max(axis=1) > 40
        lo = lum[opening]
        if lo.size < 50 * k * k:
            return [], "no eye opening found under the lid line"
        white = opening & (sat < 0.22) & (lum > 0.55 * lo.max())
        x0, y0, x1, y1 = _eye_box(geo, ex, ey, base.shape)
        box = np.zeros((h, w), bool)
        box[y0:y1, x0:x1] = True
        iris = _nearest_big(opening & ~white & (sat > 0.25) & box, (ex, ey), int(30 * k * k))
        if not iris.any():
            return [], "no coloured iris inside the eye's white"
        ys, xs = np.nonzero(iris)
        # the ellipse: centre and half-width from the widest rows, plus the dark outline
        rows = {y: (xs[ys == y].min(), xs[ys == y].max()) for y in np.unique(ys)}
        wide = sorted(rows.values(), key=lambda v: v[1] - v[0])[-max(3, len(rows) // 5):]
        left, right = np.median([v[0] for v in wide]), np.median([v[1] for v in wide])
        cx, rx = (left + right) / 2, (right - left) / 2 + 0.5 + 2.0 * k
        bottom = np.percentile(ys, 99) + 2.0 * k
        ry = max(rx * 1.1, (bottom - ys.min()) / 2)
        cy = bottom - ry
        # refined: fitted to where the drawn outline meets the white, so the ellipse is
        # the iris as drawn (the colour's extent plus a fixed margin missed a thicker
        # outline on one side, which then showed as a dark arc inside it)
        fit = _fit_outline(white, (cx, cy, rx, ry), k)
        if fit is not None:
            cx, cy, rx, ry = fit
        ell = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1
        # what of it shows: inside the ellipse, the opening (white and iris joined up)
        shown = _nearest_big((opening | ell & opening) & box, (cx, cy), int(30 * k * k))
        shown &= white | ell
        shown[y0:y1, x0:x1] = _fill_holes(shown[y0:y1, x0:x1])
        visible = ell & shown
        rgba = np.zeros((h, w, 4), np.float32)
        rgba[..., :3] = base
        dist = (np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2) - 1) * min(rx, ry)
        rgba[..., :3], alpha = _complete_top(base, rgba[..., :3], visible, ell, dist, cy, ry, k)
        # a soft rim, a pixel wide
        rgba[..., 3] = alpha * np.clip(0.5 - dist, 0, 1) * 255
        out.append({"layer": rgba, "visible": visible, "ellipse": (float(cx), float(cy), float(rx), float(ry))})
    return out, "irises cut from the base"


def whites(face: np.ndarray, geo: FaceGeometry, centres: list[tuple[float, float]]) -> np.ndarray:
    """The eyes' whites in an empty-eye face: bright, unsaturated, not skin, around each
    centre (x, y); holes closed. One mask for both eyes."""
    k = geo.k
    lum = face.mean(axis=2)
    skin = skin_colour(face, geo)
    cand = (_sat(face) < 0.08) & (lum > 0.82 * 255) & (np.abs(face - skin).max(axis=2) > 18)
    out = np.zeros(face.shape[:2], bool)
    for cx, cy in centres:
        x0, y0, x1, y1 = _eye_box(geo, cx, cy, face.shape)
        sub = np.zeros_like(cand)
        sub[y0:y1, x0:x1] = cand[y0:y1, x0:x1]
        comp = _nearest_big(sub, (cx, cy), int(20 * k * k))
        comp[y0:y1, x0:x1] = _fill_holes(comp[y0:y1, x0:x1])
        out |= comp
    return out


def take_whites(composite: np.ndarray, aligned: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """The empty eye, whole: the transplant keeps only strong changes, which left a pale
    ring of the old iris in the white. Inside the aligned image's whites (grown a pixel
    or two), take the aligned image as it is."""
    centres = [geo.lm.eye_left, geo.lm.eye_right]
    m = whites(aligned, geo, centres)
    grown = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
    a = np.asarray(grown.filter(ImageFilter.GaussianBlur(0.7)), np.float32)[..., None] / 255
    return composite * (1 - a) + aligned * a


def eye_ink(base: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """0-1 over the base's eyes and their line work (lid lines, lashes, whites, irises),
    grown a little: where an eye frame is taken whole. The diff-limited mask covered the
    base's upper lashes at partial alpha, so they showed as faint arcs above a squint's
    lowered lids. Not the base's brows."""
    k = geo.k
    h, w = base.shape[:2]
    skin = skin_colour(base, geo)
    brows = np.asarray(Image.fromarray((find_brows(base, geo) * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(int(2 * k) * 2 + 1))) > 0
    ink = (np.abs(base - skin).max(axis=2) > 40) & ~brows
    out = np.zeros((h, w), bool)
    for ex, ey in (geo.lm.eye_left, geo.lm.eye_right):
        x0, y0, x1, y1 = _eye_box(geo, ex, ey, base.shape)
        out[y0:y1, x0:x1] = ink[y0:y1, x0:x1]
    grown = Image.fromarray((out * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(2 * k) * 2 + 1))
    return np.asarray(grown.filter(ImageFilter.GaussianBlur(0.7 * k)), np.float32) / 255


def without_own_brows(mask: np.ndarray, aligned: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """An eye frame brings the lids, never brows: drop the image's own brows (an angry
    squint's are pulled down, below where the base's are guarded)."""
    k = geo.k
    b = find_brows(aligned, geo)
    # a wide-open eye's lashes reach far up into the finder's box and join its finds:
    # the lid line and lashes, within 16 k above the frame's whites, are never brows
    yy = np.arange(b.shape[0])[:, None]
    for c in (geo.lm.eye_left, geo.lm.eye_right):
        wm = whites(aligned, geo, [c])
        cols = np.nonzero(wm.any(axis=0))[0]
        if cols.size < 10 * k:
            continue
        tops = np.array([np.nonzero(wm[:, x])[0].min() for x in cols], np.float32)
        x0, x1 = max(0, int(cols.min() - 14 * k)), min(b.shape[1], int(cols.max() + 14 * k))
        top = np.interp(np.arange(x0, x1), cols, tops)[None, :]
        b[:, x0:x1] &= ~(yy > top - 16 * k)
    if not b.any():
        return mask
    grown = Image.fromarray((b * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(3 * k) * 2 + 1))
    soft = np.asarray(grown.filter(ImageFilter.GaussianBlur(1.5 * k)), np.float32) / 255
    return mask * (1 - soft)


def room(white: np.ndarray, ellipses: list[tuple]) -> dict:
    """How far the irises can move, in pixels: 0.65 of the white beside the roomier eye's
    iris, across the middle of its height (a squint's slit, lower down: the rows of the
    iris's height that have white, also when the slit has white in fewer than half of the
    middle rows). Irises often sit close to the inner corners;
    the tighter one then slides partly under its corner, as real ones do (averaging the
    two halved the range). Up: a fifth of the iris's height; down stays small, since
    its hidden top is made up."""
    left, right = [], []
    for cx, cy, rx, ry in ellipses:
        L, R = [], []
        rows = range(int(cy - 0.3 * ry), int(cy + 0.5 * ry))
        # (a slit that only grazes the middle rows gives the narrow ends of its white)
        if sum(white[r, int(cx - 3 * rx):int(cx + 3 * rx)].any() for r in rows) < len(rows) / 2:
            rows = range(int(cy - ry), int(cy + ry) + 1)
        for row in rows:
            xs = np.nonzero(white[row, int(cx - 3 * rx):int(cx + 3 * rx)])[0] + int(cx - 3 * rx)
            if xs.size:
                L.append((cx - rx) - xs.min())
                R.append(xs.max() - (cx + rx))
        if L:
            left.append(max(0.0, float(np.median(L))))
            right.append(max(0.0, float(np.median(R))))
    ry = float(np.mean([e[3] for e in ellipses]))
    return {"left": round(0.65 * float(max(left or [0])), 1), "right": round(0.65 * float(max(right or [0])), 1),
            "up": round(0.2 * ry, 1), "down": round(0.05 * ry, 1)}


def frame_measures(base: np.ndarray, frame: np.ndarray, geo: FaceGeometry) -> dict:
    """What an eye frame shows, against the base (the content checks of the frames):

    iris_left: how much of the base's iris colour is still there, where its iris is
        (an "empty" eye that still shows its irises: about 1; empty ones under 0.05).
    open_area: the frame's eye opening (its whites) over the base's (whites and iris).
        Wide eyes are larger, a squint smaller, closed eyes 0.
    Colour tests, matched to the base's iris colour: lid shading and lashes aren't iris.
    """
    found, _ = irises(base, geo)
    if not found:
        return {}
    skin = skin_colour(base, geo)
    area = np.zeros(base.shape[:2], bool)
    for e in found:
        area |= e["visible"]

    def coloured(a):
        return area & (_sat(a) > 0.25) & (np.abs(a - skin).max(axis=2) > 40)

    ref = coloured(base)
    if ref.sum() < 20:
        return {}
    colour = np.median(base[ref], axis=0)

    def iris_px(a):
        return coloured(a) & (np.abs(a - colour).max(axis=2) < 40)

    centres = [e["ellipse"][:2] for e in found]
    base_open = whites(base, geo, centres) | area
    return {"iris_left": round(float(iris_px(frame).sum() / max(1, iris_px(base).sum())), 2),
            "open_area": round(float(whites(frame, geo, centres).sum() / max(1, base_open.sum())), 2)}
