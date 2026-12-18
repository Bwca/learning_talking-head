#!/usr/bin/env python3
"""Turn separately generated images of one character into an inpainting-style set.

AI generators rarely keep hair, clothes and jewellery identical between images, so the
images can't be diffed directly. Instead, each image is aligned to the base face (a
brute-force search over scale and shift that matches the face's edges), then only the
relevant region (mouth, eyes, or the whole inner face for expressions) is transplanted
onto the base. The skin tone is colour-matched and the edge feathered. The output folder
can then be fed to make_sprites.py.

Usage:
    align_set.py SRC_DIR OUT_DIR --base neutral.jpeg \\
        --eyes 320,272,435,275 --mouth 377,360 \\
        --map mouth_B=mouth_B.jpeg --map eyes_closed="eyes closed.jpeg" ...

Roles starting with "mouth_" transplant the mouth region, "eyes_" the eye region, and
"brows_" the brows. "expr_<name>" is a whole expression: it writes expr_<name> (brows and eyes) and
exprm_<name> (its mouth).
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


def gray_edges(im: Image.Image) -> np.ndarray:
    g = np.asarray(im.convert("L"), dtype=np.float32)
    gx = np.abs(np.diff(g, axis=1, append=g[:, -1:]))
    gy = np.abs(np.diff(g, axis=0, append=g[-1:, :]))
    e = np.minimum(gx + gy, 80.0)
    return e


def transform(im: Image.Image, s: float, dx: float, dy: float, cx: float, cy: float) -> Image.Image:
    """Scale by s around (cx, cy), then shift by (dx, dy). Same size output."""
    # PIL wants the inverse map: output (x, y) -> input coords.
    a = 1.0 / s
    c = cx - a * (cx + dx)
    f = cy - a * (cy + dy)
    return im.transform(im.size, Image.AFFINE, (a, 0, c, 0, a, f), resample=Image.BICUBIC)


def align(base: Image.Image, img: Image.Image, box, ignore_mask: np.ndarray, centre):
    """Find s, dx, dy so that transform(img) matches base inside box."""
    x0, y0, x1, y1 = box
    ref = gray_edges(base)[y0:y1, x0:x1]
    w = (1.0 - ignore_mask[y0:y1, x0:x1]).astype(np.float32)
    best = None
    cx, cy = centre

    def score(s, dx, dy):
        t = gray_edges(transform(img, s, dx, dy, cx, cy))[y0:y1, x0:x1]
        return float(((t - ref) ** 2 * w).sum() / w.sum())

    # coarse: scale steps, integer shifts via slicing of the scaled image
    pad = 24
    for s in np.arange(0.90, 1.1201, 0.01):
        t = gray_edges(transform(img, s, 0, 0, cx, cy))
        for dy in range(-pad, pad + 1, 2):
            for dx in range(-pad, pad + 1, 2):
                # shifting the image by (dx, dy) means reading at (x - dx, y - dy)
                tt = t[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
                v = float(((tt - ref) ** 2 * w).sum() / w.sum())
                if best is None or v < best[0]:
                    best = (v, s, dx, dy)
    # fine
    _, s0, dx0, dy0 = best
    for s in np.arange(s0 - 0.008, s0 + 0.0081, 0.004):
        for dy in np.arange(dy0 - 1.5, dy0 + 1.51, 0.5):
            for dx in np.arange(dx0 - 1.5, dx0 + 1.51, 0.5):
                v = score(s, dx, dy)
                if v < best[0]:
                    best = (v, s, dx, dy)
    return best


def ellipse_mask(size, ellipses) -> np.ndarray:
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    m = np.zeros((h, w), np.float32)
    for (cx, cy, rx, ry) in ellipses:
        m = np.maximum(m, (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1).astype(np.float32))
    return m


def feather(m: np.ndarray, r: float) -> np.ndarray:
    im = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
    return np.asarray(im, dtype=np.float32) / 255.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--base", required=True)
    ap.add_argument("--eyes", required=True, help="lx,ly,rx,ry eye centres on the base")
    ap.add_argument("--mouth", required=True, help="x,y mouth centre on the base")
    ap.add_argument("--map", action="append", default=[], help="role=filename (repeatable)")
    ap.add_argument("--feather", type=float, default=5.0)
    ap.add_argument("--nudge", action="append", default=[],
                    help="role=dx,dy extra shift in px for one output layer (repeatable)")
    ap.add_argument("--no-centre-mouth", action="store_true",
                    help="don't re-centre mouths horizontally on the base mouth")
    args = ap.parse_args()

    base = Image.open(args.src / args.base).convert("RGB")
    W, H = base.size
    lx, ly, rx, ry = (float(v) for v in args.eyes.split(","))
    mx, my = (float(v) for v in args.mouth.split(","))
    eye_d = rx - lx                      # inter-eye distance: everything scales off it
    k = eye_d / 115.0

    mouth_e = [(mx, my + 6 * k, 38 * k, 30 * k)]
    eye_e = [(lx, ly, 42 * k, 32 * k), (rx, ry, 42 * k, 32 * k)]
    brow_e = [(lx, ly - 34 * k, 42 * k, 20 * k), (rx, ry - 34 * k, 42 * k, 20 * k)]
    regions = {
        "mouth": mouth_e,
        "eyes": eye_e,
        "brows": brow_e,
        "expr": mouth_e + eye_e + brow_e,
    }
    # face box used for alignment: from brows to chin, eye-to-eye plus margin
    box = (int(lx - 45 * k), int(ly - 45 * k), int(rx + 45 * k), int(my + 35 * k))
    centre = ((lx + rx) / 2, (ly + my) / 2)

    nudges = {}
    for spec in args.nudge:
        r, v = spec.split("=", 1)
        nudges[r] = tuple(float(t) for t in v.split(","))
    base_mid = mouth_mid(np.asarray(base, dtype=np.float32), mx, my, k)

    args.out.mkdir(parents=True, exist_ok=True)
    base.save(args.out / "base.png")
    base_np = np.asarray(base, dtype=np.float32)

    for spec in args.map:
        role, fname = spec.split("=", 1)
        kind = role.split("_", 1)[0]
        if kind not in regions:
            sys.exit(f"unknown role prefix in {role!r}")
        img = Image.open(args.src / fname).convert("RGB")
        if img.size != base.size:
            img = img.resize(base.size, Image.LANCZOS)
        ignore = ellipse_mask(base.size, regions[kind] if kind != "expr" else mouth_e)
        v, s, dx, dy = align(base, img, box, ignore, centre)
        al = np.asarray(transform(img, s, dx, dy, *centre), dtype=np.float32)

        if kind == "expr":
            # upper face and mouth as separate layers, so the talking mouth can
            # take over while the eyes and brows keep the expression
            name = role.split("_", 1)[1]
            parts = [(f"expr_{name}", eye_e + brow_e), (f"exprm_{name}", mouth_e)]
        else:
            parts = [(role, regions[kind])]
        for out_role, ells in parts:
            ndx, ndy = nudges.get(out_role, (0.0, 0.0))
            if out_role.startswith(("mouth_", "exprm_")) and not args.no_centre_mouth:
                # generators often draw the mouth a few px off relative to the rest of
                # the face; centre it on the base mouth so it doesn't jump sideways
                ndx += base_mid - mouth_mid(al, mx, my, k)
            part = al
            if ndx or ndy:
                part = np.asarray(transform(Image.fromarray(al.astype(np.uint8)), 1.0, ndx, ndy, 0, 0),
                                  dtype=np.float32)
            shift = emit(base_np, part, ellipse_mask(base.size, ells), k, args.feather, args.out / f"{out_role}.png")
            print(f"{out_role:16s} <- {fname:22s} scale {s:.3f} shift ({dx:+.1f},{dy:+.1f}) err {v:.1f} "
                  f"nudge ({ndx:+.1f},{ndy:+.1f}) tone {shift.round(1).tolist()}")


def mouth_mid(arr, mx, my, k):
    """Horizontal centre of the mouth's dark line work (lip line, opening)."""
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    rx, ry = 30 * k, 24 * k
    cy = my + 4 * k
    e = ((xx - mx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    inside, ring = e <= 1, (e > 1.4) & (e <= 2.2)
    lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    dark = inside & (lum < np.median(lum[ring]) - 45)
    xs = np.nonzero(dark)[1]
    if len(xs) < 10:
        return float(mx)
    lo, hi = np.percentile(xs, [3, 97])
    return float((lo + hi) / 2)


def emit(base_np, al, region, k, feather_r, path):
    # colour-match the skin: mean difference in a ring just outside the region
    grown = feather(region, 10 * k) > 0.02
    ring = grown & (region < 0.5)
    shift = (base_np[ring] - al[ring]).mean(axis=0)
    al = np.clip(al + shift * 0.9, 0, 255)

    # take only what really changed (lips, lids...), not the surrounding skin
    diff = np.abs(al - base_np).max(axis=2)
    changed = Image.fromarray(((diff > 28) * 255).astype(np.uint8))
    changed = changed.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MaxFilter(int(9 * k) | 1))
    changed = np.asarray(changed, dtype=np.float32) / 255.0
    m = feather(region * changed, feather_r * k)[..., None]
    out = base_np * (1 - m) + al * m
    Image.fromarray(out.astype(np.uint8)).save(path)
    return shift

if __name__ == "__main__":
    main()
