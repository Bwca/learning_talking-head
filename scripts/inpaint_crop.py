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
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat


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
    ap.add_argument("--strength", type=float, default=1.0)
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

    m = Path(a.models)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        base.crop(crop).resize((a.size, a.size), Image.LANCZOS).save(t / "in.png")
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
            "-p", a.prompt, "-s", str(a.seed),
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
    result = base.copy()
    result.paste(patch, crop[:2], soft)
    result.save(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
