#!/usr/bin/env python3
"""Build an avatar sprite set from a base image plus variants.

Input directory (all images same size and framing; only the named part differs):
    base.png        neutral: eyes open, mouth closed            (required)
    mouth_B.png     slightly open, teeth together ("ee", "s")    (optional)
    mouth_C.png     open ("eh")                                  (optional)
    mouth_D.png     wide open ("ah")                             (optional)
    mouth_F.png     rounded small "o" ("oo", "w")                (optional)
    eyes_half.png   eyes half closed                             (optional)
    eyes_closed.png eyes closed                                  (optional)
    brows_up.png    eyebrows raised                              (optional)
    mouth_E/G.png   "oh" / "f,v" mouths                          (optional)
    expr_<n>.png    expression, upper face (brows + eyes)        (optional)
    exprm_<n>.png   that expression's mouth                      (optional)
Any of .png/.jpg/.jpeg/.webp works.

Each variant is diffed against the base; the changed region becomes a feathered
RGBA layer cropped to its bounding box. Output goes to web/sprites/<name>/ with
a manifest.json that the browser renderer reads.

Usage: make_sprites.py INPUT_DIR NAME [--crop x0,y0,x1,y1] [--scale 1.5]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
PREFIXES = ("mouth", "eyes", "brows", "expr", "exprm")  # layer files: <prefix>_<anything>
EXTS = [".png", ".webp", ".jpg", ".jpeg"]


def find(dir_: Path, stem: str) -> Path | None:
    for ext in EXTS:
        p = dir_ / f"{stem}{ext}"
        if p.exists():
            return p
    return None


def load(path: Path, crop, scale: float) -> Image.Image:
    im = Image.open(path).convert("RGB")
    if crop:
        im = im.crop(crop)
    if scale != 1:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    return im


def diff_mask(base: Image.Image, var: Image.Image, threshold: int, grow: int, feather: float) -> Image.Image:
    a = np.asarray(base, dtype=np.int16)
    b = np.asarray(var, dtype=np.int16)
    changed = (np.abs(a - b).max(axis=2) > threshold).astype(np.uint8) * 255
    m = Image.fromarray(changed, "L")
    m = m.filter(ImageFilter.MedianFilter(5))              # drop compression speckle
    m = m.filter(ImageFilter.MaxFilter(grow * 2 + 1))      # close gaps, cover edges
    m = m.filter(ImageFilter.MinFilter(max(1, grow // 2) * 2 + 1))
    return m.filter(ImageFilter.GaussianBlur(feather))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input_dir", type=Path)
    ap.add_argument("name")
    ap.add_argument("--crop", type=lambda s: tuple(int(v) for v in s.split(",")))
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--threshold", type=int, default=22, help="per-channel difference counted as changed")
    ap.add_argument("--grow", type=int, default=6, help="px to grow the changed region")
    ap.add_argument("--feather", type=float, default=3.0, help="edge blur radius in px")
    args = ap.parse_args()

    base_path = find(args.input_dir, "base")
    if not base_path:
        raise SystemExit(f"no base image in {args.input_dir}")
    base = load(base_path, args.crop, args.scale)

    out = ROOT / "web" / "sprites" / args.name
    out.mkdir(parents=True, exist_ok=True)
    base.save(out / "base.png", optimize=True)
    manifest = {"name": args.name, "width": base.width, "height": base.height, "base": "base.png", "layers": {}}

    stems = sorted({p.stem for p in args.input_dir.iterdir()
                    if p.suffix.lower() in EXTS and p.stem.split("_", 1)[0] in PREFIXES and "_" in p.stem})
    for stem in stems:
        p = find(args.input_dir, stem)
        var = load(p, args.crop, args.scale)
        if var.size != base.size:
            raise SystemExit(f"{p.name} is {var.size}, base is {base.size}")
        mask = diff_mask(base, var, args.threshold, args.grow, args.feather)
        bbox = mask.point(lambda v: 255 if v > 2 else 0).getbbox()
        if not bbox:
            print(f"  {stem}: identical to base, skipped")
            continue
        layer = var.convert("RGBA")
        layer.putalpha(mask)
        layer.crop(bbox).save(out / f"{stem}.png", optimize=True)
        x0, y0, x1, y1 = bbox
        manifest["layers"][stem] = {"file": f"{stem}.png", "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}
        print(f"  {stem}: {x1 - x0}x{y1 - y0} at ({x0},{y0})")

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))

    index_path = ROOT / "web" / "sprites" / "index.json"
    names = sorted({*json.loads(index_path.read_text()), args.name}) if index_path.exists() else [args.name]
    index_path.write_text(json.dumps(names, indent=2))
    print(f"wrote {out.relative_to(ROOT)} ({len(manifest['layers'])} layers)")


if __name__ == "__main__":
    main()
