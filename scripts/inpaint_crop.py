"""Inpaint a small region with stable-diffusion.cpp by working on a zoomed crop.

Inpainting the whole 768x768 image spends almost all the compute on pixels that
must not change, and leaves the mouth only ~100 px to be drawn in (it came out as
a smudge, 20 min on CPU). This crops a square around the mask, scales it to
--size (512 by default), runs sd-cli on that, then pastes the result back
through a feathered mask, so only the region changes.

  python scripts/inpaint_crop.py --base B --mask M --out O --prompt P --seed S \
      [--size 512] [--pad 1.6] [--sd ~/tools/stable-diffusion.cpp/build/bin/sd-cli] \
      [--models ~/models/flux1-schnell] [--steps 4] [--strength 1.0] [--threads N]

Meant as the agent's --gen-cmd (docs/agent.md, "Generating missing images").
Defaults are for FLUX.1-schnell q4_0 (Apache-2.0) with its ae VAE, CLIP-L and T5-XXL.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

# Rough target mouth per viseme, in units of the eye distance: (width, height, teeth).
# Painted onto the base before inpainting (--sketch ROLE), so the model gets the
# size and shape to refine instead of having to invent them; at moderate
# strength it then keeps the surrounding art style. Sizes are from the elf's
# hand-made set (mouth_E's opening is about 0.26 x 0.19 eye distances).
SKETCHES = {
    "mouth_B": (0.40, 0.08, "teeth"),
    "mouth_C": (0.28, 0.12, None),
    "mouth_D": (0.31, 0.30, None),
    "mouth_E": (0.26, 0.19, None),
    "mouth_F": (0.16, 0.12, None),
    "mouth_G": (0.36, 0.08, "upper"),
    "mouth_H": (0.29, 0.20, "tongue"),
}
INSIDE, LINE, TEETH, LIP = (92, 38, 44), (70, 34, 38), (244, 238, 232), (226, 150, 140)
TONGUE = (205, 95, 100)


def sketch(base: Image.Image, role: str, landmarks: dict) -> Image.Image:
    """The base with a crude open mouth for `role` painted over the closed one."""
    (lx, ly), (rx, ry) = landmarks["eye_left"], landmarks["eye_right"]
    mx, my = landmarks["mouth"]
    eye = ((rx - lx) ** 2 + (ry - ly) ** 2) ** 0.5
    w, h, teeth = SKETCHES[role]
    w, h = w * eye, h * eye
    im = base.copy()
    d = ImageDraw.Draw(im)
    # Paint out the closed lips and the shadow under them first, with the skin
    # colour around them; otherwise the model keeps the old shadow and draws the
    # new lower lip on top of it (it then shows as a second shadow).
    k = eye / 115
    zone = (mx - 40 * k, my - 8 * k, mx + 40 * k, my + 28 * k)   # wider than the lips: their corners
    ring = Image.new("L", base.size, 0)
    ImageDraw.Draw(ring).ellipse((zone[0] - 8 * k, zone[1] - 6 * k, zone[2] + 8 * k, zone[3] + 6 * k), fill=255)
    ImageDraw.Draw(ring).ellipse(zone, fill=0)
    skin = tuple(int(v) for v in ImageStat.Stat(base, ring).median)
    patch = Image.new("L", base.size, 0)
    ImageDraw.Draw(patch).ellipse(zone, fill=255)
    # the lip line runs out to the corners at the height of the mouth landmark, where
    # the zone above is already thin: a flat ellipse along the line covers its ends
    ImageDraw.Draw(patch).ellipse((mx - 44 * k, my - 6 * k, mx + 44 * k, my + 6 * k), fill=255)
    im.paste(Image.new("RGB", base.size, skin), (0, 0), patch.filter(ImageFilter.GaussianBlur(3 * k)))
    top = my - h * 0.35          # the opening grows mostly downwards from the lip line
    box = (mx - w / 2, top, mx + w / 2, top + h)
    line = max(1, round(eye / 60))
    if teeth == "upper":         # f/v: upper teeth resting on the lower lip, which is
        # pushed up over where the lower teeth would be; no dark opening
        d.chord((box[0], top - h * 0.6, box[2], top + h * 1.6), 180, 360, fill=TEETH, outline=LINE, width=line)
        d.ellipse((box[0] + w * 0.06, top + h * 0.45, box[2] - w * 0.06, top + h * 1.5), fill=LIP)
        return im.filter(ImageFilter.GaussianBlur(0.8))
    if teeth == "teeth":         # lips around the teeth, or the model draws a bare grimace
        d.ellipse((box[0] + w * 0.1, box[1] - h * 0.15, box[2] - w * 0.1, box[3] + h * 0.5), fill=LIP)
    d.ellipse(box, fill=TEETH if teeth == "teeth" else INSIDE, outline=LINE, width=line)
    if teeth in (None, "tongue"):  # a hint of the upper teeth, as the hand-made set has
        d.chord((mx - w * 0.36, top + 1, mx + w * 0.36, top + h * 0.45), 180, 360, fill=TEETH)
    if teeth == "tongue":        # l: tongue tip up behind the upper teeth, dark gaps beside it
        d.ellipse((mx - w * 0.16, top + h * 0.35, mx + w * 0.16, top + h * 0.98), fill=TONGUE)
    return im.filter(ImageFilter.GaussianBlur(0.8))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--mask", required=True, help="white where to redraw")
    ap.add_argument("--out", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--size", type=int, default=512, help="side of the square crop sent to the model")
    ap.add_argument("--pad", type=float, default=1.6, help="crop side = mask size x pad")
    ap.add_argument("--min-crop", type=int, default=192, help="smallest crop side in base pixels")
    ap.add_argument("--sd", default=os.path.expanduser("~/tools/stable-diffusion.cpp/build/bin/sd-cli"))
    ap.add_argument("--models", default=os.path.expanduser("~/models/flux1-schnell"))
    ap.add_argument("--steps", type=int, default=4)
    ap.add_argument("--strength", type=float, default=0.55,
                    help="0.45-0.6 refines the sketch in the base's style; from 0.75 the model invents (whole faces)")
    ap.add_argument("--sketch", metavar="ROLE", help="paint a rough mouth for this role first (mouth roles only; "
                    "landmarks come from avatar.json next to the base)")
    ap.add_argument("--framing", default="extreme close-up detail of one face, only part of the face visible",
                    help="put before the prompt; the crop is a detail, not a portrait")
    ap.add_argument("--threads", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    a = ap.parse_args()

    base = Image.open(a.base).convert("RGB")
    mask = Image.open(a.mask).convert("L").resize(base.size)
    box = mask.point(lambda v: 255 if v > 127 else 0).getbbox()
    if not box:
        sys.exit("mask is empty")

    # square crop around the mask, kept inside the image
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    side = int(max(box[2] - box[0], box[3] - box[1]) * a.pad)
    side = min(max(side, a.min_crop), *base.size)
    x0 = int(min(max(cx - side / 2, 0), base.width - side))
    y0 = int(min(max(cy - side / 2, 0), base.height - side))
    crop = (x0, y0, x0 + side, y0 + side)

    init = base
    if a.sketch in SKETCHES:
        landmarks = json.loads((Path(a.base).parent / "avatar.json").read_text())["landmarks"]
        init = sketch(base, a.sketch, landmarks)

    m = Path(a.models)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        init.crop(crop).resize((a.size, a.size), Image.LANCZOS).save(t / "in.png")
        mask.crop(crop).resize((a.size, a.size), Image.LANCZOS).save(t / "mask.png")
        cmd = [
            a.sd,
            "--diffusion-model", str(m / "flux1-schnell-q4_0.gguf"),
            "--vae", str(m / "ae.safetensors"),
            "--clip_l", str(m / "clip_l.safetensors"),
            "--t5xxl", str(m / "t5-v1_1-xxl-encoder-Q4_K_M.gguf"),
            "--mmap", "-t", str(a.threads),
            "--cfg-scale", "1.0", "--sampling-method", "euler",
            "--steps", str(a.steps), "--strength", str(a.strength),
            "-i", str(t / "in.png"), "--mask", str(t / "mask.png"),
            # The crop shows part of a face, but the avatar's style prompt describes the
            # whole character; at high strength the model then draws a tiny complete
            # person in the mouth. Say what the picture is.
            "-p", f"{a.framing}, {a.prompt}", "-s", str(a.seed),
            "-W", str(a.size), "-H", str(a.size),
            "-o", str(t / "out.png"),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not (t / "out.png").exists():
            sys.stderr.write((r.stderr or r.stdout)[-2000:])
            return 1
        patch = Image.open(t / "out.png").convert("RGB").resize((side, side), Image.LANCZOS)

    # The model drifts in colour over the whole crop (a pale square around the
    # mouth). Shift the patch so it matches the base in a ring just outside the
    # mask, where both should show the same skin.
    hard = mask.crop(crop).point(lambda v: 255 if v > 127 else 0)
    ring = ImageChops.subtract(hard.filter(ImageFilter.MaxFilter(31)), hard.filter(ImageFilter.MaxFilter(11)))
    if ring.getbbox():
        src, ref = ImageStat.Stat(patch, ring).mean, ImageStat.Stat(base.crop(crop), ring).mean
        patch = Image.merge("RGB", [ch.point(lambda v, d=r - s: v + d) for ch, s, r in zip(patch.split(), src, ref)])

    # paste back only inside the (slightly grown, feathered) mask
    soft = mask.crop(crop).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(6))
    if a.sketch in SKETCHES:
        # The model likes to redraw the nose too (longer, darker tip). Keep the base
        # above the upper lip: from 17 k above the mouth nothing changes, from 13 k on
        # everything may. The tallest opening (D) starts about 10 k above the mouth.
        (lx, ly), (rx, ry), (mx, my) = landmarks["eye_left"], landmarks["eye_right"], landmarks["mouth"]
        k = ((rx - lx) ** 2 + (ry - ly) ** 2) ** 0.5 / 115
        top, bottom = my - 17 * k - crop[1], my - 13 * k - crop[1]
        ramp = Image.linear_gradient("L").resize((side, side))        # 0 at the top row, 255 at the bottom
        ramp = ramp.point(lambda v: int(255 * min(1.0, max(0.0, (v / 255 * side - top) / (bottom - top)))))
        soft = ImageChops.multiply(soft, ramp)
    result = base.copy()
    result.paste(patch, crop[:2], soft)
    result.save(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
