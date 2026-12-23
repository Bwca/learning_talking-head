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
from PIL import Image, ImageFilter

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


# ---------------------------------------------------------------- content features

def features(im: Image.Image, geo: FaceGeometry) -> dict:
    """Cheap content measures of an (aligned) face, used to check that an image shows
    what its role says (eyes closed? mouth open?). Fractions of the region's area.

    eye_open:   share of the eye region that is eye white or iris colour
    mouth_open: share of the mouth region that clearly isn't skin (opening, teeth, lips)
    teeth:      share of the mouth region that is bright, unsaturated (teeth)
    mouth_w:    width of the mouth's line work, in eye-distance/115 units
    """
    a = np.asarray(im.convert("RGB"), dtype=np.float32)
    hsv = np.asarray(im.convert("HSV"), dtype=np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    k = geo.k
    (lx, ly), (rx, ry), (mx, my) = geo.lm.eye_left, geo.lm.eye_right, geo.lm.mouth
    eyes = ellipse_mask(im.size, [(lx, ly, 30 * k, 18 * k), (rx, ry, 30 * k, 18 * k)]) > 0
    white = (v > 215) & (s < 40)
    iris = (s > 110) & (v > 60) & (h > 90) & (h < 160)   # green/cyan/blue irises (PIL hue 0-255)
    mouth = ellipse_mask(im.size, [(mx, my + 6 * k, 26 * k, 22 * k)]) > 0
    ring = (ellipse_mask(im.size, [(mx, my + 6 * k, 40 * k, 34 * k)]) > 0) & ~mouth
    skin = np.median(a[ring], axis=0)
    teeth = (v > 225) & (s < 35)
    # Teeth count as opening too: next to very pale skin, white differs by less than the
    # threshold (on the "female" set, a mouth full of teeth measured as closed).
    not_skin = (np.abs(a - skin).max(axis=2) > 60) | teeth
    xs = np.nonzero(mouth & not_skin)[1]
    width = float(np.percentile(xs, 97) - np.percentile(xs, 3)) / k if len(xs) >= 10 else 0.0
    return {
        "eye_open": round(float((eyes & (white | iris)).sum() / eyes.sum()), 3),
        "mouth_open": round(float((mouth & not_skin).sum() / mouth.sum()), 3),
        "teeth": round(float((mouth & teeth).sum() / mouth.sum()), 3),
        "mouth_w": round(width, 1),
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
    return guard


def transplant(base: Image.Image, variant: Image.Image, geo: FaceGeometry, region: str,
               alignment: Alignment | None = None, nudge=(0.0, 0.0), centre_mouth: bool = True,
               feather_r: float = 5.0) -> Transplant:
    """Copy `region` of `variant` onto `base`. Returns the composite and quality metrics."""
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
    mouth_offset = 0.0
    if region == "mouth" and centre_mouth:
        mouth_offset = mouth_mid(al, geo) - mouth_mid(base_np, geo)
        ndx -= mouth_offset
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
    elif region == "eyes":
        m = m * brow_guard(base_np, geo)
    m = m[..., None]
    out = base_np * (1 - m) + al * m

    # leak: changes inside the face box but outside every role region (for inpainted
    # sets this should be ~0; separately generated images show some)
    x0, y0, x1, y1 = geo.face_box
    all_regions = ellipse_mask(base.size, geo.ellipses("expr"))
    raw_changed = (diff > 28)[y0:y1, x0:x1]
    outside = all_regions[y0:y1, x0:x1] < 0.5
    leak = float(raw_changed[outside].mean()) if outside.any() else 0.0

    region_px = float(region_m.sum())
    f_base, f_var = features(base, geo), features(al_img, geo)
    metrics = {
        "align_error": round(alignment.error, 1),
        "scale": round(alignment.scale, 3),
        "shift": [round(alignment.dx, 1), round(alignment.dy, 1)],
        "scale_at_limit": alignment.at_limit,
        "change_ratio": round(float((region_m * changed).sum() / max(region_px, 1)), 3),
        "mouth_offset_px": round(mouth_offset, 1),
        "tone_shift": round(float(np.abs(tone).max()), 1),
        "leak": round(leak, 3),
        "eye_open_ratio": round(f_var["eye_open"] / max(f_base["eye_open"], 1e-3), 2),
        "mouth_open": f_var["mouth_open"],
        "mouth_open_base": f_base["mouth_open"],
        "teeth": f_var["teeth"],
        "mouth_w_ratio": round(f_var["mouth_w"] / max(f_base["mouth_w"], 1.0), 2),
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
