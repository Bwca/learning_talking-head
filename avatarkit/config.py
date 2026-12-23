"""avatar.json: everything needed to rebuild one avatar from its source images.

Lives next to the images (e.g. avatars/female/avatar.json). Paths inside are relative to it.

    {
      "name": "elf",                         # sprite set name (web/sprites/<name>/)
      "base": "neutral.jpeg",                # neutral face, eyes open, mouth closed
      "landmarks": {                         # pixel positions on the base image
        "eye_left": [320, 272], "eye_right": [435, 275], "mouth": [377, 360]
      },
      "crop": [120, 0, 648, 490],            # optional: x0, y0, x1, y1 of the shown area
      "style": "anime illustration, ...",    # optional: prompt prefix for generators
      "persona": {"name": "...", "lines": ["...", ...]},  # optional: lines the page offers
      "roles": {
        "mouth_D": {"file": "mouth_D.jpeg"},
        "mouth_C": {"file": "mouth_C.jpeg", "nudge": [0, -2]},
        "expr_smile": {"file": "grin.jpeg", "note": "picked by agent: ..."}
      }
    }
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .roles import role as lookup_role


@dataclass
class Landmarks:
    eye_left: tuple[float, float]
    eye_right: tuple[float, float]
    mouth: tuple[float, float]


@dataclass
class AvatarConfig:
    path: Path                       # the avatar.json file
    name: str
    base: str
    landmarks: Landmarks | None = None
    crop: tuple[int, int, int, int] | None = None
    style: str = ""
    persona: dict | None = None      # {"name": ..., "lines": [...]}: what the web page offers to say
    roles: dict[str, dict] = field(default_factory=dict)
    extra: dict = field(default_factory=dict)   # unknown keys, preserved on save

    @property
    def dir(self) -> Path:
        return self.path.parent

    def file(self, rel: str) -> Path:
        p = (self.dir / rel).resolve()
        return p

    @classmethod
    def load(cls, path: Path | str) -> "AvatarConfig":
        path = Path(path)
        if path.is_dir():
            path = path / "avatar.json"
        data = json.loads(path.read_text())
        lm = data.pop("landmarks", None)
        cfg = cls(
            path=path,
            name=data.pop("name"),
            base=data.pop("base"),
            landmarks=Landmarks(**{k: tuple(v) for k, v in lm.items()}) if lm else None,
            crop=tuple(data.pop("crop")) if data.get("crop") else data.pop("crop", None),
            style=data.pop("style", ""),
            persona=data.pop("persona", None),
            roles=data.pop("roles", {}),
        )
        cfg.extra = data
        for r in cfg.roles:
            lookup_role(r)  # validate names early
        return cfg

    def to_json(self) -> dict:
        out = {"name": self.name, "base": self.base}
        if self.landmarks:
            out["landmarks"] = {k: list(v) for k, v in vars(self.landmarks).items()}
        if self.crop:
            out["crop"] = list(self.crop)
        if self.style:
            out["style"] = self.style
        if self.persona:
            out["persona"] = self.persona
        out["roles"] = self.roles
        out.update(self.extra)
        return out

    def save(self) -> None:
        self.path.write_text(_dumps(self.to_json()) + "\n")


def _dumps(v, indent: int = 0) -> str:
    """JSON with short lists and objects kept on one line, so avatar.json stays readable."""
    flat = json.dumps(v, ensure_ascii=False)
    if not isinstance(v, (dict, list)) or len(flat) + indent <= 88:
        return flat
    pad, inner = " " * indent, " " * (indent + 2)
    if isinstance(v, list):
        return "[\n" + ",\n".join(inner + _dumps(x, indent + 2) for x in v) + "\n" + pad + "]"
    items = (inner + json.dumps(k, ensure_ascii=False) + ": " + _dumps(x, indent + 2) for k, x in v.items())
    return "{\n" + ",\n".join(items) + "\n" + pad + "}"
