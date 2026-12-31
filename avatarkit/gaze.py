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
    """The whole iris, as it would look with no lid over it: (colour, alpha 0-1).

    Wide-open eyes show its top, which the base hides. What the base shows of the upper
    half isn't usable as it is either: the lid casts a shadow over it whose edge, an arc
    following the lid, reads as a line once the lid is raised, and the lid's line and
    reddish shading reach into it. So the upper half is drawn anew: per column, a
    gradient from the iris's colour just under the middle up to its own darkest top
    colour (anime irises are darkest at the top), with the base's highlights and pupil
    put back. The lower half is the base's, minus the eye's white where the drawing is
    narrower than the ellipse and any reddish strokes, which are filled from the clean
    iris around them. The outline ring is drawn round it all in the dark shade it has
    where it shows, and the seam is blurred.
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
    cols = np.nonzero(ell.any(axis=0))[0]
    cx = float(cols.mean())
    inner = dist <= -1.5 * k
    ring = ell & ~inner
    yb = cy - 0.05 * ry                         # where the drawn-anew upper half ends
    upper = ell & (yy < yb)
    lower = ell & ~upper
    # the base's highlights: white blobs inside the iris (the eye's white runs on out of it)
    white = (sat < 0.12) & (lum > 0.85 * 255)
    highlight = np.zeros_like(white)
    for comp in _components(white & visible):
        ys_, xs_ = comp[:, 0], comp[:, 1]
        if inner[ys_, xs_].all() and len(comp) >= 2:
            highlight[ys_, xs_] = True
    # the pupil: the dark, unsaturated blob nearest the middle
    pupil = _nearest_big(visible & inner & (lum < 0.2 * 255) & ((sat < 0.45) | near), (cx, cy), int(4 * k * k))
    pupil = _fill_holes(pupil) & ell
    # the lower half: the base, less what isn't iris
    pale = (sat < 0.15) & (lum > 0.45 * 255)
    foreign = (~near & (sat > 0.15) & (lum > 0.15 * 255)) | (pale & ~highlight)
    clean = lower & visible & ~foreign
    out = rgb.copy()
    ring_dark = None
    shown_ring = ring & clean & (yy > cy)
    if shown_ring.sum() > 5:
        ring_dark = np.median(base[shown_ring][lum[shown_ring] <= np.percentile(lum[shown_ring], 40)], axis=0)
    gap = lower & ~clean
    if ring_dark is not None:
        out[gap & ring] = ring_dark
        out = _spread(out, clean | (gap & ring), gap & inner)
    else:
        out = _spread(out, clean, gap)
    # the upper half: a gradient per column
    band = visible & near & (sat > 0.2) & (yy < cy - 0.2 * ry) & ~highlight
    if band.sum() < 5:
        band = visible & near & (sat > 0.2)
    top = np.median(base[band], axis=0) * 0.82
    y0 = int(np.ceil(yb))
    ref = np.zeros((w, 3), np.float32)
    have = np.zeros(w, bool)
    for x in cols:
        rows = [y for y in range(y0, y0 + int(3 * k) + 1) if y < h and lower[y, x] and inner[y, x]
                and not pupil[y, x] and not highlight[y, x]]
        if rows:
            ref[x] = np.median(out[rows, x], axis=0)
            have[x] = True
    if have.any():
        xs_have = np.nonzero(have)[0]
        for c in range(3):                      # columns without one (the sides): nearest
            ref[:, c] = np.interp(np.arange(w), xs_have, ref[xs_have, c])
    else:
        ref[:] = top
    # smoothed sideways, or each column's own shade makes a stripe up the iris
    sig = 2.5 * k
    kx = np.exp(-0.5 * (np.arange(-int(3 * sig), int(3 * sig) + 1) / sig) ** 2)
    kx /= kx.sum()
    pad = len(kx) // 2
    for c in range(3):
        ref[:, c] = np.convolve(np.pad(ref[:, c], pad, mode="edge"), kx, mode="valid")
    ytop = cy - ry
    t = np.clip((yb - yy) / max(1.0, yb - ytop), 0, 1) ** 0.7     # 0 at the middle, 1 at the top
    grad = ref[None, :, :] * (1 - t[..., None]) + top[None, None, :] * t[..., None]
    out[upper] = np.broadcast_to(grad, (h, w, 3))[upper]
    if ring_dark is not None:
        # the outline, its inner edge anti-aliased (a hard one stair-stepped)
        f = np.clip(dist + 1.5 * k + 0.5, 0, 1)[..., None]
        drawn = upper & (dist > -1.5 * k - 1)
        out[drawn] = (out * (1 - f) + ring_dark * f)[drawn]
    # with a pixel of their own anti-aliasing round them
    grown = np.asarray(Image.fromarray(((highlight | pupil) * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(3))) > 0
    keep_art = grown & upper & inner & visible
    out[keep_art] = base[keep_art]
    # no hard seam at the middle: blur across it, not over the outline, highlights, pupil
    r = max(1, int(1.5 * k))
    seam = ell & (np.abs(yy - yb) <= r) & inner & ~keep_art
    soft = np.stack([np.asarray(Image.fromarray(np.clip(out[..., c], 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(0.8 * k)), np.float32) for c in range(3)], axis=-1)
    out[seam] = soft[seam]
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
        # its top under the lid: the ellipse reaches past where the iris shows (a little
        # short and the white showed between the iris and the lid)
        lid = min(np.polyval(ce, x) for x in np.linspace(cx - 0.5 * rx, cx + 0.5 * rx, 9))
        need = min(ys.min(), lid) - 3.0 * k
        if cy - ry > need:
            bottom = cy + ry
            ry = (bottom - need) / 2
            cy = bottom - ry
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


def up_to_the_lines(face: np.ndarray, white: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """The whites grown over the pale, anti-aliased pixels between them and the lid's
    line (up to 2 k): drawn through a mask that faded there, the iris was half
    transparent over the eye's grey edge, a pale line between the iris and the lid."""
    lum = face.mean(axis=2)
    skin = skin_colour(face, geo)
    ok = (lum > 0.4 * 255) & (_sat(face) < 0.15) & (np.abs(face - skin).max(axis=2) > 18)
    out = white.copy()
    for _ in range(max(1, int(round(2 * geo.k)))):
        grown = np.asarray(Image.fromarray((out * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) > 0
        out = out | (grown & ok)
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


def eye_ink(base: np.ndarray, geo: FaceGeometry, faint: float = 40, reach: float = 28) -> np.ndarray:
    """0-1 over the base's eyes and their line work (lid lines, lashes, whites, irises),
    grown a little: where an eye frame is taken whole. The diff-limited mask covered the
    base's upper lashes at partial alpha, so they showed as faint arcs above a squint's
    lowered lids. Not the base's brows. `faint`: how far from the skin's colour counts
    as ink (lower takes in faint creases and lower lashes too); `reach`: how far above
    the eye's centre, in k (a large eye's outer crease sat above the usual box)."""
    k = geo.k
    h, w = base.shape[:2]
    skin = skin_colour(base, geo)
    brows = np.asarray(Image.fromarray((find_brows(base, geo) * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(int(2 * k) * 2 + 1))) > 0
    ink = (np.abs(base - skin).max(axis=2) > faint) & ~brows
    out = np.zeros((h, w), bool)
    for ex, ey in (geo.lm.eye_left, geo.lm.eye_right):
        x0, y0, x1, y1 = _eye_box(geo, ex, ey, base.shape)
        y0 = max(0, min(y0, int(ey - reach * k)))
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


def rest(white: np.ndarray, ellipses: list[tuple]) -> int:
    """How far down (px) the irises sit in a frame at rest. 0 while the iris's centre is
    within the frame's opening; in a squint, whose upper lid comes down past the centre,
    the irises drop so their centre (the pupil) is in the middle of the slit, as drawn
    in a grumpy look: else only their bottom edge shows and the eyes look blank."""
    drops = []
    for cx, cy, rx, ry in ellipses:
        cols = white[:, max(0, int(cx - 0.3 * rx)):int(cx + 0.3 * rx) + 1]
        rows = np.nonzero(cols.any(axis=1))[0]
        if rows.size and cy < rows.min():
            drops.append((rows.min() + rows.max()) / 2 - cy)
    return int(round(float(np.mean(drops)))) if len(drops) == len(ellipses) else 0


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
