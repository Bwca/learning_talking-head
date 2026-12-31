"""Image operations: face regions, alignment, and transplanting one region onto the base.

AI generators rarely keep hair, clothes and jewellery identical between images, so a
variant can't simply be diffed against the base. Instead the variant's face is aligned to
the base face (brute-force search over scale and shift, matching edge maps), and only the
role's region (mouth, eyes, brows) is copied over, colour-matched and feathered. For
images that were inpainted from the base, the alignment comes out as identity and the
same code applies.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .config import Landmarks

Ellipse = tuple[float, float, float, float]  # cx, cy, rx, ry


# ---------------------------------------------------------------- geometry

@dataclass
class FaceGeometry:
    """Regions derived from the three landmarks; everything scales with eye distance."""
    lm: Landmarks

    @property
    def k(self) -> float:
        (lx, _), (rx, _) = self.lm.eye_left, self.lm.eye_right
        return (rx - lx) / 115.0

    def ellipses(self, region: str) -> list[Ellipse]:
        k = self.k
        (lx, ly), (rx, ry), (mx, my) = self.lm.eye_left, self.lm.eye_right, self.lm.mouth
        mouth = [(mx, my + 6 * k, 38 * k, 30 * k)]
        # tall enough that the top lashes (~29 k up) aren't in the feathered edge;
        # blink layers are cut below the brows separately (brow_guard)
        eyes = [(lx, ly, 46 * k, 38 * k), (rx, ry, 46 * k, 38 * k)]
        # brows sit 43-52 k above the eyes; raised ("surprised") ones up to 80 k
        brows = [(lx, ly - 46 * k, 44 * k, 32 * k), (rx, ry - 46 * k, 44 * k, 32 * k)]
        return {"mouth": mouth, "eyes": eyes, "brows": brows, "upper": eyes + brows,
                "expr": mouth + eyes + brows}[region]

    @property
    def face_box(self) -> tuple[int, int, int, int]:
        """Brows to chin, eye to eye plus margin: the area used for alignment."""
        k = self.k
        (lx, ly), (rx, _), (_, my) = self.lm.eye_left, self.lm.eye_right, self.lm.mouth
        return (int(lx - 45 * k), int(ly - 45 * k), int(rx + 45 * k), int(my + 35 * k))

    @property
    def centre(self) -> tuple[float, float]:
        (lx, ly), (rx, _), (_, my) = self.lm.eye_left, self.lm.eye_right, self.lm.mouth
        return ((lx + rx) / 2, (ly + my) / 2)


def ellipse_mask(size: tuple[int, int], ellipses: list[Ellipse]) -> np.ndarray:
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    m = np.zeros((h, w), np.float32)
    for (cx, cy, rx, ry) in ellipses:
        m = np.maximum(m, (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1).astype(np.float32))
    return m


def feather(m: np.ndarray, r: float) -> np.ndarray:
    im = Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
    return np.asarray(im, dtype=np.float32) / 255.0


def inpaint_mask(size: tuple[int, int], geo: FaceGeometry, region: str, grow: float = 1.15) -> Image.Image:
    """White-on-black mask for inpainting a role's region (slightly enlarged)."""
    ells = [(cx, cy, rx * grow, ry * grow) for cx, cy, rx, ry in geo.ellipses(region)]
    m = feather(ellipse_mask(size, ells), 3 * geo.k)
    return Image.fromarray((m * 255).astype(np.uint8), "L")


# ---------------------------------------------------------------- alignment

def gray_edges(im: Image.Image) -> np.ndarray:
    g = np.asarray(im.convert("L"), dtype=np.float32)
    gx = np.abs(np.diff(g, axis=1, append=g[:, -1:]))
    gy = np.abs(np.diff(g, axis=0, append=g[-1:, :]))
    return np.minimum(gx + gy, 80.0)


def transform(im: Image.Image, s: float, dx: float, dy: float, cx: float, cy: float,
              box: tuple[int, int, int, int] | None = None) -> Image.Image:
    """Scale by s around (cx, cy), then shift by (dx, dy). Returns the whole image, or
    only `box` of the result (much faster when only a region is needed)."""
    x0, y0, x1, y1 = box or (0, 0, *im.size)
    # PIL wants the inverse map: output (x, y) -> input coords.
    a = 1.0 / s
    c = cx - a * (cx + dx) + a * x0
    f = cy - a * (cy + dy) + a * y0
    return im.transform((x1 - x0, y1 - y0), Image.AFFINE, (a, 0, c, 0, a, f), resample=Image.BICUBIC)


SCALE_RANGE = (0.90, 1.12)


@dataclass
class Alignment:
    scale: float
    dx: float
    dy: float
    error: float

    @property
    def at_limit(self) -> bool:
        lo, hi = SCALE_RANGE
        return self.scale <= lo + 0.005 or self.scale >= hi - 0.005


def align(base: Image.Image, img: Image.Image, geo: FaceGeometry, ignore: np.ndarray) -> Alignment:
    """Find the scale and shift that make img's face match base's inside the face box."""
    x0, y0, x1, y1 = box = geo.face_box
    cx, cy = geo.centre
    ref = gray_edges(base)[y0:y1, x0:x1]
    w = (1.0 - ignore[y0:y1, x0:x1]).astype(np.float32)
    wsum = w.sum()

    best = (float("inf"), 1.0, 0.0, 0.0)
    pad = 24
    # coarse: one transform per scale, integer shifts by slicing the result
    for s in np.arange(SCALE_RANGE[0], SCALE_RANGE[1] + 1e-4, 0.01):
        t = gray_edges(transform(img, s, 0, 0, cx, cy))
        for dy in range(-pad, pad + 1, 2):
            for dx in range(-pad, pad + 1, 2):
                tt = t[y0 - dy:y1 - dy, x0 - dx:x1 - dx]   # shift by (dx, dy)
                if tt.shape != ref.shape:
                    continue
                v = float(((tt - ref) ** 2 * w).sum() / wsum)
                if v < best[0]:
                    best = (v, float(s), float(dx), float(dy))
    # fine: sub-pixel, rendering only the face box
    _, s0, dx0, dy0 = best
    for s in np.arange(s0 - 0.008, s0 + 0.0081, 0.004):
        for dy in np.arange(dy0 - 1.5, dy0 + 1.51, 0.5):
            for dx in np.arange(dx0 - 1.5, dx0 + 1.51, 0.5):
                t = gray_edges(transform(img, s, dx, dy, cx, cy, box))
                v = float(((t - ref) ** 2 * w).sum() / wsum)
                if v < best[0]:
                    best = (v, float(s), float(dx), float(dy))
    v, s, dx, dy = best
    return Alignment(scale=s, dx=dx, dy=dy, error=v)


def mouth_mid(arr: np.ndarray, geo: FaceGeometry) -> float:
    """Horizontal centre of the mouth's dark line work (lip line, opening)."""
    k = geo.k
    mx, my = geo.lm.mouth
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    e = ((xx - mx) / (30 * k)) ** 2 + ((yy - (my + 4 * k)) / (24 * k)) ** 2
    inside, ring = e <= 1, (e > 1.4) & (e <= 2.2)
    lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    dark = inside & (lum < np.median(lum[ring]) - 45)
    xs = np.nonzero(dark)[1]
    if len(xs) < 10:
        return float(mx)
    lo, hi = np.percentile(xs, [3, 97])
    return float((lo + hi) / 2)


NOSE_SHIFT_MIN = 4.0   # in k: a mouth drawn closer to or further from the nose than this moves


def nose_offset(base: np.ndarray, var: np.ndarray, geo: FaceGeometry) -> int:
    """How many pixels lower (+) or higher (-) `var` has the nose than `base`, once the
    faces are aligned: the strip from below the eyes to above the mouth, matched up and
    down. A generator can redraw the middle of the face shorter or longer while the eyes
    and jaw line up; the mouth then belongs at the same distance below the nose as in
    its own image, not where the alignment puts it."""
    k = geo.k
    (_, ly), (_, ry), (mx, my) = geo.lm.eye_left, geo.lm.eye_right, geo.lm.mouth
    y0, y1 = int((ly + ry) / 2 + 28 * k), int(my - 12 * k)
    x0, x1 = int(mx - 14 * k), int(mx + 14 * k)
    w = np.array([0.299, 0.587, 0.114], np.float32)
    t, v = base[y0:y1, x0:x1] @ w, var @ w
    if y1 - y0 < 4:
        return 0
    best = (np.inf, 0)
    for d in range(-int(22 * k), int(22 * k) + 1):
        if y0 + d < 0 or y1 + d > v.shape[0]:
            continue
        best = min(best, (float(np.abs(v[y0 + d:y1 + d, x0:x1] - t).mean()), d), key=lambda b: (b[0], abs(b[1])))
    return best[1]


# ---------------------------------------------------------------- content features

def iris_hue(im: Image.Image, geo: FaceGeometry) -> float | None:
    """The hue (PIL's 0-255) of the irises: saturated pixels close round the eyes'
    centres. None when there are too few."""
    hsv = np.asarray(im.convert("HSV"), dtype=np.float32)
    k = geo.k
    near = ellipse_mask(im.size, [(x, y, 8 * k, 8 * k) for x, y in (geo.lm.eye_left, geo.lm.eye_right)]) > 0
    sel = near & (hsv[..., 1] > 110) & (hsv[..., 2] > 60)
    if sel.sum() < 20:
        return None
    ang = hsv[..., 0][sel] / 256 * 2 * np.pi
    return float(np.angle(np.exp(1j * ang).mean()) % (2 * np.pi) / (2 * np.pi) * 256)


def features(im: Image.Image, geo: FaceGeometry, hue: float | None = None) -> dict:
    """Cheap content measures of an (aligned) face, used to check that an image shows
    what its role says (eyes closed? mouth open?). Fractions of the region's area.

    eye_open:   share of the eye region that is eye white or iris colour (green to blue,
                and `hue`: the base's own, from iris_hue)
    mouth_open: share of the mouth region that clearly isn't skin (opening, teeth, lips)
    teeth:      share of the mouth region that is bright, unsaturated (teeth)
    mouth_w:    width of the mouth's line work, in eye-distance/115 units
    teeth_share: share of the mouth's inside (dark opening, teeth, tongue and lips) that
                is teeth: an "oo" drawn with teeth measured 0.16, without 0.05
    """
    a = np.asarray(im.convert("RGB"), dtype=np.float32)
    hsv = np.asarray(im.convert("HSV"), dtype=np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    k = geo.k
    (lx, ly), (rx, ry), (mx, my) = geo.lm.eye_left, geo.lm.eye_right, geo.lm.mouth
    eyes = ellipse_mask(im.size, [(lx, ly, 30 * k, 18 * k), (rx, ry, 30 * k, 18 * k)]) > 0
    white = (v > 215) & (s < 40)
    iris = (s > 110) & (v > 60) & (h > 90) & (h < 160)   # green/cyan/blue irises (PIL hue 0-255)
    if hue is not None:
        # and the base's own iris colour (brown irises weren't counted, so a brown-eyed
        # base looked barely open and its blink frames as open)
        iris |= (s > 110) & (v > 60) & (np.abs((h - hue + 128) % 256 - 128) < 14)
    mouth = ellipse_mask(im.size, [(mx, my + 6 * k, 26 * k, 22 * k)]) > 0
    ring = (ellipse_mask(im.size, [(mx, my + 6 * k, 40 * k, 34 * k)]) > 0) & ~mouth
    skin = np.median(a[ring], axis=0)
    teeth = (v > 225) & (s < 35)
    # Teeth count as opening too: next to very pale skin, white differs by less than the
    # threshold (on the "female" set, a mouth full of teeth measured as closed).
    not_skin = (np.abs(a - skin).max(axis=2) > 60) | teeth
    lum = a.mean(axis=2)
    sl = float(skin.mean())
    bright = (lum > max(215.0, sl + 10)) & ((a.max(axis=2) - a.min(axis=2)) < 40)
    red = ((a[..., 0] - a[..., 1]) - (skin[0] - skin[1]) > 20) & (np.abs(a - skin).max(axis=2) > 40)
    inside = mouth & ((lum < min(sl - 30, 0.6 * sl)) | bright | red)
    xs = np.nonzero(mouth & not_skin)[1]
    width = float(np.percentile(xs, 97) - np.percentile(xs, 3)) / k if len(xs) >= 10 else 0.0
    return {
        "eye_open": round(float((eyes & (white | iris)).sum() / eyes.sum()), 3),
        "mouth_open": round(float((mouth & not_skin).sum() / mouth.sum()), 3),
        "teeth": round(float((mouth & teeth).sum() / mouth.sum()), 3),
        "mouth_w": round(width, 1),
        "teeth_share": round(float((inside & bright).sum() / max(1, inside.sum())), 3),
    }


# ---------------------------------------------------------------- transplant

@dataclass
class Transplant:
    image: Image.Image          # base with the region replaced
    aligned: Image.Image        # the whole variant, aligned to the base (for previews)
    metrics: dict


def mouth_layer_mask(m: np.ndarray, geo: FaceGeometry, base: np.ndarray | None = None,
                     variant: np.ndarray | None = None) -> np.ndarray:
    """Two fixes for mouth layers, on top of the 'what changed' mask `m`.

    Solid core: the lips and the shadow under the lower lip are replaced outright.
    Blending them by how much changed left the base's lip shadow half visible
    under an open mouth (a second shadow, or one overlapping the lower lip).

    Lip band: along the lip line out to the corners (50 k), the base's line is replaced
    where the variant has none there. Generated mouths have the old line painted out to
    40-44 k (scripts/inpaint_crop.py), and a wide-mouthed base showed its line ends as
    dashes beside the new mouth. Only pixels where the base is clearly darker than the
    variant (the line) are taken: replacing the whole band brought the variant's skin
    along, a grey stripe when it was a little darker (the "female" set).

    Nose guard: nothing above a line just under the nostrils (26 k above the
    mouth on the elf) comes from the variant. The dilated, feathered edge of `m`
    used to reach the nose, and a variant's slightly shifted nostrils showed
    as a second pair whenever that mouth was on screen.
    """
    k = geo.k
    mx, my = geo.lm.mouth
    h, w = m.shape
    core = feather(ellipse_mask((w, h), [(mx, my + 8 * k, 27 * k, 20 * k)]), 2.5 * k)
    m = np.maximum(m, core)
    if base is not None and variant is not None:
        line = (variant.mean(axis=2) - base.mean(axis=2)) > 12
        line_im = Image.fromarray((line * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(10 * k) | 1))
        band = ellipse_mask((w, h), [(mx, my + 2 * k, 50 * k, 9 * k)])
        m = np.maximum(m, feather(band * (np.asarray(line_im, dtype=np.float32) / 255.0), 1.5 * k))
    yy = np.arange(h, dtype=np.float32)[:, None]
    guard = np.clip((yy - (my - 20 * k)) / (4 * k), 0.0, 1.0)
    return m * guard


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """4-connected components of a small boolean mask, as lists of (y, x)."""
    seen = np.zeros_like(mask, bool)
    out = []
    h, w = mask.shape
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        stack, pts = [(y0, x0)], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            pts.append((y, x))
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        out.append(np.array(pts))
    return out


def find_brows(arr: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """Boolean mask of the brows (with any shading attached) above each eye.

    Dark shapes in a box above each eye, keeping the wide ones that don't touch the box's
    top (hair coming down), and don't come up from its bottom only a little (lashes). Works on the base and on
    aligned variants alike.
    """
    k = geo.k
    h, w = arr.shape[:2]
    out = np.zeros((h, w), bool)
    found, candidates = [], []
    for ex, ey in (geo.lm.eye_left, geo.lm.eye_right):
        y0, y1 = max(0, int(ey - 75 * k)), int(ey - 24 * k)
        x0, x1 = max(0, int(ex - 50 * k)), min(w, int(ex + 50 * k))
        box = arr[y0:y1, x0:x1].astype(np.float32)
        skin = np.median(box.reshape(-1, 3), axis=0)
        # not skin by colour, not brightness: brow shading can be as bright as skin
        dark = (np.abs(box - skin).max(axis=2) > 25) & (box.mean(axis=2) < skin.mean())
        # hair hanging over a brow joins it into one shape: in the shapes that come down
        # from the top of the box, drop the hair's colour (learnt from the top rows,
        # which are only hair) and keep what's left of them
        rows = max(2, int(3 * k))
        if dark[:rows].sum() > 3 * rows:
            hair = np.median(box[:rows][dark[:rows]], axis=0)
            hairlike = np.abs(box - hair).max(axis=2) <= 25
            for pts in _components(dark):
                if pts[:, 0].min() == 0:
                    sel = hairlike[pts[:, 0], pts[:, 1]]
                    dark[pts[sel, 0], pts[sel, 1]] = False
        side = np.zeros((h, w), bool)
        bottom = box.shape[0] - 1
        lum = arr.astype(np.float32).mean(axis=2)
        for pts in _components(dark):
            ys, xs = pts[:, 0], pts[:, 1]
            if ys.min() == 0:
                continue
            if ys.max() == bottom and bottom - ys.min() < 12 * k:
                continue    # lashes reaching up into the box
            if xs.max() - xs.min() < 15 * k or len(pts) < 20 * k:
                continue
            side[y0 + ys, x0 + xs] = True
            if ys.max() == bottom:
                # a brow drawn low (bald-dude: 25 k above the eye) goes on below the box:
                # follow its strongly dark pixels down, not the lid shading under it
                strong = skin.mean() * 0.55
                for x in np.unique(xs[ys == bottom]):
                    y = y1
                    while y < min(h, y1 + int(8 * k)) and lum[y, x0 + x] < strong:
                        side[y, x0 + x] = True
                        y += 1
        cand = np.zeros((h, w), bool)
        cand[y0:y1, x0:x1] = dark
        found.append(side)
        candidates.append(cand)
    # a brow joined to hair (its strands' outlines look like brow) isn't found on its
    # own: mirror the other brow across the face and keep the not-skin pixels there
    (lx, ly), (rx, ry) = geo.lm.eye_left, geo.lm.eye_right
    for i in (0, 1):
        other = found[1 - i]
        if found[i].sum() < 0.3 * other.sum() and other.any():
            ys, xs = np.nonzero(other)
            mx = np.clip(np.round(lx + rx - xs).astype(int), 0, w - 1)
            my = np.clip(ys + int(round((ly - ry) if i == 0 else (ry - ly))), 0, h - 1)
            mirror = np.zeros((h, w), bool)
            mirror[my, mx] = True
            grow = int(2 * k) * 2 + 1
            mirror = np.asarray(Image.fromarray((mirror * 255).astype(np.uint8)).filter(
                ImageFilter.MaxFilter(grow))) > 0
            found[i] = mirror & candidates[i]
    return found[0] | found[1]


def skin_colour(arr: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """Median colour of the bridge of the nose, between the eyes: reliably skin."""
    k = geo.k
    (lx, ly), (rx, ry) = geo.lm.eye_left, geo.lm.eye_right
    cx, cy = (lx + rx) / 2, (ly + ry) / 2
    patch = arr[int(cy - 8 * k):int(cy + 8 * k), int(cx - 8 * k):int(cx + 8 * k)]
    return np.median(patch.reshape(-1, 3), axis=0)


def fill_brows(base: np.ndarray, geo: FaceGeometry, brows: np.ndarray | None = None
               ) -> tuple[np.ndarray, np.ndarray]:
    """The base with its brows painted out, and the (grown, 0-1) area painted.

    Skin is filled in by interpolating each column between the skin just above and
    just below the brows. The brow-less face the moving brows are drawn on, for sets
    without a no_brows image.
    """
    k = geo.k
    if brows is None:
        brows = find_brows(base, geo)
    out = base.copy()
    if not brows.any():
        return out, np.zeros(brows.shape, np.float32)
    grown = np.asarray(Image.fromarray((brows * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(int(2 * k) * 2 + 1)), dtype=np.float32) / 255.0
    pad = int(2 * k) + 2
    # fill the old brows with skin, column by column: between the skin just above and
    # just below. A side that isn't skin (hair above, lashes below) takes the other
    # side's colour; the end colours are smoothed across columns so no streaks show.
    cols = np.nonzero(grown.any(axis=0))[0]
    skin = skin_colour(base, geo)
    # the brow's lowest row per column, the deepest over neighbouring columns too, so
    # a ragged edge (a mirrored brow under hair) doesn't leave specks unfilled
    has = brows.any(axis=0)
    bottom = np.where(has, base.shape[0] - 1 - brows[::-1].argmax(axis=0), -1)
    r = int(2 * k)
    low = np.array([bottom[max(0, x - r):x + r + 1].max() for x in range(base.shape[1])])
    spans, ends = [], []
    for x in cols:
        ys = np.nonzero(grown[:, x] > 0)[0]
        top, bot = max(0, ys.min() - pad), min(base.shape[0] - 1, ys.max() + pad)
        if low[x] >= 0:
            # stop just under the brow itself: lid shading or a crease line drawn close
            # below it (bald-dude) was cut flat by a fill reaching further down
            bot = min(bot, int(low[x]) + 2)
        above, below = base[top, x], base[bot, x]
        ok_a = np.abs(above - skin).max() < 30
        ok_b = np.abs(below - skin).max() < 30
        if not ok_a:
            above = below if ok_b else skin
        if not ok_b:
            below = above if ok_a else skin
        spans.append((x, top, bot))
        ends.append((above, below))
    if spans:
        ends_a = np.array(ends, dtype=np.float32)
        kern = np.ones(int(3 * k) * 2 + 1, np.float32)
        kern /= kern.sum()
        for c in range(2):
            for ch in range(3):
                v = ends_a[:, c, ch]
                padded = np.pad(v, len(kern) // 2, mode="edge")
                ends_a[:, c, ch] = np.convolve(padded, kern, mode="valid")
        for (x, top, bot), (above, below) in zip(spans, ends_a):
            t = np.linspace(0, 1, bot - top + 1)[:, None]
            out[top:bot + 1, x] = above * (1 - t) + below * t
    return out, grown


def mouth_opening(arr: np.ndarray, geo: FaceGeometry) -> tuple[np.ndarray, np.ndarray]:
    """The open mouth's inside (cavity and tongue, not teeth or lips), and the tongue.

    Everything is judged against the skin around the mouth, so pale and dark skins are
    handled alike: the cavity is clearly darker than the skin, the tongue redder than it.
    Only the largest dark area counts (stray line work doesn't). A tongue pixel must lie
    within the cavity's vertical span in its column, between dark above and dark below
    (the inner lip line): red lips border the cavity too, but outside that span. Where a
    tongue meets the lip without a line, it isn't found, and the lips stay untouched.
    """
    k = geo.k
    mx, my = geo.lm.mouth
    h, w = arr.shape[:2]
    inner = ellipse_mask((w, h), [(mx, my + 6 * k, 26 * k, 22 * k)]) > 0
    ring = (ellipse_mask((w, h), [(mx, my + 6 * k, 40 * k, 34 * k)]) > 0) & ~inner
    skin = np.median(arr[ring], axis=0)
    lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    skin_lum = float(skin @ np.array([0.299, 0.587, 0.114]))
    empty = np.zeros((h, w), bool)
    dark = inner & (lum < min(skin_lum - 30, skin_lum * 0.6))
    comps = _components(dark)
    if not comps:
        return empty, empty
    big = max(comps, key=len)
    if len(big) < 20 * k * k:
        return empty, empty
    cavity = empty.copy()
    cavity[big[:, 0], big[:, 1]] = True
    redness = (arr[..., 0] - arr[..., 1]) - (skin[0] - skin[1])
    rows = np.arange(h)[:, None]
    has = cavity.any(axis=0)
    first = np.where(has, cavity.argmax(axis=0), h)
    last = np.where(has, h - 1 - cavity[::-1].argmax(axis=0), -1)
    span = (rows >= first) & (rows <= last)
    tongue = inner & span & ~cavity & (redness > 20) & (np.abs(arr - skin).max(axis=2) > 40)
    opening = cavity | tongue
    closed = Image.fromarray((opening * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    return np.asarray(closed) > 0, tongue


def hide_teeth(arr: np.ndarray, geo: FaceGeometry) -> tuple[np.ndarray | None, float]:
    """Teeth inside a small mouth opening painted over with a dark mouth interior.

    For mouths that show no teeth (Rhubarb's F, a pucker round a dark opening) but were
    drawn with some. Only bright patches enclosed by the opening's dark outline count,
    so shine on the lips is left alone. The fill is the outline's own colour lightened
    slightly toward the skin and reddened, darkest at the top; the result keeps the
    outline and lips exactly. Returns (image, share of the mouth region painted), or
    (None, 0) when there's nothing to paint.
    """
    k = geo.k
    mx, my = geo.lm.mouth
    h, w = arr.shape[:2]
    inner = ellipse_mask((w, h), [(mx, my + 6 * k, 26 * k, 22 * k)]) > 0
    ring = (ellipse_mask((w, h), [(mx, my + 6 * k, 40 * k, 34 * k)]) > 0) & ~inner
    skin = np.median(arr[ring], axis=0)
    sl = float(skin.mean())
    lum = arr.mean(axis=2)
    bright = inner & (lum > max(200.0, sl + 5)) & ((arr.max(axis=2) - arr.min(axis=2)) < 50)
    dark = lum < min(sl - 30, 0.6 * sl)
    teeth = np.zeros((h, w), bool)
    rim_px = []
    for pts in _components(bright):
        one = np.zeros((h, w), bool)
        one[pts[:, 0], pts[:, 1]] = True
        rim = (np.asarray(Image.fromarray((one * 255).astype(np.uint8)).filter(
            ImageFilter.MaxFilter(int(2 * k) * 2 + 1))) > 0) & ~one
        # enclosed: mostly dark around it, or in-between tones (anti-aliasing) and dark
        if rim.any() and (dark[rim].mean() > 0.5):
            teeth |= one
            rim_px.append(arr[rim & dark])
    if not teeth.any():
        return None, 0.0
    outline = np.median(np.concatenate(rim_px), axis=0)
    # cover the anti-aliased edge too, but not past the outline's dark core
    grown = (np.asarray(Image.fromarray((teeth * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(3))) > 0) & (lum > outline.mean() + 20)
    m = feather((teeth | grown).astype(np.float32), 0.6 * k) * (teeth | grown)
    m = np.maximum(m, teeth.astype(np.float32))
    ys = np.nonzero(teeth)[0]
    t = np.clip((np.arange(h, dtype=np.float32) - ys.min()) / max(1, ys.max() - ys.min()), 0, 1)[:, None, None]
    interior = outline * 0.85 + skin * 0.15
    interior = interior * np.array([1.35, 0.8, 0.9])
    fill = interior * (0.75 + 0.5 * t)          # darker at the top, under the upper lip
    out = arr * (1 - m[..., None]) + np.clip(fill, 0, 255) * m[..., None]
    return out, round(float(teeth.sum() / inner.sum()), 3)


def raise_tongue(arr: np.ndarray, geo: FaceGeometry) -> tuple[np.ndarray | None, str]:
    """An "l" mouth made from an open mouth: the tongue tip raised to the upper teeth.

    Only the inside of the opening is painted, in the colour of the image's own
    tongue, so the lips, teeth and line work stay exactly as they were. Image editors
    asked for this shape tend to draw the tongue sticking out, and generated ones come
    out in another style; the open mouth it starts from already matches the set.
    """
    k = geo.k
    opening, tongue = mouth_opening(arr, geo)
    if not opening.any():
        return None, "no open mouth found to raise a tongue in"
    ys, xs = np.nonzero(opening)
    xl, xr = np.percentile(xs, [5, 95])
    width = xr - xl
    if width < 12 * k or ys.max() - ys.min() < 6 * k:
        return None, "the mouth opening is too small to raise a tongue in"
    cx = (xl + xr) / 2
    centre = np.abs(xs - cx) <= max(2.0, 0.15 * width)
    top, bot = float(ys[centre].min()), float(ys[centre].max())
    if tongue.sum() >= 4 * k * k:
        colour, note = np.median(arr[tongue], axis=0) * 0.93, "tongue colour from the mouth itself"
    else:   # no tongue showing: a deep pink from the cavity and the lips' red
        cav = arr[opening & ~tongue].mean(axis=0)
        colour, note = np.clip(cav * 0.4 + np.array([200.0, 95.0, 105.0]) * 0.6, 0, 255), "default tongue colour"
    # the tip: a rounded shape, about 60% of the opening wide, from the top of the
    # opening down, kept inside the opening; drawn at 4x for smooth edges
    hgt, wid = arr.shape[:2]
    S = 4
    rx, ry = 0.31 * width, max(bot - top, 8 * k) * 1.15
    tip = Image.new("L", (wid * S, hgt * S), 0)
    ImageDraw.Draw(tip).ellipse([(cx - rx) * S, top * S, (cx + rx) * S, (top + 2 * ry) * S], fill=255)
    tip = tip.resize((wid, hgt), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.5 * k))
    t = np.asarray(tip, dtype=np.float32) / 255.0
    inside = feather(opening.astype(np.float32), 0.7 * k) * opening   # soft inside, never past the edge
    m = t * inside
    yy, xx = np.mgrid[0:hgt, 0:wid]
    shade = np.clip(1.0 + 0.06 * (1 - np.hypot((xx - cx) / rx, (yy - (top + 0.2 * ry)) / (0.6 * ry))), 0.9, 1.12)
    paint = np.clip(colour[None, None, :] * shade[..., None], 0, 255)
    out = arr * (1 - m[..., None]) + paint * m[..., None]
    # a thin darker rim along the tip's edge, so it reads against the tongue behind it
    rim = np.clip(np.asarray(tip.filter(ImageFilter.MaxFilter(int(1.5 * k) * 2 + 1)), np.float32) / 255.0 - t, 0, 1)
    out = out * (1 - 0.35 * (rim * inside)[..., None])
    return out, note


def _fit_curve(xs, ys, tol: float, deg: int = 2):
    """A polynomial through (xs, ys), refitted without the points far off it."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    keep = np.ones(len(xs), bool)
    for _ in range(3):
        c = np.polyfit(xs[keep], ys[keep], deg)
        err = np.abs(np.polyval(c, xs) - ys)
        keep = err <= max(tol, 2.5 * float(np.std(err[keep])))
    return c, keep


def eye_curves(base: np.ndarray, geo: FaceGeometry) -> list[tuple]:
    """Per eye: (top, bottom, x_left, x_right, lid_thickness). top and bottom are
    polynomials (np.polyval) for the upper lid line's top edge and the eye's lowest
    drawn row in each column.

    The top is fitted (a parabola) to the first very dark pixel in each column above the
    eye, ignoring points off the curve, so a pupil touching the lid line doesn't pull it
    down; the bottom to the lowest not-skin pixel below the eye's centre.
    """
    k = geo.k
    h, w = base.shape[:2]
    lum = base.mean(axis=2)
    skin = skin_colour(base, geo)
    sl = float(skin.mean())
    out = []
    for ex, ey in (geo.lm.eye_left, geo.lm.eye_right):
        ya, ye, yb = max(0, int(ey - 22 * k)), int(ey), min(h, int(ey + 20 * k))
        X, top_pts, bot_pts = [], [], []
        for x in range(max(0, int(ex - 32 * k)), min(w, int(ex + 32 * k))):
            d = np.nonzero(lum[ya:ye, x] < 0.4 * sl)[0]
            ns = np.nonzero(np.abs(base[ye:yb, x] - skin).max(axis=1) > 40)[0]
            if d.size and ns.size:
                X.append(x)
                top_pts.append(ya + d[0])
                bot_pts.append(ye + ns.max())
        if len(X) < 10 * k:
            continue
        ct, kt = _fit_curve(X, top_pts, 1.5 * k)
        cb, kb = _fit_curve(X, bot_pts, 1.5 * k)
        xs = np.array(X)[kt & kb]
        if not xs.size:
            continue
        xl, xr = int(xs.min()), int(xs.max())
        runs = []
        for x in range(xl, xr + 1):
            t, n = int(round(np.polyval(ct, x))), 0
            while t + n < h and lum[t + n, x] < 0.6 * sl and n < 10 * k:
                n += 1
            runs.append(n)
        out.append((ct, cb, xl, xr, max(2, int(np.median(runs)))))
    return out


def half_close_eyes(base: np.ndarray, closed: np.ndarray, geo: FaceGeometry,
                    frac: float = 0.5) -> tuple[np.ndarray | None, str]:
    """The mid-blink frame, made from the base's open eyes and the closed frame.

    The upper lid's line work (lid line, lashes, corner flicks) is moved down so it
    covers `frac` of the eye; behind it, the closed frame's lid skin shows, faded in
    from above so its edge doesn't show. Everything comes from the set's own two
    frames, so lashes and colours match.

    The lid line comes from eye_curves. The strip that moves stops under the base's brows.
    """
    k = geo.k
    h, w = base.shape[:2]
    lum = base.mean(axis=2)
    skin = skin_colour(base, geo)
    sl = float(skin.mean())
    brows = find_brows(base, geo)
    brow_low = np.where(brows.any(axis=0), h - 1 - brows[::-1].argmax(axis=0), -1)
    ink = np.clip((0.85 * sl - lum) / (0.45 * sl), 0, 1)    # line work, soft edges kept
    m = np.zeros((h, w), np.float32)            # where the closed frame's lid skin shows
    moved = np.zeros_like(base)
    ma = np.zeros((h, w), np.float32)
    done = 0
    for ct, cb, xl, xr, th in eye_curves(base, geo):
        up, ext = int(10 * k), int(10 * k)     # lashes above it; flicks past the corners
        for x in range(max(0, xl - ext), min(w, xr + ext + 1)):
            xc = min(max(x, xl), xr)
            top, bot = np.polyval(ct, xc), np.polyval(cb, xc)
            shift = int(round(frac * (bot - top) - th))
            t = int(round(top))
            y0 = max(t - up, int(brow_low[max(0, x - 3):x + 4].max()) + 3, 0)
            y1 = t + th
            if shift <= 0 or y1 <= y0 or y1 + shift > h:
                continue
            rows = np.arange(y0, y1 + shift)
            fade = np.clip((rows - y0) / max(1, t - y0), 0, 1) * (1.0 - abs(x - xc) / ext)
            col = np.maximum(fade, ink[y0:y1 + shift, x] * (rows < y1))   # old lines always go
            m[y0:y1 + shift, x] = np.maximum(m[y0:y1 + shift, x], col)
            moved[y0 + shift:y1 + shift, x] = base[y0:y1, x]
            ma[y0 + shift:y1 + shift, x] = np.maximum(ma[y0 + shift:y1 + shift, x], ink[y0:y1, x])
        done += 1
    if not done:
        return None, "no upper lid line found on the base's eyes"
    out = base * (1 - m[..., None]) + closed * m[..., None]
    out = out * (1 - ma[..., None]) + moved * ma[..., None]
    return out, f"lid line lowered to {frac:.0%} of the eye, lid skin from eyes_closed"


def brow_height(arr: np.ndarray, geo: FaceGeometry) -> float | None:
    """Mean y of the brows' pixels, or None when none are found."""
    m = find_brows(arr, geo)
    return float(np.nonzero(m)[0].mean()) if m.any() else None


def brow_guard(base: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """1 where a blink layer may change the image, 0 on and above the base's brows.

    Blink images often have the brows drawn a little differently (thinner, another
    colour, a few pixels lower in the "female" set), and they swapped in and out
    with every blink. Brow shading and the top lashes can be only ~6 px apart, so
    the cut follows the bottom of the base's brow in each column: scanning down from
    well above the eye, past the first dark run, to the first skin pixel.
    """
    k = geo.k
    h, w = base.shape[:2]
    lum = base.mean(axis=2)
    guard = np.ones((h, w), np.float32)
    for ex, ey in (geo.lm.eye_left, geo.lm.eye_right):
        y0, y1 = int(ey - 60 * k), int(ey - 26 * k)
        x0, x1 = max(0, int(ex - 50 * k)), min(w, int(ex + 50 * k))
        skin = np.percentile(lum[y0:y1, x0:x1], 75)
        default = int(ey - 32 * k)
        for x in range(x0, x1):
            col = lum[y0:y1, x] < skin - 20
            cut = default
            dark = np.nonzero(col)[0]
            if dark.size:
                after = np.nonzero(~col[dark[0]:])[0]
                if after.size:
                    # first skin row below the brow, at least the default line
                    cut = max(default, y0 + dark[0] + after[0] + 1)
                    cut = min(cut, y1)
            guard[:cut, x] = 0.0
            guard[cut:cut + 2, x] = np.minimum(guard[cut:cut + 2, x], 0.5)
    # brows drawn low (bald-dude: down to 20 k above the eye) reach below the scan: keep
    # every row the brow finder places them in, plus a pixel
    brows = find_brows(base, geo)
    for x in np.nonzero(brows.any(axis=0))[0]:
        cut = int(np.nonzero(brows[:, x])[0].max()) + 2
        guard[:cut, x] = 0.0
        guard[cut:cut + 2, x] = np.minimum(guard[cut:cut + 2, x], 0.5)
    return guard


def brow_zone(base: np.ndarray, al: np.ndarray, geo: FaceGeometry) -> np.ndarray:
    """1 over the brows of both images (grown a little), softened by a pixel: where an
    expression's upper face is taken whole.

    The diff-limited mask is feathered, and its region ellipses don't reach the outer
    ends of wide brows, so the base's brows showed faintly beside the expression's own
    (alpha 0.86-0.97 over them): doubled brows.
    """
    k = geo.k
    both = find_brows(base, geo) | find_brows(al, geo)
    if not both.any():
        return np.zeros(both.shape, np.float32)
    # the brow finder stops short of a thin tip drawn low at the outer end (bald-dude):
    # take in the base's dark pixels near the brows wherever the image changed them
    skin = skin_colour(base, geo)
    dark = (np.abs(base - skin).max(axis=2) > 25) & (base.mean(axis=2) < skin.mean())
    changed = np.abs(al - base).max(axis=2) > 28
    near = np.asarray(Image.fromarray((both * 255).astype(np.uint8)).filter(
        ImageFilter.MaxFilter(int(8 * k) * 2 + 1))) > 0
    both |= near & dark & changed
    im = Image.fromarray((both * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(3 * k) * 2 + 1))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(max(1.0, k))), np.float32) / 255.0


def transplant(base: Image.Image, variant: Image.Image, geo: FaceGeometry, region: str,
               alignment: Alignment | None = None, nudge=(0.0, 0.0), centre_mouth: bool = True,
               feather_r: float = 5.0, guard_brows: bool = True, keep_to_nose: bool = False) -> Transplant:
    """Copy `region` of `variant` onto `base`. Returns the composite and quality metrics.
    `guard_brows`: eye regions stop under the base's brows (blinks); eye frames that
    leave out their own brows otherwise (gaze.without_own_brows) and open wider than the
    base don't. `keep_to_nose`: a mouth moved up or down to sit as far below the nose as
    in its own image (nose_offset), when that differs by NOSE_SHIFT_MIN or more."""
    if variant.size != base.size:
        variant = variant.resize(base.size, Image.LANCZOS)
    region_m = ellipse_mask(base.size, geo.ellipses(region))
    if alignment is None:
        # the changing part must not drive the alignment; for expressions the mouth
        # changes most, the eyes still help
        ignore = ellipse_mask(base.size, geo.ellipses("mouth" if region in ("expr", "upper") else region))
        alignment = align(base, variant, geo, ignore)
    al_img = transform(variant, alignment.scale, alignment.dx, alignment.dy, *geo.centre)
    al = np.asarray(al_img, dtype=np.float32)
    base_np = np.asarray(base, dtype=np.float32)

    ndx, ndy = float(nudge[0]), float(nudge[1])
    mouth_offset, nose_dy = 0.0, 0
    if region == "mouth" and centre_mouth:
        mouth_offset = mouth_mid(al, geo) - mouth_mid(base_np, geo)
        ndx -= mouth_offset
    if region == "mouth" and keep_to_nose:
        # the mouth kept at its own distance below the nose
        nose_dy = nose_offset(base_np, al, geo)
        if abs(nose_dy) >= NOSE_SHIFT_MIN * geo.k:
            ndy -= nose_dy
        else:
            nose_dy = 0
    if ndx or ndy:
        al = np.asarray(transform(Image.fromarray(al.astype(np.uint8)), 1.0, ndx, ndy, 0, 0), dtype=np.float32)

    k = geo.k
    # colour-match the skin: mean difference in a ring just outside the region
    grown = feather(region_m, 10 * k) > 0.02
    ring = grown & (region_m < 0.5)
    # measured on skin only: pixels close to the ring's typical skin colour in both
    # images, in and around the region. A plain mean over the ring took in hair and
    # brows (the "female" set's grey hair beside the brows overstated the gap by up to
    # 10 levels), and replaced skin then showed as a pale streak where the base's
    # brow had been.
    skin = np.median(base_np[ring], axis=0)
    skin_px = grown & (np.abs(base_np - skin).max(axis=2) < 20) & (np.abs(al - skin).max(axis=2) < 35)
    if skin_px.sum() > 200:
        tone = np.median(base_np[skin_px] - al[skin_px], axis=0)
    else:
        tone = (base_np[ring] - al[ring]).mean(axis=0)
    al = np.clip(al + tone * 0.9, 0, 255)

    # take only what really changed (lips, lids...), not the surrounding skin
    diff = np.abs(al - base_np).max(axis=2)
    changed_im = Image.fromarray(((diff > 28) * 255).astype(np.uint8))
    changed_im = changed_im.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MaxFilter(int(9 * k) | 1))
    changed = np.asarray(changed_im, dtype=np.float32) / 255.0
    m = feather(region_m * changed, feather_r * k)
    if region == "mouth":
        m = mouth_layer_mask(m, geo, base_np, al)
    elif region == "eyes" and guard_brows:
        m = m * brow_guard(base_np, geo)
    elif region == "upper":
        m = np.maximum(m, brow_zone(base_np, al, geo))
    m = m[..., None]
    out = base_np * (1 - m) + al * m

    # leak: changes inside the face box but outside every role region (for inpainted
    # sets this should be ~0; separately generated images show some)
    x0, y0, x1, y1 = geo.face_box
    all_regions = ellipse_mask(base.size, geo.ellipses("expr"))
    raw_changed = (diff > 28)[y0:y1, x0:x1]
    outside = all_regions[y0:y1, x0:x1] < 0.5
    leak = float(raw_changed[outside].mean()) if outside.any() else 0.0

    # what the image changed where its role may not: the brows for a blink, the eyes
    # and brows for a mouth. Those parts are always kept from the base; the share is
    # reported so it's clear what was ignored.
    locked_change = None
    if region in ("eyes", "mouth"):
        if region == "eyes":
            zone = np.asarray(Image.fromarray((find_brows(base_np, geo) * 255).astype(np.uint8)).filter(
                ImageFilter.MaxFilter(int(3 * k) * 2 + 1))) > 0
        else:
            zone = ellipse_mask(base.size, geo.ellipses("upper")) > 0.5
        if zone.any():
            locked_change = round(float((diff[zone] > 40).mean()), 3)

    region_px = float(region_m.sum())
    hue = iris_hue(base, geo)
    f_base, f_var = features(base, geo, hue), features(al_img, geo, hue)
    metrics = {
        "align_error": round(alignment.error, 1),
        "scale": round(alignment.scale, 3),
        "shift": [round(alignment.dx, 1), round(alignment.dy, 1)],
        "scale_at_limit": alignment.at_limit,
        "change_ratio": round(float((region_m * changed).sum() / max(region_px, 1)), 3),
        "mouth_offset_px": round(mouth_offset, 1),
        "nose_offset_px": nose_dy,
        "tone_shift": round(float(np.abs(tone).max()), 1),
        "leak": round(leak, 3),
        "eye_open_ratio": round(f_var["eye_open"] / max(f_base["eye_open"], 1e-3), 2),
        "mouth_open": f_var["mouth_open"],
        "mouth_open_base": f_base["mouth_open"],
        "teeth": f_var["teeth"],
        "teeth_share": f_var["teeth_share"],
        "mouth_w_ratio": round(f_var["mouth_w"] / max(f_base["mouth_w"], 1.0), 2),
        "locked_change": locked_change,
    }
    return Transplant(Image.fromarray(out.astype(np.uint8)), Image.fromarray(al.astype(np.uint8)), metrics)


def region_box(geo: FaceGeometry, region: str, size: tuple[int, int], pad: float = 1.4) -> tuple[int, int, int, int]:
    ells = geo.ellipses(region)
    x0 = min(cx - rx * pad for cx, _, rx, _ in ells)
    x1 = max(cx + rx * pad for cx, _, rx, _ in ells)
    y0 = min(cy - ry * pad for _, cy, _, ry in ells)
    y1 = max(cy + ry * pad for _, cy, _, ry in ells)
    w, h = size
    return (max(0, int(x0)), max(0, int(y0)), min(w, int(x1)), min(h, int(y1)))
