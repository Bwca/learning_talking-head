"""Moving brows: each brow as its own layer, raised and tilted by the page.

The page draws, over the base: the face without brows (`brows_bare`) and the two brows
cut from the base (`brow_l`, `brow_r`), moved by code, over the hair: as in anime,
brows sit on top of the fringe so they read in every pose. Where a strand crossed a
brow, the brow is completed across it (`bridge`).

The brow-less face comes from the set's `no_brows` image when there is one (its brow
area, aligned and colour-matched, taken whole over the base's brows), else from the
base with skin filled in where the brows were (`fill_brows`). The brows themselves
are always the base's, so they keep their exact look. Measured in eye-distance
units (k), as elsewhere.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .imaging import FaceGeometry, _components, feather, fill_brows, find_brows, skin_colour


def grow(mask: np.ndarray, r: int) -> np.ndarray:
    """mask grown by r px (a square MaxFilter)."""
    im = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(r * 2 + 1))
    return np.asarray(im) > 0


def brow_mask(base: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """The brows the finder sees, plus thin dark tips past their ends.

    The finder's box stops short of a tip drawn low at the outer end (bald-dude), which
    stayed behind as a speck when the brow moved. Only columns beside the brow are
    added, and only above the lashes.
    """
    k = geo.k
    brows = find_brows(base, geo)
    if not brows.any():
        return brows
    skin = skin_colour(base, geo)
    dark = (np.abs(base - skin).max(axis=2) > 25) & (base.mean(axis=2) < skin.mean())
    beside = ~np.broadcast_to(brows.any(axis=0), brows.shape)
    tips = grow(brows, int(8 * k)) & dark & beside
    top_eye = int(min(geo.lm.eye_left[1], geo.lm.eye_right[1]) - 10 * k)
    tips[top_eye:] = False
    # only tips that touch the brow (through other tip pixels), not stray lines nearby
    out = brows.copy()
    for pts in _components(tips):
        ys, xs = pts[:, 0], pts[:, 1]
        if grow(brows, 2)[ys, xs].any():
            out[ys, xs] = True
    return out


def hair(base: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """Hair over and around the brows (boolean): where a brow is bridged, and kept out of
    the face without brows.

    The hair's colour is learnt from the top of the area above each brow, where only
    hair can be that isn't skin (a fringe). A bald face has none there, so no hair.
    Only above the lashes: the eye's whites can be as grey as the hair.
    """
    k = geo.k
    h, w = base.shape[:2]
    skin = skin_colour(base, geo)
    brows = find_brows(base, geo)
    dark = (np.abs(base - skin).max(axis=2) > 60) & (base.mean(axis=2) < skin.mean() - 60)
    out = np.zeros((h, w), bool)
    for ex, ey in (geo.lm.eye_left, geo.lm.eye_right):
        x0, x1 = max(0, int(ex - 56 * k)), min(w, int(ex + 56 * k))
        top, y1 = max(0, int(ey - 90 * k)), int(ey - 30 * k)
        band = base[top:max(top + 1, int(ey - 72 * k)), x0:x1].reshape(-1, 3)
        not_skin = band[np.abs(band - skin).max(axis=1) > 30]
        if len(not_skin) < 0.1 * len(band):
            continue
        colour = np.median(not_skin, axis=0)
        box = base[top:y1, x0:x1]
        like = np.abs(box - colour).max(axis=2) < 40
        # shaded strands are darker than the median: the same hue, a different value
        sat = (box.max(axis=2) - box.min(axis=2)) / np.maximum(box.max(axis=2), 1)
        hair_sat = (colour.max() - colour.min()) / max(colour.max(), 1)
        like |= (np.abs(sat - hair_sat) < 0.08) & (np.abs(box - skin).max(axis=2) > 40) & \
            (box.mean(axis=2) <= colour.mean() + 20)
        # only what hangs from the fringe: a brow's soft edge can match a grey hair
        band_rows = int(ey - 72 * k) - top
        m = np.zeros((h, w), bool)
        for pts in _components(like):
            if pts[:, 0].min() < band_rows:
                m[top + pts[:, 0], x0 + pts[:, 1]] = True
        # the strands' dark outlines, beside that hair
        m |= grow(m, max(1, int(1.5 * k))) & dark & ~brows
        m[y1:] = False
        out |= m
    return out


def bare(base: np.ndarray, geo: FaceGeometry, no_brows: np.ndarray | None = None
         ) -> tuple[np.ndarray, np.ndarray, str]:
    """The base without its brows, the (0-1) area that changed, and where it came from.

    `no_brows`: the no_brows image aligned and colour-matched to the base, if any.
    """
    k = geo.k
    brows = brow_mask(base, geo)
    if not brows.any():
        return base.copy(), np.zeros(brows.shape, np.float32), "no brows found on the base"
    hair_m = hair(base, geo)
    if no_brows is None:
        out, grown = fill_brows(base, geo, brows & ~hair_m)
        # the fill runs straight across a strand over the brow: keep the hair
        ha = feather(hair_m.astype(np.float32), 0.5)[..., None]
        out = out * (1 - ha) + base * ha
        return out, grown * (1 - ha[..., 0]), "skin filled in where the brows were"
    # the brows, grown over their soft edge; the hair stays the base's
    area = grow(brows, int(3 * k)) & ~hair_m
    keep = feather(area.astype(np.float32), 1.0 * k)
    out = base * (1 - keep[..., None]) + no_brows * keep[..., None]
    return out, keep, "the brow area of no_brows"


def bridge(rgb: np.ndarray, alpha: np.ndarray, hair_m: np.ndarray, k: float) -> tuple[np.ndarray, np.ndarray]:
    """One brow completed across the hair crossing it: (colour, alpha 0-1).

    The brows are drawn over the hair (as anime does, so they read in every pose), but
    where a strand crosses a brow, the brow was never drawn. In each column the brow is
    its main run of pixels; a column is clean when no hair touches that run. Across the
    others, between clean columns, the run's top and bottom edges are interpolated and
    its colour carried at the same depth from the clean columns on either side.
    """
    h, w = alpha.shape
    solid = alpha > 0.5
    cols = np.nonzero(solid.any(axis=0))[0]
    if cols.size < 2:
        return rgb, alpha
    pad = max(1, int(1.5 * k))
    clean, top, bot = [], [], []
    for x in cols:
        ys = np.nonzero(solid[:, x])[0]
        runs = np.split(ys, np.nonzero(np.diff(ys) > 1)[0] + 1)
        run = max(runs, key=len)
        t, b = int(run[0]), int(run[-1])
        if not hair_m[max(0, t - pad):min(h, b + pad + 1), x].any():
            clean.append(x)
            top.append(t)
            bot.append(b)
    if len(clean) < 2:
        return rgb, alpha
    clean, top, bot = np.array(clean), np.array(top, np.float32), np.array(bot, np.float32)
    out_rgb, out_a = rgb.copy(), alpha.copy()
    for x in range(clean.min() + 1, clean.max()):
        if x in clean:
            continue
        r = np.searchsorted(clean, x)
        xl, xr = clean[r - 1], clean[r]
        f = (x - xl) / (xr - xl)
        t = top[r - 1] * (1 - f) + top[r] * f
        b = bot[r - 1] * (1 - f) + bot[r] * f
        for y in range(int(np.floor(t)), int(np.ceil(b)) + 1):
            u = (y - t) / max(1e-3, b - t)
            yl = int(round(top[r - 1] + u * (bot[r - 1] - top[r - 1])))
            yr = int(round(top[r] + u * (bot[r] - top[r])))
            out_rgb[y, x] = rgb[yl, xl] * (1 - f) + rgb[yr, xr] * f
            # soft at the edges, like the drawn brow's
            edge = min(y - t, b - y) + 0.5
            out_a[y, x] = max(out_a[y, x], float(np.clip(edge, 0, 1)))
    return out_rgb, out_a


def layers(base: np.ndarray, bare_face: np.ndarray, geo: FaceGeometry, hair_m: np.ndarray) -> list[dict]:
    """The two brows as RGBA layers (left of the picture first), each with its inner
    and outer end.

    A brow is what the base has and the bare face doesn't, near the brows the finder
    sees, without the hair over it, then bridged across that hair (`bridge`): the page
    draws the brows over the hair.
    """
    k = geo.k
    h, w = base.shape[:2]
    near = grow(brow_mask(base, geo), int(3 * k))
    diff = np.abs(base - bare_face).max(axis=2)
    alpha = np.clip((diff - 12) / 30, 0, 1) * near * ~hair_m
    mid = (geo.lm.eye_left[0] + geo.lm.eye_right[0]) / 2
    cols = np.arange(w)[None, :]
    out = []
    for side, sel, inner_right in (("l", cols < mid, True), ("r", cols >= mid, False)):
        rgb, a = bridge(base, alpha * sel, hair_m, k)
        a = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6)),
                       np.float32) / 255 * sel
        ys, xs = np.nonzero(a > 0.3)
        if len(xs) < 20 * k:
            return []
        end = int(3 * k)
        lo_x, hi_x = xs.min(), xs.max()
        left_end = (float(lo_x), float(np.median(ys[xs <= lo_x + end])))
        right_end = (float(hi_x), float(np.median(ys[xs >= hi_x - end])))
        inner, outer = (right_end, left_end) if inner_right else (left_end, right_end)
        out.append({"side": side, "layer": np.dstack([rgb, a * 255]), "inner": inner, "outer": outer})
    return out


def lift_range(k: float, lift_px: float) -> dict:
    """How far the page moves the brows: up by the measured (or default) lift, down by
    0.6 of it (a frown: a third barely showed on the angry recipe), and the tilt in
    degrees."""
    return {"up": round(lift_px, 1), "down": round(lift_px * 0.6, 1), "tilt": 15}
