"""Pack a base image and its full-size variants into a browser sprite set.

Each variant is diffed against the base; the changed region becomes a feathered RGBA
layer cropped to its bounding box. Output: web/sprites/<name>/ with manifest.json, plus
an entry in web/sprites/index.json (which fills the Avatar dropdown).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "web" / "sprites"


def diff_mask(base: Image.Image, var: Image.Image, threshold: int = 22, grow: int = 6,
              feather: float = 3.0) -> Image.Image:
    a = np.asarray(base, dtype=np.int16)
    b = np.asarray(var, dtype=np.int16)
    changed = (np.abs(a - b).max(axis=2) > threshold).astype(np.uint8) * 255
    m = Image.fromarray(changed, "L")
    m = m.filter(ImageFilter.MedianFilter(5))              # drop compression speckle
    m = m.filter(ImageFilter.MaxFilter(grow * 2 + 1))      # close gaps, cover edges
    m = m.filter(ImageFilter.MinFilter(max(1, grow // 2) * 2 + 1))
    return m.filter(ImageFilter.GaussianBlur(feather))


def pack(name: str, base: Image.Image, layers: dict[str, Image.Image], crop=None, scale: float = 1.0,
         out_root: Path = SPRITES, persona: dict | None = None) -> dict:
    """Write the sprite set; returns the manifest."""
    def prep(im: Image.Image) -> Image.Image:
        im = im.convert("RGB")
        if crop:
            im = im.crop(tuple(crop))
        if scale != 1:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        return im

    base = prep(base)
    out = out_root / name
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    base.save(out / "base.png", optimize=True)
    manifest = {"name": name, "width": base.width, "height": base.height, "base": "base.png", "layers": {}}
    if persona:
        manifest["persona"] = persona
    for key in sorted(layers):
        var = prep(layers[key])
        mask = diff_mask(base, var)
        bbox = mask.point(lambda v: 255 if v > 2 else 0).getbbox()
        if not bbox:
            continue
        layer = var.convert("RGBA")
        layer.putalpha(mask)
        layer.crop(bbox).save(out / f"{key}.png", optimize=True)
        x0, y0, x1, y1 = bbox
        manifest["layers"][key] = {"file": f"{key}.png", "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))

    index_path = out_root / "index.json"
    names = sorted({*json.loads(index_path.read_text()), name}) if index_path.exists() else [name]
    index_path.write_text(json.dumps(names, indent=2))
    return manifest
