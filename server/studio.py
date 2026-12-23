"""Avatar studio API: lets the browser page web/studio.html set landmarks and crop.

Only folders directly inside avatars/ that contain an avatar.json are exposed,
and only the landmarks and crop of their avatar.json can be written.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from avatarkit.config import AvatarConfig, Landmarks

ROOT = Path(__file__).resolve().parent.parent
AVATARS = ROOT / "avatars"      # one folder per image set
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

router = APIRouter(prefix="/api/studio")


def _avatars() -> dict[str, Path]:
    """folder name -> avatar.json, for the folders in avatars/ that have one"""
    return {p.parent.name: p for p in sorted(AVATARS.glob("*/avatar.json"))}


def _load(folder: str) -> AvatarConfig:
    path = _avatars().get(folder)
    if not path:
        raise HTTPException(404, f"no avatar folder '{folder}'")
    return AvatarConfig.load(path)


@router.get("/avatars")
def avatars():
    return [{"folder": f, "name": AvatarConfig.load(p).name} for f, p in _avatars().items()]


@router.get("/{folder}")
def config(folder: str):
    cfg = _load(folder)
    images = sorted(p.name for p in cfg.dir.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    return {**cfg.to_json(), "images": images}


@router.get("/{folder}/image/{file}")
def image(folder: str, file: str):
    cfg = _load(folder)
    p = (cfg.dir / file).resolve()
    if p.parent != cfg.dir.resolve() or p.suffix.lower() not in IMAGE_EXTS or not p.is_file():
        raise HTTPException(404, "no such image")
    return FileResponse(p)


Point = tuple[float, float]


class LandmarksIn(BaseModel):
    eye_left: Point
    eye_right: Point
    mouth: Point
    crop: tuple[int, int, int, int] | None = Field(default=None)


@router.post("/{folder}/landmarks")
def set_landmarks(folder: str, body: LandmarksIn):
    cfg = _load(folder)
    (el, er) = sorted([body.eye_left, body.eye_right])   # left = smaller x on the image
    if not (el[0] < body.mouth[0] < er[0] and body.mouth[1] > max(el[1], er[1])):
        raise HTTPException(400, "the mouth should be below and between the eyes")
    cfg.landmarks = Landmarks(eye_left=tuple(round(v) for v in el), eye_right=tuple(round(v) for v in er),
                              mouth=tuple(round(v) for v in body.mouth))
    if body.crop:
        x0, y0, x1, y1 = body.crop
        if x1 - x0 < 64 or y1 - y0 < 64:
            raise HTTPException(400, "crop is too small")
        cfg.crop = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    cfg.save()
    return cfg.to_json()
