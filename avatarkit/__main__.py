"""Command line: python -m avatarkit <command> ...  (every command prints JSON)

  roles                                 the role catalogue
  init DIR --name N --base FILE         create DIR/avatar.json
  status CONFIG                         what is assigned, missing, and unused in the folder
  landmarks CONFIG --eye-left X,Y --eye-right X,Y --mouth X,Y [--preview PNG]
  check CONFIG ROLE FILE [--preview PNG] [--nudge DX,DY]
  assign CONFIG ROLE FILE [--nudge DX,DY] [--note TEXT] [--force] [--by JSON]
  skip CONFIG ROLE --reason TEXT [--by JSON]
                                        record that a role has no usable image (build ignores it)
  unassign CONFIG ROLE                  forget an assignment or a skip
  relations CONFIG [--fix] [--all] [--by JSON]
                                        how the assigned mouths compare; --fix swaps images between
                                        mouth roles while that removes warnings (only the agent's
                                        assignments, unless --all)
  build CONFIG [--out-root DIR]         write web/sprites/<name>/ (or DIR/<name>/)
  sheet CONFIG OUT.png                  contact sheet of all built roles
  thumbs CONFIG OUT.png FILE...         contact sheet of candidate images' faces
  mask CONFIG ROLE OUT.png              inpainting mask for a role's region
  size CONFIG                           width and height of the base image

CONFIG is an avatar.json file or the folder containing it. --by records who made a
decision (the agent passes {"provider", "model", "run"}); it is stored with the role.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

from . import pipeline
from .config import AvatarConfig, Landmarks
from .imaging import FaceGeometry, inpaint_mask
from .roles import ROLES, role as lookup_role

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def point(s: str) -> tuple[float, float]:
    x, y = s.split(",")
    return (float(x), float(y))


def cmd_roles(a):
    return {n: {"region": r.region, "prompt": r.prompt, "required": r.required, "visemes": list(r.visemes)}
            for n, r in ROLES.items()}


def cmd_init(a):
    d = Path(a.dir)
    p = d / "avatar.json"
    if p.exists() and not a.force:
        raise SystemExit(f"{p} already exists (use --force to overwrite)")
    if not (d / a.base).exists():
        raise SystemExit(f"base image {d / a.base} not found")
    cfg = AvatarConfig(path=p, name=a.name, base=a.base, style=a.style or "")
    cfg.save()
    return {"created": str(p)}


def cmd_status(a):
    cfg = AvatarConfig.load(a.config)
    images = sorted(p.name for p in cfg.dir.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    used = {cfg.base, *(s.get("file") for s in cfg.roles.values())}
    assigned = {n: s for n, s in cfg.roles.items() if s.get("file")}
    skipped = {n: s["skipped"] for n, s in cfg.roles.items() if not s.get("file") and s.get("skipped")}
    done = assigned.keys() | skipped.keys()
    return {
        "name": cfg.name,
        "base": cfg.base,
        "landmarks": cfg.to_json().get("landmarks"),
        "style": cfg.style,
        "assigned": assigned,
        "skipped": skipped,
        "missing_required": [n for n, r in ROLES.items() if r.required and n not in done],
        "missing_optional": [n for n, r in ROLES.items() if not r.required and not r.auto and n not in done],
        "automatic": [n for n, r in ROLES.items() if r.auto],
        "unused_images": [i for i in images if i not in used],
    }


def cmd_landmarks(a):
    cfg = AvatarConfig.load(a.config)
    cfg.landmarks = Landmarks(point(a.eye_left), point(a.eye_right), point(a.mouth))
    cfg.save()
    out = {"landmarks": cfg.to_json()["landmarks"]}
    if a.preview:
        out.update(pipeline.landmark_preview(cfg, Path(a.preview)))
    return out


def cmd_check(a):
    cfg = AvatarConfig.load(a.config)
    lookup_role(a.role)
    return pipeline.check(cfg, a.role, a.file, Path(a.preview) if a.preview else None,
                          nudge=point(a.nudge) if a.nudge else (0, 0))


def cmd_assign(a):
    cfg = AvatarConfig.load(a.config)
    lookup_role(a.role)
    if not cfg.file(a.file).exists():
        raise SystemExit(f"no such file: {a.file}")
    spec = {"file": a.file}
    if a.nudge:
        spec["nudge"] = list(point(a.nudge))
    if a.note:
        spec["note"] = a.note
    if a.force:
        spec["force"] = True
    if a.by:
        spec["by"] = json.loads(a.by)
    cfg.roles[a.role] = spec
    cfg.save()
    return {"assigned": {a.role: spec}}


def cmd_skip(a):
    cfg = AvatarConfig.load(a.config)
    lookup_role(a.role)
    cfg.roles[a.role] = {"skipped": a.reason, **({"by": json.loads(a.by)} if a.by else {})}
    cfg.save()
    return {"skipped": {a.role: a.reason}}


def cmd_thumbs(a):
    return pipeline.thumbs(AvatarConfig.load(a.config), a.files, Path(a.out))


def cmd_size(a):
    cfg = AvatarConfig.load(a.config)
    w, h = Image.open(cfg.file(cfg.base)).size
    return {"width": w, "height": h}


def cmd_unassign(a):
    cfg = AvatarConfig.load(a.config)
    removed = cfg.roles.pop(a.role, None)
    cfg.save()
    return {"removed": a.role if removed else None}


def cmd_build(a):
    cfg = AvatarConfig.load(a.config)
    return pipeline.build(cfg, Path(a.out_root)) if a.out_root else pipeline.build(cfg)


def cmd_relations(a):
    return pipeline.fix_relations(AvatarConfig.load(a.config), apply=a.fix, only_agent=not a.all,
                                  by=json.loads(a.by) if a.by else None)


def cmd_normalize(a):
    return pipeline.normalize(AvatarConfig.load(a.config), Path(a.out))


def cmd_sheet(a):
    return pipeline.sheet(AvatarConfig.load(a.config), Path(a.out))


def cmd_mask(a):
    cfg = AvatarConfig.load(a.config)
    geo = FaceGeometry(cfg.landmarks) if cfg.landmarks else None
    if not geo:
        raise SystemExit("landmarks are not set")
    base = Image.open(cfg.file(cfg.base))
    region = lookup_role(a.role).region
    inpaint_mask(base.size, geo, region).save(a.out)
    return {"mask": a.out, "region": region}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m avatarkit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("roles").set_defaults(fn=cmd_roles)

    p = sub.add_parser("init"); p.set_defaults(fn=cmd_init)
    p.add_argument("dir"); p.add_argument("--name", required=True); p.add_argument("--base", required=True)
    p.add_argument("--style"); p.add_argument("--force", action="store_true")

    p = sub.add_parser("status"); p.set_defaults(fn=cmd_status); p.add_argument("config")

    p = sub.add_parser("landmarks"); p.set_defaults(fn=cmd_landmarks); p.add_argument("config")
    p.add_argument("--eye-left", required=True); p.add_argument("--eye-right", required=True)
    p.add_argument("--mouth", required=True); p.add_argument("--preview")

    p = sub.add_parser("check"); p.set_defaults(fn=cmd_check)
    p.add_argument("config"); p.add_argument("role"); p.add_argument("file")
    p.add_argument("--preview"); p.add_argument("--nudge")

    p = sub.add_parser("assign"); p.set_defaults(fn=cmd_assign)
    p.add_argument("config"); p.add_argument("role"); p.add_argument("file")
    p.add_argument("--nudge"); p.add_argument("--note"); p.add_argument("--force", action="store_true")
    p.add_argument("--by")

    p = sub.add_parser("skip"); p.set_defaults(fn=cmd_skip)
    p.add_argument("config"); p.add_argument("role"); p.add_argument("--reason", required=True)
    p.add_argument("--by")

    p = sub.add_parser("unassign"); p.set_defaults(fn=cmd_unassign)
    p.add_argument("config"); p.add_argument("role")

    p = sub.add_parser("build"); p.set_defaults(fn=cmd_build); p.add_argument("config")
    p.add_argument("--out-root", help="sprite sets folder (default web/sprites)")
    p = sub.add_parser("relations"); p.set_defaults(fn=cmd_relations); p.add_argument("config")
    p.add_argument("--fix", action="store_true"); p.add_argument("--all", action="store_true")
    p.add_argument("--by")
    p = sub.add_parser("normalize"); p.set_defaults(fn=cmd_normalize); p.add_argument("config"); p.add_argument("out")
    p = sub.add_parser("sheet"); p.set_defaults(fn=cmd_sheet); p.add_argument("config"); p.add_argument("out")
    p = sub.add_parser("thumbs"); p.set_defaults(fn=cmd_thumbs)
    p.add_argument("config"); p.add_argument("out"); p.add_argument("files", nargs="+")
    p = sub.add_parser("size"); p.set_defaults(fn=cmd_size); p.add_argument("config")
    p = sub.add_parser("mask"); p.set_defaults(fn=cmd_mask)
    p.add_argument("config"); p.add_argument("role"); p.add_argument("out")

    a = ap.parse_args(argv)
    try:
        result = a.fn(a)
    except SystemExit as e:
        if isinstance(e.code, str):
            print(json.dumps({"error": e.code}))
            sys.exit(1)
        raise
    except (KeyError, ValueError, FileNotFoundError) as e:
        print(json.dumps({"error": str(e).strip("'\"")}))
        sys.exit(1)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
