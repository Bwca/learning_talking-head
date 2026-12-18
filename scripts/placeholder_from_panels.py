#!/usr/bin/env python3
"""One-off: fake a sprite input set from the two-panel reference image.

The reference has an eyes-closed/mouth-closed panel (left) and an eyes-open/
mouth-open panel (right). We use the right panel as the base, patch in the
left panel's closed mouth, and derive the other mouth shapes by squashing the
open mouth. Rough, but enough to exercise the sprite pipeline until a proper
inpainted set exists.

Usage: placeholder_from_panels.py REFERENCE.jpg OUT_DIR
  e.g. placeholder_from_panels.py references/two-panel-reference.jpeg web/sprites/placeholder
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)

im = Image.open(src).convert("RGB")
left = im.crop((0, 0, 382, 768))    # eyes closed, mouth closed
right = im.crop((386, 0, 768, 768))  # eyes open, mouth open

MOUTH_C, MOUTH_R = (191, 331), (27, 21)   # centre / radii covering the open mouth
EYES = [((155, 263), (46, 25)), ((239, 263), (42, 25))]


def ellipse_mask(size, centre, radii, feather=4):
    m = Image.new("L", size, 0)
    (cx, cy), (rx, ry) = centre, radii
    ImageDraw.Draw(m).ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255)
    return m.filter(ImageFilter.GaussianBlur(feather))


def paste_region(dst, src_img, centre, radii):
    dst.paste(src_img, (0, 0), ellipse_mask(dst.size, centre, radii))


# base: open eyes (right) + closed mouth (left)
base = right.copy()
paste_region(base, left, MOUTH_C, MOUTH_R)
base.save(out / "base.png")

# eyes closed: base + left panel's closed eyes
closed = base.copy()
for c, r in EYES:
    paste_region(closed, left, c, r)
closed.save(out / "eyes_closed.png")

# mouths: take the open mouth patch and squash it into other shapes
box = (MOUTH_C[0] - 22, 311, MOUTH_C[0] + 22, 352)   # open mouth incl. a little skin
patch = right.crop(box)
pw, ph = patch.size


def mouth_variant(name, sx, sy):
    w, h = max(1, round(pw * sx)), max(1, round(ph * sy))
    p = patch.resize((w, h), Image.LANCZOS)
    img = base.copy()
    x = MOUTH_C[0] - w // 2
    y = 316 - round((h - ph * 0.12) * 0.15)   # keep the upper lip roughly in place
    mask = ellipse_mask((w, h), (w / 2, h / 2), (w / 2 - 2, h / 2 - 2), feather=2)
    img.paste(p, (x, y), mask)
    img.save(out / f"{name}.png")


right.save(out / "mouth_D.png")         # wide open: the original
mouth_variant("mouth_C", 0.95, 0.72)    # open
mouth_variant("mouth_B", 1.0, 0.42)     # teeth together-ish
mouth_variant("mouth_F", 0.62, 0.7)     # rounded
print("wrote", sorted(p.name for p in out.iterdir()))
