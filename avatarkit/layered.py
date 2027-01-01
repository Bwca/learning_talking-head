"""Layered sets: the moving parts supplied whole, not cut from one picture.

A layered set (avatar.json: "layered": true) brings, besides the usual mouth and eye
images, the parts a 2D rig is made of (docs/layered-avatar.md):

    neutral       the blueprint: where the parts go and how big they are (not shown)
    face          the face with plain white eyeballs and no brows
    irises        both irises whole, on a flat background
    brows         both brows alone, on a flat background
    neutral_hair  the hair's blueprint: the same character with hair (optional)
    hair_front    the hair in front of the face, on a flat background (optional)
    hair_back     the hair behind the head, on a flat background (optional)

Image generators don't keep the size and place of a part they draw alone (irises came
4 to 5 times too big, brows 1.7 times too long, the hair blueprint zoomed in by 15 %),
so every part is fitted to its blueprint here: the irises to the irises the blueprint
shows, the brows to its brows, the hair to the hair blueprint, and that to the face
blueprint through the eyes. The result is an ordinary set: a base (the face with the
irises at rest and the brows), eye frames and irises for the moving eyes, the brows,
and the hair in front as a layer over everything but the brows.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .config import AvatarConfig, Landmarks
from .gaze import _sat, irises as cut_irises
from .imaging import FaceGeometry, _components, find_brows

VERSION = 10   # bump when the fitting changes: assembled parts are cached by it

PARTS = ("neutral", "face", "irises", "brows", "neutral_hair", "hair_front", "hair_back", "highlights", "blush")


def part_file(cfg: AvatarConfig, part: str) -> str | None:
    """The folder's file for a part: avatar.json's "parts" entry, else <part>.<ext>."""
    named = (cfg.extra.get("parts") or {}).get(part)
    if named:
        return named
    for p in sorted(cfg.dir.iterdir()):
        if p.stem.lower() == part and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            return p.name
    return None


def load(cfg: AvatarConfig, part: str, size=None) -> np.ndarray | None:
    f = part_file(cfg, part)
    if f is None:
        return None
    im = Image.open(cfg.file(f)).convert("RGB")
    if size and im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im, np.float32)


def background(img: np.ndarray) -> np.ndarray:
    """The flat background's colour: the median of the border."""
    border = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]])
    return np.median(border, axis=0)


def key_out(img: np.ndarray, lo: float = 40, hi: float = 110) -> tuple[np.ndarray, np.ndarray]:
    """A part on a flat background (magenta, or whatever the generator gave): (colour,
    alpha 0-1). Alpha rises with the distance from the background's colour; on the
    soft edge the background's share is taken back out of the colour (no fringe)."""
    bg = background(img)
    d = np.abs(img - bg).max(axis=2)
    a = np.clip((d - lo) / (hi - lo), 0, 1)
    # drop specks: only components of some size
    solid = a > 0.5
    keep = np.zeros_like(solid)
    for comp in _components(solid):
        if len(comp) >= 30:
            keep[comp[:, 0], comp[:, 1]] = True
    near = np.asarray(Image.fromarray((keep * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
    a = a * near
    safe = np.maximum(a, 1e-3)[..., None]
    rgb = np.clip((img - (1 - a[..., None]) * bg) / safe, 0, 255)
    rgb = np.where(a[..., None] > 0.02, rgb, img)
    # what unmixing leaves of the background's tint on the edge: take out the colour
    # along the background's tint (magenta on blond hair: a purple fringe)
    tint = bg - bg.mean()
    tint /= max(np.linalg.norm(tint), 1e-3)
    chroma = rgb - rgb.mean(axis=2, keepdims=True)
    along = (chroma * tint).sum(axis=2)
    # on the soft edge both ways (unmixing a faint edge over-subtracts and tints it the
    # opposite way); a few pixels in, only the background's way (dark outlines mixed
    # with it come out opaque, still tinted; taking more turned thin brows green)
    soft = a < 0.98
    near_edge = np.asarray(Image.fromarray((soft * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))) > 0
    take = np.where(soft, along, np.where(near_edge, np.clip(along, 0, None), 0))
    rgb = rgb - take[..., None] * tint
    return np.clip(rgb, 0, 255), a


def silhouette(img: np.ndarray, tol: float = 14) -> np.ndarray:
    """What isn't the flat background: the background is what is within `tol` of its
    colour and connected to the border."""
    bg = background(img)
    near = np.abs(img - bg).max(axis=2) <= tol
    out = np.ones(near.shape, bool)
    border = np.zeros_like(near)
    border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
    for comp in _components(near):
        if border[comp[:, 0], comp[:, 1]].any():
            out[comp[:, 0], comp[:, 1]] = False
    return out


def blobs(mask: np.ndarray, min_px: int, n: int = 2) -> list[np.ndarray]:
    """The n biggest components, left to right."""
    comps = sorted((c for c in _components(mask) if len(c) >= min_px), key=len, reverse=True)[:n]
    return sorted(comps, key=lambda c: c[:, 1].mean())


def bbox(comp: np.ndarray) -> tuple[int, int, int, int]:
    return int(comp[:, 1].min()), int(comp[:, 0].min()), int(comp[:, 1].max()) + 1, int(comp[:, 0].max()) + 1


def place(rgb: np.ndarray, alpha: np.ndarray, src: tuple, dst: tuple, shape) -> tuple[np.ndarray, np.ndarray]:
    """The `src` box of a keyed part, scaled into the `dst` box (x0, y0, x1, y1, floats)
    of a canvas of `shape`: (colour, alpha)."""
    h, w = shape[:2]
    x0, y0, x1, y1 = src
    X0, Y0, X1, Y1 = dst
    sx, sy = (X1 - X0) / (x1 - x0), (Y1 - Y0) / (y1 - y0)
    # PIL wants the inverse map: canvas (X, Y) -> part (x, y)
    coeffs = (1 / sx, 0, x0 - X0 / sx, 0, 1 / sy, y0 - Y0 / sy)
    out_rgb = np.stack([np.asarray(Image.fromarray(rgb[..., c].astype(np.float32), "F").transform(
        (w, h), Image.AFFINE, coeffs, resample=Image.BICUBIC)) for c in range(3)], axis=-1)
    a = np.asarray(Image.fromarray(alpha.astype(np.float32), "F").transform(
        (w, h), Image.AFFINE, coeffs, resample=Image.BILINEAR))
    # only the src box
    mask = np.zeros_like(alpha)
    mask[y0:y1, x0:x1] = 1
    m = np.asarray(Image.fromarray(mask.astype(np.float32), "F").transform((w, h), Image.AFFINE, coeffs,
                                                                          resample=Image.NEAREST))
    return np.clip(out_rgb, 0, 255), np.clip(a * m, 0, 1)


def similarity(img: np.ndarray, s: float, tx: float, ty: float, shape, resample=Image.BICUBIC) -> np.ndarray:
    """img scaled by s about the origin, then shifted by (tx, ty), on a canvas of `shape`."""
    h, w = shape[:2]
    coeffs = (1 / s, 0, -tx / s, 0, 1 / s, -ty / s)
    if img.ndim == 2:
        return np.asarray(Image.fromarray(img.astype(np.float32), "F").transform((w, h), Image.AFFINE, coeffs,
                                                                                resample=resample))
    return np.stack([similarity(img[..., c], s, tx, ty, shape, resample) for c in range(img.shape[2])], axis=-1)


def iris_centres(img: np.ndarray, region: np.ndarray) -> list[tuple[float, float]]:
    """Centres of the two irises a face shows: its two biggest saturated, darker
    blobs inside `region`, on the figure (a saturated background, as magenta, is neither)."""
    lum = img.mean(axis=2)
    m = region & silhouette(img) & (_sat(img) > 0.3) & (lum < 200)
    return [(float(c[:, 1].mean()), float(c[:, 0].mean())) for c in blobs(m, 300)]


def landmarks(face: np.ndarray, mouth_open: np.ndarray | None) -> Landmarks | None:
    """The eyes (centres of the white eyeballs of `face`) and the mouth (centre of what
    an open-mouth image changes), for a set that has no landmarks yet."""
    body = silhouette(face)
    white = body & (_sat(face) < 0.08) & (face.mean(axis=2) > 225)
    eyes = blobs(white, 400)
    if len(eyes) != 2:
        return None
    (lx, ly), (rx, ry) = [(float(c[:, 1].mean()), float(c[:, 0].mean())) for c in eyes]
    if mouth_open is None:
        mx, my = (lx + rx) / 2, (ly + ry) / 2 + 1.0 * (rx - lx)
    else:
        # what changes between the eyes' columns, from under the eyes to above the chin
        # (generators redraw the neck's shading too)
        d = np.abs(mouth_open - face).max(axis=2) > 60
        e = rx - lx
        zone = np.zeros_like(d)
        zone[int(max(ly, ry) + 0.4 * e):int(max(ly, ry) + 1.3 * e), int(lx):int(rx)] = True
        comps = blobs(d & zone, 50, 1)
        if not comps:
            return None
        mx, my = float(comps[0][:, 1].mean()), float(comps[0][:, 0].mean())
    return Landmarks((round(lx, 1), round(ly, 1)), (round(rx, 1), round(ry, 1)), (round(mx, 1), round(my, 1)))


def colour_match(rgb: np.ndarray, alpha: np.ndarray, ref: np.ndarray, ref_mask: np.ndarray,
                 skip: np.ndarray) -> np.ndarray:
    """rgb's colours (where alpha) moved to ref's (where ref_mask): per channel mean and
    spread. Pixels in `skip` (highlights) are left as they are."""
    rl = ref.mean(axis=2)
    use = (alpha > 0.9) & ref_mask & ~skip & (rl < 200) & (rl > 40) & (_sat(ref) > 0.2)
    if use.sum() < 30:
        return rgb
    out = rgb.copy()
    for c in range(3):
        a, b = rgb[..., c][use], ref[..., c][use]
        k = float(np.clip(b.std() / max(a.std(), 1e-3), 0.8, 1.25))
        out[..., c] = (rgb[..., c] - a.mean()) * k + b.mean()
    out = np.where(skip[..., None], rgb, out)
    return np.clip(out, 0, 255)


def fit_irises(cfg: AvatarConfig, neutral: np.ndarray, face_white: np.ndarray, geo: FaceGeometry,
               notes: list) -> list[dict] | None:
    """The supplied irises, each fitted to the iris the blueprint shows: as wide as its
    outline, centred on it, its bottom on the bottom of what shows (the lid hides the
    top), colours moved to the blueprint's. In the format of gaze.irises."""
    src = load(cfg, "irises", (neutral.shape[1], neutral.shape[0]))
    if src is None:
        notes.append("no irises image: the irises are cut from the blueprint")
        return None
    targets, why = cut_irises(neutral, geo)
    if len(targets) != 2:
        notes.append(f"the blueprint's irises weren't found ({why})")
        return None
    rgb, a = key_out(src)
    parts = blobs(a > 0.5, 500)
    if len(parts) != 2:
        notes.append(f"the irises image doesn't show two irises ({len(parts)} found)")
        return None
    h, w = a.shape
    yy, xx = np.mgrid[0:h, 0:w]
    out = []
    for comp, t in zip(parts, targets):
        cx, cy, rx, ry = t["ellipse"]
        bottom = float(np.nonzero(t["visible"].any(axis=1))[0].max()) + 1
        x0, y0, x1, y1 = bbox(comp)
        s = 2 * rx / (x1 - x0)
        height = (y1 - y0) * s
        dst = (cx - rx, bottom - height, cx + rx, bottom)
        p_rgb, p_a = place(rgb, a, (x0, y0, x1, y1), dst, a.shape)
        lum = p_rgb.mean(axis=2)
        highlight = (lum > 200) & (_sat(p_rgb) < 0.25)
        p_rgb = colour_match(p_rgb, p_a, neutral, t["visible"], highlight)
        layer = np.zeros((h, w, 4), np.float32)
        layer[..., :3] = p_rgb
        layer[..., 3] = p_a * 255
        ell = (dst[0] + dst[2]) / 2, (dst[1] + dst[3]) / 2, (dst[2] - dst[0]) / 2, (dst[3] - dst[1]) / 2
        out.append({"layer": layer, "visible": t["visible"], "ellipse": tuple(float(v) for v in ell)})
        notes.append(f"iris scaled by {s:.2f} to the blueprint's ({2 * rx:.0f} px wide)")
    return out


def fit_brows(cfg: AvatarConfig, neutral: np.ndarray, geo: FaceGeometry, notes: list
              ) -> tuple[np.ndarray, np.ndarray] | None:
    """The supplied brows, each fitted into the box of the blueprint's brow: (colour, alpha)."""
    src = load(cfg, "brows", (neutral.shape[1], neutral.shape[0]))
    if src is None:
        return None
    targets = blobs(find_brows(neutral, geo), int(20 * geo.k ** 2))
    rgb, a = key_out(src)
    parts = blobs(a > 0.5, 100)
    if len(targets) != 2 or len(parts) != 2:
        notes.append(f"brows: {len(targets)} found in the blueprint, {len(parts)} in the brows image; "
                     "the blueprint's own are used")
        return None
    out_rgb = np.zeros_like(rgb)
    out_a = np.zeros_like(a)
    for comp, t in zip(parts, targets):
        sb, tb = bbox(comp), bbox(t)
        p_rgb, p_a = place(rgb, a, sb, tb, a.shape)
        out_rgb = p_rgb * p_a[..., None] + out_rgb * (1 - p_a[..., None])
        out_a = np.maximum(out_a, p_a)
        notes.append(f"brow scaled by {(tb[2] - tb[0]) / (sb[2] - sb[0]):.2f} x {(tb[3] - tb[1]) / (sb[3] - sb[1]):.2f}"
                     " to the blueprint's")
    return out_rgb, out_a


def hair_frame(neutral: np.ndarray, neutral_hair: np.ndarray, notes: list) -> tuple[float, float, float] | None:
    """The similarity (s, tx, ty) that takes the hair blueprint onto the face blueprint,
    from the two irises each shows."""
    h, w = neutral.shape[:2]
    band = np.zeros((h, w), bool)
    band[int(0.3 * h):int(0.75 * h)] = True
    a, b = iris_centres(neutral, band), iris_centres(neutral_hair, band)
    if len(a) != 2 or len(b) != 2:
        notes.append("the eyes of the hair blueprint weren't found: hair left out")
        return None
    s = np.hypot(a[1][0] - a[0][0], a[1][1] - a[0][1]) / np.hypot(b[1][0] - b[0][0], b[1][1] - b[0][1])
    ca, cb = np.mean(a, axis=0), np.mean(b, axis=0)
    tx, ty = ca[0] - s * cb[0], ca[1] - s * cb[1]
    notes.append(f"hair blueprint scaled by {s:.2f} onto the face blueprint")
    return float(s), float(tx), float(ty)


def fit_to(alpha: np.ndarray, target: np.ndarray, outside: np.ndarray,
           scales=np.arange(0.8, 1.41, 0.02)) -> tuple[float, float, float]:
    """The scale and shift (s, tx, ty) that best lay `alpha` (0-1) over `target` (bool):
    on a coarse grid, what covers the target minus what falls `outside` (elsewhere, as
    behind the head, counts for nothing)."""
    f = 128 / max(alpha.shape)

    def small(m):
        return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize(
            (round(m.shape[1] * f), round(m.shape[0] * f)), Image.BILINEAR), np.float32) / 255

    A, T, O = small(alpha), small(target.astype(np.float32)), small(outside.astype(np.float32))
    ya, xa = np.nonzero(A > 0.5)
    yt, xt = np.nonzero(T > 0.5)
    best = None
    for s in scales:
        # centre onto centre (the part may cover more than the target, as hair behind
        # the head does), then a search around it
        for ty in range(-16, 17, 2):
            for tx in range(-16, 17, 2):
                bx = xt.mean() - s * xa.mean() + tx
                by = yt.mean() - s * ya.mean() + ty
                M = similarity(A, s, bx, by, T.shape, Image.BILINEAR)
                v = (M * T).sum() - 2 * (M * O).sum()
                if best is None or v > best[0]:
                    best = (v, s, bx, by)
    _, s, tx, ty = best
    return float(s), float(tx / f), float(ty / f)


def _grown(mask: np.ndarray, px: float, blur: float = 0) -> np.ndarray:
    im = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(px) | 1))
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(im, np.float32) / 255


def face_fill(neutral: np.ndarray, lm: Landmarks) -> np.ndarray:
    """The face inside its line work: what a fill from below the eyes' middle reaches."""
    k = FaceGeometry(lm).k
    open_ = (neutral.mean(axis=2) > 120) & silhouette(neutral)
    cx, cy = int(lm.mouth[0]), int((lm.eye_left[1] + lm.eye_right[1]) / 2 + 20 * k)
    inside = np.zeros(open_.shape, bool)
    for comp in _components(open_):
        if ((comp[:, 0] == cy) & (np.abs(comp[:, 1] - cx) < 3)).any():
            inside[comp[:, 0], comp[:, 1]] = True
    return inside


def ears(neutral: np.ndarray, lm: Landmarks) -> np.ndarray:
    """The ears of the (bald) face blueprint: the parts of the head beside the eyes that
    a fill from the face's middle doesn't reach (the ear's line work closes them off)."""
    geo = FaceGeometry(lm)
    k = geo.k
    body = silhouette(neutral)
    open_ = neutral.mean(axis=2) > 120          # not line work
    h, w = body.shape
    inside = face_fill(neutral, lm)
    ey = (lm.eye_left[1] + lm.eye_right[1]) / 2
    band = np.zeros((h, w), bool)
    band[max(0, int(ey - 25 * k)):int(ey + 45 * k)] = True
    found = [c for c in _components(body & ~inside & band & open_)
             if len(c) > 300 * k and (c[:, 1].mean() < lm.eye_left[0] - 20 * k or c[:, 1].mean() > lm.eye_right[0] + 20 * k)]
    out = np.zeros((h, w), bool)
    for c in sorted(found, key=len)[-2:]:
        out[c[:, 0], c[:, 1]] = True
    return (_grown(out, 2 * k) > 0.5) & body


def show_face(a: np.ndarray, neutral: np.ndarray, lm: Landmarks, notes: list) -> np.ndarray:
    """hair_front off the face below the eyes. The hair blueprint shows the jaw line with
    the hair behind it, but its face is narrower than the face blueprint's: generated
    front hair, drawn beside that narrower jaw, lay over the face's cheeks (and its jaw
    line, traced in, as a line across the cheek). Inside the face's line work (and on
    the line), from a little above the eyes' middle down, fading in over the eyes, the
    front layer goes. Hair the blueprint hangs over the cheeks goes with it: a limit."""
    k = FaceGeometry(lm).k
    ey = (lm.eye_left[1] + lm.eye_right[1]) / 2
    inside = _grown(face_fill(neutral, lm), 2.5 * k, k)
    rows = np.clip((np.arange(a.shape[0], dtype=np.float32) - (ey - 10 * k)) / (20 * k), 0, 1)
    cut = inside * rows[:, None]
    covered = float((a * cut).sum())
    if covered > 50 * k * k:
        notes.append(f"hair_front taken off the face below the eyes ({int(covered)} px)")
    return a * (1 - cut)


def show_ears(rgb: np.ndarray, a: np.ndarray, nh_on: np.ndarray, bald: np.ndarray, neutral: np.ndarray,
              lm: Landmarks, notes: list) -> tuple[np.ndarray, np.ndarray]:
    """hair_front with the ears as the hair blueprint shows them. A generator asked for
    the hair in front drew it over the ears, where the blueprint has them showing, a
    few strands across. Over the ears (where hair_front covers them), the front layer
    takes the blueprint's pixels, moved to the face's skin tone, soft-edged: the ear
    and the strands on it exactly as drawn."""
    ear = ears(neutral, lm)
    if ear.sum() == 0 or a[ear].mean() < 0.3:
        return rgb, a
    k = FaceGeometry(lm).k
    region = _grown(ear, 3 * k) > 0.5
    # wide around the ear (the blueprint's ear sits a little off ours, its lobe down to
    # the jaw), up to the face's line: inside it, the face stays
    face = _grown(face_fill(neutral, lm), 1.5 * k) > 0.5
    wide = (_grown(ear, 8 * k) > 0.5) & ~face
    soft = np.minimum(_grown(wide, 1, 2 * k), 1 - _grown(face, 1, 0.7 * k))
    # the tone: the blueprint's skin against the face's, just around the ears
    ring = (_grown(region, 8 * k) > 0.5) & ~region & silhouette(neutral)
    skin = ring & (np.abs(nh_on - bald).max(axis=2) < 30)
    tone = np.median(bald[skin] - nh_on[skin], axis=0) if skin.sum() > 200 else np.zeros(3, np.float32)
    ref = np.clip(nh_on + tone, 0, 255)
    notes.append(f"ears taken from the hair blueprint (hair_front covered {a[ear].mean():.0%} of them)")
    return rgb * (1 - soft[..., None]) + ref * soft[..., None], np.maximum(a * (1 - soft), soft)


def cheeks(neutral: np.ndarray, lm: Landmarks) -> list[tuple[float, float, float, float]]:
    """Boxes of the blueprint's cheeks: under each eye, where the skin is pinker than
    the forehead's. Without a visible blush, a box under each eye."""
    (lx, ly), (rx, ry) = lm.eye_left, lm.eye_right
    e = rx - lx
    rg = neutral[..., 0] - neutral[..., 1]
    y_eye = (ly + ry) / 2
    forehead = np.median(rg[int(y_eye - 0.6 * e):int(y_eye - 0.3 * e), int(lx):int(rx)])
    zone = np.zeros(rg.shape, bool)
    zone[int(y_eye + 0.1 * e):int(y_eye + 0.7 * e), max(0, int(lx - 0.5 * e)):int(rx + 0.5 * e)] = True
    found = blobs(zone & (rg > forehead + 10) & (neutral.mean(axis=2) > 150), int(0.003 * e * e))
    if len(found) == 2:
        return [tuple(float(v) for v in bbox(c)) for c in found]
    return [(x - 0.2 * e, y_eye + 0.2 * e, x + 0.2 * e, y_eye + 0.5 * e) for x in (lx, rx)]


def fit_blush(img: np.ndarray, neutral: np.ndarray, lm: Landmarks, notes: list) -> np.ndarray | None:
    """The supplied blush, each patch centred on a cheek of the blueprint, as wide as it,
    softened and at about half strength (the recipes fade it in further): RGBA."""
    rgb, a = key_out(img, lo=25, hi=90)
    parts = blobs(a > 0.5, 300)
    if len(parts) != 2:
        notes.append(f"blush: {len(parts)} patches found, not 2; left out")
        return None
    out_rgb, out_a = np.zeros_like(rgb), np.zeros_like(a)
    for comp, (X0, Y0, X1, Y1) in zip(parts, cheeks(neutral, lm)):
        x0, y0, x1, y1 = bbox(comp)
        w = X1 - X0
        h = (y1 - y0) * w / (x1 - x0)
        cy = (Y0 + Y1) / 2
        p_rgb, p_a = place(rgb, a, (x0, y0, x1, y1), (X0, cy - h / 2, X1, cy + h / 2), a.shape)
        out_rgb = np.where(p_a[..., None] > out_a[..., None], p_rgb, out_rgb)
        out_a = np.maximum(out_a, p_a)
    # one flat colour: a blush is a tint, and unmixing its soft edge from a coloured
    # background left a dark rim
    solid = out_a > 0.9
    if solid.any():
        out_rgb[:] = np.median(out_rgb[solid], axis=0)
    soft = max(1.0, 0.08 * (lm.eye_right[0] - lm.eye_left[0]))
    out_a = np.asarray(Image.fromarray((out_a * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(soft)),
                       np.float32) / 255 * 0.55
    notes.append("blush fitted to the blueprint's cheeks")
    layer = np.zeros((*out_a.shape, 4), np.float32)
    layer[..., :3] = out_rgb
    layer[..., 3] = out_a * 255
    return layer


def assemble(cfg: AvatarConfig) -> dict:
    """Everything a layered set's build needs: {bald (face + irises + brows: what the
    role images are aligned to), nobrows (bald without its brows), base (bald with the
    hair behind it), hair_front and blush (RGBA or None), irises (gaze.irises format or
    None), landmarks, notes}."""
    notes: list[str] = []
    neutral = load(cfg, "neutral")
    if neutral is None:
        raise SystemExit("a layered set needs neutral.* (the blueprint)")
    size = (neutral.shape[1], neutral.shape[0])
    face = load(cfg, "face", size)
    if face is None:
        raise SystemExit("a layered set needs face.* (white eyeballs, no brows)")
    lm = cfg.landmarks
    if lm is None:
        mouth_open = None
        for r in ("mouth_D", "mouth_C"):
            spec = cfg.roles.get(r, {})
            if spec.get("file"):
                mouth_open = np.asarray(Image.open(cfg.file(spec["file"])).convert("RGB").resize(size), np.float32)
                break
        lm = landmarks(face, mouth_open)
        if lm is None:
            raise SystemExit("the landmarks couldn't be found on face.*; set them with `python -m avatarkit landmarks`")
        notes.append(f"landmarks found: eyes {lm.eye_left}, {lm.eye_right}, mouth {lm.mouth}")
    geo = FaceGeometry(lm)
    white = (_sat(face) < 0.08) & (face.mean(axis=2) > 225) & silhouette(face)
    bald = face.copy()
    found = fit_irises(cfg, neutral, white, geo, notes)
    if found:
        # at rest, inside the face's whites (a pixel grown, softened)
        m = np.asarray(Image.fromarray((white * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
                       .filter(ImageFilter.GaussianBlur(0.7)), np.float32) / 255
        for e in found:
            a = e["layer"][..., 3:] / 255 * m[..., None]
            bald = bald * (1 - a) + e["layer"][..., :3] * a
    if part_file(cfg, "highlights") and found:
        notes.append("highlights: the irises bring their own, so highlights.* isn't used")
    br = fit_brows(cfg, neutral, geo, notes)
    nobrows = bald.copy()
    if br is not None:
        rgb, a = br
        bald = bald * (1 - a[..., None]) + rgb * a[..., None]
    else:
        # the blueprint's brows over the face
        bm = find_brows(neutral, geo)
        bald[bm] = neutral[bm]
    base, front = bald.copy(), None
    nh = load(cfg, "neutral_hair", size)
    if nh is not None:
        frame = hair_frame(neutral, nh, notes)
        if frame is not None:
            s, tx, ty = frame
            nh_on = similarity(nh, s, tx, ty, nh.shape)
            # its figure found before it's moved: scaled down, the moved image has an
            # empty margin, which cuts its background off from the border
            nh_fig = similarity(silhouette(nh).astype(np.float32), s, tx, ty, nh.shape[:2]) > 0.5
            hair_target = nh_fig & ~silhouette(face)
            body = silhouette(face)
            k = geo.k
            hf = load(cfg, "hair_front", size)
            front_a = np.zeros(nh_fig.shape, np.float32)
            if hf is not None:
                frgb, front_a = key_out(hf)
                # drawn on the hair blueprint: the same similarity
                frgb = similarity(frgb, s, tx, ty, frgb.shape)
                front_a = np.clip(similarity(front_a, s, tx, ty, front_a.shape), 0, 1)
            # nothing of hair_back outside the blueprint's hair and hair_front (grown a
            # little): it came out wider, a second outline beside the front's. hair_front
            # itself isn't clipped: its curls reach out past the blueprint's, and cut
            # there they faded out
            outline = np.maximum(_grown(nh_fig, 12 * k, 3 * k), _grown(front_a > 0.5, 4 * k, 2 * k))
            hb = load(cfg, "hair_back", size)
            if hb is not None:
                rgb, a = key_out(hb)
                fs, fx, fy = fit_to(a, hair_target, ~nh_fig)
                rgb, a = similarity(rgb, fs, fx, fy, rgb.shape), np.clip(similarity(a, fs, fx, fy, a.shape), 0, 1)
                a = a * outline
                bgc = background(face)
                back = bgc[None, None, :] * (1 - a[..., None]) + rgb * a[..., None]
                bm = np.asarray(Image.fromarray((body * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1)),
                                np.float32)[..., None] / 255
                base = back * (1 - bm) + bald * bm
                notes.append(f"hair_back fitted: scale {fs:.2f}")
            if hf is not None:
                rgb, a = frgb, front_a
                a = show_face(a, neutral, lm, notes)
                rgb, a = show_ears(rgb, a, nh_on, bald, neutral, lm, notes)
                front = np.zeros((*a.shape, 4), np.float32)
                front[..., :3] = rgb
                front[..., 3] = a * 255
                notes.append("hair_front laid on the hair blueprint")
    blush = None
    bl = load(cfg, "blush", size)
    if bl is not None:
        blush = fit_blush(bl, neutral, lm, notes)
    return {"bald": bald, "nobrows": nobrows, "base": base, "hair_front": front, "irises": found,
            "blush": blush, "landmarks": lm, "notes": notes}


def with_back(layer: Image.Image, bald: np.ndarray, base: np.ndarray) -> Image.Image:
    """A full-size layer made against the bald face, put on the base with the hair behind:
    what it didn't change is the base's."""
    if layer.mode == "RGBA":
        return layer
    arr = np.asarray(layer.convert("RGB"), np.float32)
    same = np.abs(arr - bald).max(axis=2) <= 2
    out = np.where(same[..., None], base, arr)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
