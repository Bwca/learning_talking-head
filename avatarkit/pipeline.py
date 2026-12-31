"""High-level operations on an avatar config: check one candidate, build the set, previews.

Transplants are cached in .cache/avatars/<name>/ keyed by the source file contents and
the settings, so rebuilding after changing one role only redoes that role.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import brows as browkit, checks, gaze, layered, sprites
from .config import AvatarConfig, Landmarks
from .imaging import (FaceGeometry, region_box, transplant, align, ellipse_mask, Alignment, transform,
                      brow_height, find_brows, raise_tongue, half_close_eyes, hide_teeth)
from .roles import ROLES, role as lookup_role

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "avatars"
VERSION = 44  # bump when the transplant algorithm changes, to invalidate the cache


def _digest(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True).encode())
    return h.hexdigest()[:16]


def is_layered(cfg: AvatarConfig) -> bool:
    return bool(cfg.extra.get("layered"))


def assembled(cfg: AvatarConfig) -> dict:
    """A layered set's parts, fitted and put together (layered.assemble), cached by the
    part images' contents. Paths of the images it made, its irises, landmarks and notes.
    Fills in the config's landmarks (and saves them) when it has none."""
    files = [layered.part_file(cfg, p) for p in layered.PARTS]
    blobs = [cfg.file(f).read_bytes() for f in files if f]
    mouth = [cfg.roles.get(r, {}).get("file") for r in ("mouth_D", "mouth_C")]
    lm = cfg.to_json().get("landmarks")
    key = _digest(VERSION, layered.VERSION, *blobs, files, mouth, lm)
    d = CACHE / cfg.name / f"layered.{key}"
    meta = d / "meta.json"
    if not meta.exists():
        r = layered.assemble(cfg)
        d.mkdir(parents=True, exist_ok=True)
        save = lambda a, n, mode="RGB": Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), mode).save(d / n)
        save(r["bald"], "bald.png")
        save(r["nobrows"], "nobrows.png")
        save(r["base"], "base.png")
        if r["hair_front"] is not None:
            save(r["hair_front"], "hair_front.png", "RGBA")
        if r["blush"] is not None:
            save(r["blush"], "blush.png", "RGBA")
        irises = []
        for i, e in enumerate(r["irises"] or []):
            save(e["layer"], f"iris_{i}.png", "RGBA")
            np.save(d / f"iris_{i}_visible.npy", e["visible"])
            irises.append({"layer": f"iris_{i}.png", "visible": f"iris_{i}_visible.npy", "ellipse": e["ellipse"]})
        m = r["landmarks"]
        meta.write_text(json.dumps({"irises": irises, "notes": r["notes"], "hair_front": r["hair_front"] is not None,
                                    "blush": r["blush"] is not None,
                                    "landmarks": {k: list(v) for k, v in vars(m).items()}}, indent=2))
    info = json.loads(meta.read_text())
    if cfg.landmarks is None:
        cfg.landmarks = Landmarks(**{k: tuple(v) for k, v in info["landmarks"].items()})
        cfg.save()
    info["dir"] = d
    return info


def base_path(cfg: AvatarConfig) -> Path:
    """The image role images are aligned to and transplanted into: the base, or for a
    layered set the face put together from its parts (without the hair: generated
    images are bald, and hair would throw off the alignment)."""
    return assembled(cfg)["dir"] / "bald.png" if is_layered(cfg) else cfg.file(cfg.base)


def _require_landmarks(cfg: AvatarConfig) -> FaceGeometry:
    if not cfg.landmarks and is_layered(cfg):
        assembled(cfg)                     # finds them on the parts
    if not cfg.landmarks:
        raise SystemExit("avatar.json has no landmarks yet; mark them with the landmark page "
                         "(/landmarks.html) or `python -m avatarkit landmarks`")
    return FaceGeometry(cfg.landmarks)


def outputs_for(role_name: str) -> list[tuple[str, str]]:
    """(sprite layer key, region) pairs a role produces. Expressions split in two so the
    talking mouth can take over while the eyes and brows keep the expression."""
    r = lookup_role(role_name)
    if r.region == "expr":
        name = role_name.split("_", 1)[1]
        return [(f"expr_{name}", "upper"), (f"exprm_{name}", "mouth")]
    return [(role_name, r.region)]


def process(cfg: AvatarConfig, role_name: str, file: str, nudge=(0, 0), use_cache: bool = True) -> dict:
    """Align `file` for `role_name` and transplant its region(s). Returns
    {layers: {key: path}, metrics, verdict, aligned: path}."""
    geo = _require_landmarks(cfg)
    r = lookup_role(role_name)
    src = cfg.file(file)
    if not src.exists():
        raise SystemExit(f"no such file: {src}")
    base_file = base_path(cfg)
    key = _digest(VERSION, src.read_bytes(), base_file.read_bytes(), cfg.to_json().get("landmarks"),
                  role_name, list(nudge))
    cdir = CACHE / cfg.name
    meta_path = cdir / f"{role_name}.{key}.json"
    if use_cache and meta_path.exists():
        result = json.loads(meta_path.read_text())
        # thresholds may have changed since the measurement: judge again
        main_key, main_region = outputs_for(role_name)[0]
        result["verdict"] = checks.evaluate(role_name, main_region, result["all_metrics"][main_key])
        return result

    cdir.mkdir(parents=True, exist_ok=True)
    base = Image.open(base_file).convert("RGB")
    var = Image.open(src).convert("RGB")
    if var.size != base.size:
        var = var.resize(base.size, Image.LANCZOS)

    outs = outputs_for(role_name)
    # one alignment per source image, shared by its outputs
    ignore = ellipse_mask(base.size, geo.ellipses("mouth" if r.region == "expr" else r.region))
    alignment = align(base, var, geo, ignore)
    layers, metrics_all = {}, {}
    aligned_path = cdir / f"{role_name}.{key}.aligned.png"
    for layer_key, region in outs:
        t = transplant(base, var, geo, region, alignment=alignment, nudge=nudge,
                       guard_brows=layer_key not in GAZE_FRAMES,
                       # a mouth alone keeps its distance below the nose; an expression's
                       # mouth goes with its upper face, from the same image
                       keep_to_nose=r.region == "mouth")
        if layer_key == "mouth_F" and t.metrics.get("teeth_share", 0) > checks.F_TEETH_WARN:
            # F shows no teeth (Rhubarb): paint the opening dark rather than reject the image
            fixed, share = hide_teeth(np.asarray(t.image, dtype=np.float32), geo)
            if fixed is not None:
                t.image = Image.fromarray(np.clip(fixed, 0, 255).astype(np.uint8))
                t.metrics["teeth_hidden"] = share
        if layer_key in GAZE_FRAMES:
            t.image, measures = gaze_frame(np.asarray(base, np.float32), t, geo)
            t.metrics.update(measures)
        elif r.region == "eyes":
            t.image = lid_frame(np.asarray(base, np.float32), t, geo)
        if layer_key == "no_brows":
            t.image, t.metrics["brows_left"] = bare_frame(np.asarray(base, np.float32), t, geo)
        p = cdir / f"{layer_key}.{key}.png"
        t.image.save(p)
        layers[layer_key] = str(p)
        metrics_all[layer_key] = t.metrics
        t.aligned.save(aligned_path)
    # judge on the part that defines the role (expressions: the upper face)
    main_key, main_region = outs[0]
    verdict = checks.evaluate(role_name, main_region, metrics_all[main_key])
    result = {"role": role_name, "file": file, "layers": layers, "metrics": metrics_all[main_key],
              "all_metrics": metrics_all, "verdict": verdict, "aligned": str(aligned_path)}
    meta_path.write_text(json.dumps(result, indent=2))
    return result


# eye frames with blank whites, for the moving irises: at rest, wide open, squinting
GAZE_FRAMES = ("eyes_empty", "eyes_wide", "eyes_squint")


def lid_frame(base: np.ndarray, t, geo: FaceGeometry) -> Image.Image:
    """A blink or smiling-eyes layer: taken whole over the base's eyes and all their line
    work, faint creases and lower lashes included. The transplant takes only strong
    changes, so those stayed under closed lids as a doubled crease and a ghost of the
    lower lashes."""
    comp = np.asarray(t.image, np.float32)
    al = np.asarray(t.aligned, np.float32)
    ink = gaze.eye_ink(base, geo, faint=18, reach=38)[..., None]
    comp = comp * (1 - ink) + al * ink
    return Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8))


def gaze_frame(base: np.ndarray, t, geo: FaceGeometry) -> tuple[Image.Image, dict]:
    """An empty-eye layer: taken whole over the base's eyes and line work and inside its
    own whites (no faint old lashes, no pale ring of the old iris), the image's own brows
    left out. Returns it and what it shows (gaze.frame_measures: the
    content checks)."""
    comp = np.asarray(t.image, np.float32)
    al = np.asarray(t.aligned, np.float32)
    ink = gaze.eye_ink(base, geo)[..., None]
    comp = comp * (1 - ink) + al * ink
    comp = gaze.take_whites(comp, al, geo)
    keep = gaze.without_own_brows(np.ones(comp.shape[:2], np.float32), al, geo)[..., None]
    comp = comp * keep + base * (1 - keep)
    return Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8)), gaze.frame_measures(base, comp, geo)


def gaze_layers(cfg: AvatarConfig, base: Image.Image, frames: dict[str, Image.Image]
                ) -> tuple[dict, dict | None, str]:
    """The moving-eye layers, made from the base and the empty-eye frames (eyes_empty,
    eyes_wide, eyes_squint, whichever the set has): the two irises, and per frame the
    mask of its whites they're drawn through, plus the manifest's `gaze` entry (per
    frame, how far they may move). ({}, None, why) when not possible."""
    geo = _require_landmarks(cfg)
    b = np.asarray(base, np.float32)
    found, why = gaze.irises(b, geo)
    if is_layered(cfg) and assembled(cfg)["irises"]:
        # the supplied irises, whole, fitted to the blueprint's
        info = assembled(cfg)
        found = [{"layer": np.asarray(Image.open(info["dir"] / e["layer"]), np.float32),
                  "visible": np.load(info["dir"] / e["visible"]), "ellipse": tuple(e["ellipse"])}
                 for e in info["irises"]]
        why = "the supplied irises"
    if not found:
        return {}, None, f"the eyes stay still: {why}"
    layers, entry_frames, said = {}, {}, []
    for name, img in frames.items():
        face = np.asarray(img.convert("RGB"), np.float32)
        wm = gaze.whites(face, geo, [e["ellipse"][:2] for e in found])
        if wm.sum() < 100 * geo.k ** 2:
            said.append(f"no white found in {name}")
            continue
        rng = gaze.room(wm, [e["ellipse"] for e in found])
        white = np.zeros((*wm.shape, 4), np.uint8)
        white[..., :3] = 255
        soft = Image.fromarray((gaze.up_to_the_lines(face, wm, geo) * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(0.7))
        white[..., 3] = np.asarray(soft)
        layers[f"white_{name}"] = Image.fromarray(white, "RGBA")
        entry_frames[name] = {"mask": f"white_{name}", "range": rng}
        drop = gaze.rest(wm, [e["ellipse"] for e in found])
        if drop:
            entry_frames[name]["rest"] = drop
        said.append(f"{name}: {rng['left']:g} px left, {rng['right']:g} px right, {rng['up']:g} px up"
                    + (f", resting {drop} px lower" if drop else ""))
    if not entry_frames:
        return {}, None, "the eyes stay still: " + "; ".join(said)
    for side, e in zip("lr", found):
        layers[f"iris_{side}"] = Image.fromarray(np.clip(e["layer"], 0, 255).astype(np.uint8), "RGBA")
    entry = {"frames": entry_frames, "irises": ["iris_l", "iris_r"]}
    whose = "the supplied irises" if is_layered(cfg) else "the base's irises"
    return layers, entry, f"made from {whose}; they move in " + "; ".join(said)


BROW_LIFT = (2.0, 6.0, 14.0)   # in eye-distance units (k): least, default, most


def bare_frame(base: np.ndarray, t, geo: FaceGeometry) -> tuple[Image.Image, float]:
    """The base without its brows, from a no_brows image (its brow area, aligned and
    colour-matched, taken whole). Returns it and how much brow the image still shows,
    as a share of the base's (the content check: a "no brows" image with brows)."""
    al = np.asarray(t.aligned, np.float32)
    out, _, _ = browkit.bare(base, geo, al)
    left = round(float(find_brows(al, geo).sum() / max(1, find_brows(base, geo).sum())), 2)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)), left


def brow_lift(cfg: AvatarConfig, file: str | None = None) -> dict:
    """How far the page raises the brows: measured on a "brows raised" image, else 6 k.

    Image editors redraw brows (thinner, greyer, lower), so the brows of such an image
    never matched the rest of the set: the brows shown are always the base's, moved.
    Only how far the image raises them is taken, when it shows a plausible raise.
    The image is the role's assigned file, else a file named brows_up.* in the folder.
    """
    geo = _require_landmarks(cfg)
    k = geo.k
    lo, default, hi = BROW_LIFT
    base = Image.open(base_path(cfg)).convert("RGB")
    b = np.asarray(base, dtype=np.float32)
    if file is None:
        spec = cfg.roles.get("brows_up", {})
        file = spec.get("file") or next((p.name for p in sorted(cfg.dir.iterdir())
                                         if p.stem.lower() == "brows_up" and p.suffix.lower() in
                                         (".png", ".jpg", ".jpeg", ".webp")), None)
    h_base = brow_height(b, geo)
    if h_base is None:
        return {"ok": False, "lift_px": 0.0, "file": file,
                "note": "no brows found on the base, so the brows don't move"}
    lift, note = default * k, f"default lift ({default:g} k)"
    if file:
        var = Image.open(cfg.file(file)).convert("RGB")
        if var.size != base.size:
            var = var.resize(base.size, Image.LANCZOS)
        a = align(base, var, geo, ellipse_mask(base.size, geo.ellipses("brows")))
        al = np.asarray(transform(var, a.scale, a.dx, a.dy, *geo.centre), dtype=np.float32)
        h_var = brow_height(al, geo)
        if h_var is not None and lo * k <= h_base - h_var <= hi * k:
            lift, note = h_base - h_var, f"lift measured on {file}"
        else:
            shown = "no brows found" if h_var is None else f"it moves them {h_base - h_var:+.0f} px"
            note = f"{file} doesn't show a plausible raise ({shown}); default lift ({default:g} k) used"
    return {"ok": True, "lift_px": round(float(lift), 1), "file": file, "note": note}


def brow_layers(cfg: AvatarConfig, base: Image.Image, bare_img: Image.Image | None, lift_px: float
                ) -> tuple[dict, dict | None, list[dict]]:
    """The moving-brow layers: the face without brows and the two brows (drawn over the
    hair, completed across it), plus the manifest's `brows` entry. `bare_img`: the no_brows layer, if the set has
    one; else the brows are painted out with skin. ({}, None, notes) when not possible."""
    geo = _require_landmarks(cfg)
    b = np.asarray(base, np.float32)
    hair_m = browkit.hair(b, geo)
    if is_layered(cfg):
        # the supplied brows, fitted, over the face without them; no hair crosses them
        # (the hair in front is its own layer, under the brows)
        hair_m = np.zeros_like(hair_m)
        bare_img = Image.open(assembled(cfg)["dir"] / "nobrows.png").convert("RGB")
        src = "the supplied brows fitted to the blueprint's"
    if bare_img is not None and is_layered(cfg):
        face = np.asarray(bare_img, np.float32)
    elif bare_img is not None:
        face, src = np.asarray(bare_img.convert("RGB"), np.float32), "the brow area of no_brows"
    else:
        face, _, src = browkit.bare(b, geo)
    sides = browkit.layers(b, face, geo, hair_m)
    if not sides:
        return {}, None, [{"level": "info", "code": "auto", "message": "no brows found, so the brows don't move"}]
    x0, y0 = (cfg.crop or (0, 0))[:2]
    layers = {"brows_bare": Image.fromarray(np.clip(face, 0, 255).astype(np.uint8))}
    entry = {"bare": "brows_bare", "brows": [], "range": browkit.lift_range(geo.k, lift_px)}
    for sd in sides:
        key = f"brow_{sd['side']}"
        layers[key] = Image.fromarray(np.clip(sd["layer"], 0, 255).astype(np.uint8), "RGBA")
        entry["brows"].append({"layer": key, "inner": [round(sd["inner"][0] - x0, 1), round(sd["inner"][1] - y0, 1)],
                               "outer": [round(sd["outer"][0] - x0, 1), round(sd["outer"][1] - y0, 1)]})
    what = "the supplied brows" if is_layered(cfg) else "the base's brows"
    notes = [{"level": "info", "code": "auto", "message":
              f"{what}, moved by the page over {src}; up to {lift_px:g} px"}]
    if bare_img is None and (browkit.grow(hair_m, int(2 * geo.k)) & find_brows(b, geo)).any():
        notes.append({"level": "warning", "code": "hair", "message":
                      "hair crosses the brows: the skin painted between its strands shows when they "
                      "move; a no_brows image gives a clean brow-less face"})
    return layers, entry, notes


def tongue_up(cfg: AvatarConfig, mouth_c: Image.Image) -> tuple[Image.Image | None, str]:
    """mouth_H (l) made from mouth_C's layer, for sets without a usable "l" image.

    Image editors draw the tongue sticking out and generators change the style; C with
    the tongue tip raised inside its own opening keeps the set's look.
    """
    out, how = raise_tongue(np.asarray(mouth_c.convert("RGB"), dtype=np.float32), _require_landmarks(cfg))
    if out is None:
        return None, f"no image for mouth_H and none could be made from mouth_C ({how}); l uses mouth_C"
    return (Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)),
            f"made from mouth_C with the tongue tip raised ({how})")


def eyes_half(cfg: AvatarConfig, base: Image.Image, closed: Image.Image) -> tuple[Image.Image | None, str]:
    """eyes_half (mid-blink) made from the base and the eyes_closed layer, for sets
    without a usable half-closed image."""
    out, how = half_close_eyes(np.asarray(base, dtype=np.float32),
                               np.asarray(closed.convert("RGB"), dtype=np.float32), _require_landmarks(cfg))
    if out is None:
        return None, f"no image for eyes_half and none could be made ({how}); blinks go straight to closed"
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)), f"made from the base and eyes_closed ({how})"


def normalize(cfg: AvatarConfig, out: Path) -> dict:
    """Write copies of the mouth and eye images that are the base with only that region
    taken from the image: everything else (brows, eyes or mouth, nose, hair) is the base's.

    For looking at and comparing the set, or editing further, without the stray
    emotion an image editor adds when asked for a mouth. Only files named after a mouth
    or eye role are written, as <role>.png; expressions are meant to differ and are left
    out. It's the same transplant that build does, so building from the copies gives the
    same layers.
    """
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for p in sorted(cfg.dir.iterdir()):
        if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or p.name == cfg.base:
            continue
        name = next((n for n in ROLES if n.lower() == p.stem.lower()), None)
        if name is None or ROLES[name].region not in ("mouth", "eyes") or ROLES[name].auto:
            continue
        res = process(cfg, name, p.name)
        dest = out / f"{name}.png"
        Image.open(next(iter(res["layers"].values()))).save(dest)
        written.append({"file": p.name, "role": name, "wrote": str(dest), "ok": res["verdict"]["ok"],
                        "problems": [q["message"] for q in res["verdict"]["problems"] if q["level"] != "info"]})
    return {"written": written}


def assigned_mouths(cfg: AvatarConfig, exclude: str | None = None) -> dict[str, dict]:
    """role -> metrics for the mouth roles assigned in avatar.json (cached results)."""
    out = {}
    for role_name, spec in cfg.roles.items():
        if role_name == exclude or role_name not in checks.OPEN_DELTA or not spec.get("file"):
            continue
        out[role_name] = process(cfg, role_name, spec["file"], nudge=tuple(spec.get("nudge", (0, 0))))["metrics"]
    return out


def _warning_count(rel: dict[str, list[dict]]) -> int:
    # each relation warns on both of its mouths; count each once. Only "shape" warnings
    # point at swapped files ("proportion" ones say a shape is off, swapping won't help)
    return len({p["message"] for probs in rel.values() for p in probs if p["code"] == "shape"})


def fix_relations(cfg: AvatarConfig, apply: bool = False, only_agent: bool = True,
                  by: dict | None = None) -> dict:
    """Swap mouth images between roles while that clears relation warnings.

    Files often come labelled the wrong way round (an image editor's "D" and "E"
    swapped), and each one passes its own checks, so only the set shows it. Tries
    every pair of mouth roles; keeps the swap that removes the most warnings, as
    long as both images still pass their checks in their new roles; repeats until
    no swap helps. With only_agent, roles assigned by hand (a note not starting
    with "agent:") are left alone.
    """
    def swappable(role):
        spec = cfg.roles.get(role, {})
        return spec.get("file") and (not only_agent or str(spec.get("note", "")).startswith("agent:"))

    files = {r: s["file"] for r, s in cfg.roles.items() if r in checks.OPEN_DELTA and s.get("file")}
    cache: dict[tuple[str, str], dict] = {}

    def res(role, file):
        if (role, file) not in cache:
            cache[(role, file)] = process(cfg, role, file)
        return cache[(role, file)]

    def count(fs):
        return _warning_count(checks.relations({r: res(r, f)["metrics"] for r, f in fs.items()}))

    current = count(files)
    swaps = []
    while current:
        best = None
        roles = sorted(r for r in files if swappable(r))
        for i, a in enumerate(roles):
            for b in roles[i + 1:]:
                trial = {**files, a: files[b], b: files[a]}
                if not (res(a, trial[a])["verdict"]["ok"] and res(b, trial[b])["verdict"]["ok"]):
                    continue
                n = count(trial)
                if n < current and (best is None or n < best[0]):
                    best = (n, a, b)
        if not best:
            break
        n, a, b = best
        swaps.append({"roles": [a, b], "files": [files[b], files[a]], "warnings_before": current, "warnings_after": n})
        files[a], files[b] = files[b], files[a]
        current = n

    if apply:
        for sw in swaps:
            for role, file, other in ((sw["roles"][0], sw["files"][0], sw["roles"][1]),
                                      (sw["roles"][1], sw["files"][1], sw["roles"][0])):
                cfg.roles[role] = {"file": file, "note": f"agent: swapped with {other}: the set's mouths "
                                                         f"compare better ({sw['warnings_before']} -> "
                                                         f"{sw['warnings_after']} relation warnings)",
                                   **({"by": by} if by else {})}
        if swaps:
            cfg.save()
    rel = checks.relations({r: res(r, f)["metrics"] for r, f in files.items()})
    return {"swaps": swaps, "applied": apply and bool(swaps),
            "warnings": {r: [p["message"] for p in probs] for r, probs in rel.items() if probs}}


def check(cfg: AvatarConfig, role_name: str, file: str, preview: Path | None = None, nudge=(0, 0)) -> dict:
    if lookup_role(role_name).auto:
        bu = brow_lift(cfg, file)
        return {"role": role_name, "file": file, "ok": bu["ok"],
                "problems": [{"level": "info", "code": "auto", "message": bu["note"]}],
                "metrics": {"brow_lift_px": bu["lift_px"]}}
    res = process(cfg, role_name, file, nudge=nudge)
    problems = list(res["verdict"]["problems"])
    if role_name in checks.OPEN_DELTA:
        # how it compares with the set's other mouths: e.g. a "D" less open than the "E"
        mouths = assigned_mouths(cfg, exclude=role_name)
        mouths[role_name] = res["metrics"]
        problems += checks.relations(mouths)[role_name]
    out = {"role": role_name, "file": file, "ok": res["verdict"]["ok"],
           "problems": problems, "metrics": res["metrics"]}
    if preview:
        candidate_preview(cfg, res, preview)
        out["preview"] = str(preview)
    return out


def candidate_preview(cfg: AvatarConfig, res: dict, path: Path, size: int = 220) -> None:
    """Side by side, around the role's region: base | candidate as drawn | composite."""
    geo = _require_landmarks(cfg)
    base = Image.open(base_path(cfg)).convert("RGB")
    region = lookup_role(res["role"]).region
    box = region_box(geo, "expr" if region in ("expr", "upper") else region, base.size)
    first_layer = next(iter(res["layers"].values()))
    tiles = [("base", base), ("candidate", Image.open(res["aligned"])), ("result", Image.open(first_layer))]
    if len(res["layers"]) > 1:  # expressions: show the mouth half too
        tiles.append(("result (mouth)", Image.open(list(res["layers"].values())[1])))
    bw, bh = box[2] - box[0], box[3] - box[1]
    sc = size / max(bw, bh)
    tw, th = int(bw * sc), int(bh * sc)
    sheet = Image.new("RGB", (tw * len(tiles), th + 18), "white")
    d = ImageDraw.Draw(sheet)
    for i, (label, im) in enumerate(tiles):
        sheet.paste(im.crop(box).resize((tw, th), Image.LANCZOS), (i * tw, 18))
        d.text((i * tw + 4, 3), label, fill="black")
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


def build(cfg: AvatarConfig, out_root: Path = sprites.SPRITES) -> dict:
    """Process every role in the config and write web/sprites/<name>/."""
    base = Image.open(base_path(cfg)).convert("RGB")
    layers, report, metrics = {}, {}, {}
    for role_name, spec in cfg.roles.items():
        if not spec.get("file") or lookup_role(role_name).auto:
            continue
        res = process(cfg, role_name, spec["file"], nudge=tuple(spec.get("nudge", (0, 0))))
        report[role_name] = {"ok": res["verdict"]["ok"], "problems": list(res["verdict"]["problems"])}
        metrics[role_name] = res["metrics"]
        if not res["verdict"]["ok"] and not spec.get("force"):
            report[role_name]["skipped"] = True
            continue
        for k, p in res["layers"].items():
            layers[k] = Image.open(p)
    bu = brow_lift(cfg)
    report["brows_up"] = {"ok": bu["ok"], "problems": [{"level": "info", "code": "auto", "message": bu["note"]}]}
    brows_entry = None
    if bu["ok"]:
        b_layers, brows_entry, notes = brow_layers(cfg, base, layers.pop("no_brows", None), bu["lift_px"])
        layers.update(b_layers)
        report["brows"] = {"ok": brows_entry is not None, "made": sorted(b_layers), "problems": notes}
    layers.pop("no_brows", None)
    if "mouth_H" not in layers and "mouth_C" in layers:
        h_img, note = tongue_up(cfg, layers["mouth_C"])
        report["mouth_H"] = {"ok": h_img is not None, "problems": report.get("mouth_H", {}).get("problems", []) +
                             [{"level": "info", "code": "auto", "message": note}]}
        if h_img is not None:
            layers["mouth_H"] = h_img
    if "eyes_half" not in layers and "eyes_closed" in layers:
        e_img, note = eyes_half(cfg, base, layers["eyes_closed"])
        report["eyes_half"] = {"ok": e_img is not None, "problems": report.get("eyes_half", {}).get("problems", []) +
                               [{"level": "info", "code": "auto", "message": note}]}
        if e_img is not None:
            layers["eyes_half"] = e_img
    gaze_entry = None
    gaze_frames = {f: layers[f] for f in GAZE_FRAMES if f in layers}
    if gaze_frames:
        g_layers, gaze_entry, note = gaze_layers(cfg, base, gaze_frames)
        layers.update(g_layers)
        report["gaze"] = {"ok": gaze_entry is not None, "made": sorted(g_layers),
                          "problems": [{"level": "info", "code": "auto", "message": note}]}
    mouths = {r: m for r, m in metrics.items() if r in checks.OPEN_DELTA}
    for r, probs in checks.relations(mouths).items():
        report[r]["problems"] += probs
    extra = {"noBlink": no_blink(cfg, base, layers)}
    if gaze_entry:
        extra["gaze"] = gaze_entry
    if brows_entry:
        extra["brows"] = brows_entry
    if is_layered(cfg):
        # the hair: behind the head in the base, in front as a layer
        info = assembled(cfg)
        bald = np.asarray(base, np.float32)
        full = np.asarray(Image.open(info["dir"] / "base.png").convert("RGB"), np.float32)
        layers = {k: layered.with_back(v, bald, full) for k, v in layers.items()}
        base = Image.fromarray(np.clip(full, 0, 255).astype(np.uint8))
        if info["hair_front"]:
            layers["hair_front"] = Image.open(info["dir"] / "hair_front.png")
            extra["over"] = ["hair_front"]
            # brows under the hair unless the set asks otherwise (anime's convention:
            # over it, so they read through a fringe)
            extra["browsOverHair"] = bool(cfg.extra.get("browsOverHair", False))
        if info.get("blush"):
            layers["blush"] = Image.open(info["dir"] / "blush.png")
        report["layered"] = {"ok": True, "problems": [{"level": "info", "code": "auto", "message": n}
                                                      for n in info["notes"]]}
    if cfg.extra.get("voices"):
        # the voices the page offers for this avatar: {label: Piper voice}, the first the default
        extra["voices"] = cfg.extra["voices"]
    manifest = sprites.pack(cfg.name, base, layers, crop=cfg.crop, out_root=out_root, persona=cfg.persona,
                            extra=extra)
    return {"name": cfg.name, "layers": sorted(manifest["layers"]), "roles": report,
            "path": str((out_root / cfg.name).relative_to(ROOT)) if out_root.is_relative_to(ROOT) else str(out_root / cfg.name)}


def no_blink(cfg: AvatarConfig, base: Image.Image, layers: dict[str, Image.Image]) -> list[str]:
    """Expressions the blink frames would damage, so the page doesn't blink during them.

    Blink frames are cut from the neutral face. An expression whose brows or lids
    sit well above the eye where the blink layer paints (angry brows pulled down,
    sad ones tilted, surprised lids) had them chopped by neutral skin mid-blink.
    """
    if "eyes_closed" not in layers:
        return []
    geo = _require_landmarks(cfg)
    b = np.asarray(base, dtype=np.float32)
    blink = np.abs(np.asarray(layers["eyes_closed"].convert("RGB"), dtype=np.float32) - b).max(axis=2) > 20
    k = geo.k
    top = min(geo.lm.eye_left[1], geo.lm.eye_right[1]) - 15 * k
    blink[int(top):] = False
    out = []
    for key, im in layers.items():
        if not key.startswith("expr_"):
            continue
        changed = np.abs(np.asarray(im.convert("RGB"), dtype=np.float32) - b).max(axis=2) > 40
        if (blink & changed).sum() > 450 * k * k:
            out.append(key[5:])
    return sorted(out)


def _grid(items: list[tuple[str, Image.Image]], box, path: Path, tile: int, cols: int = 5) -> None:
    """Labelled grid of the same box cut from each image."""
    rows = (len(items) + cols - 1) // cols
    bw, bh = box[2] - box[0], box[3] - box[1]
    th = int(tile * bh / bw)
    out = Image.new("RGB", (min(cols, len(items)) * tile, rows * (th + 16)), "white")
    d = ImageDraw.Draw(out)
    for i, (label, im) in enumerate(items):
        x, y = (i % cols) * tile, (i // cols) * (th + 16)
        out.paste(im.crop(box).resize((tile, th), Image.LANCZOS), (x, y + 16))
        d.text((x + 3, y + 2), label, fill="black")
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)


def sheet(cfg: AvatarConfig, path: Path, tile: int = 200) -> dict:
    """Contact sheet of every built role's face (composited), for review."""
    geo = _require_landmarks(cfg)
    base = Image.open(base_path(cfg)).convert("RGB")
    box = region_box(geo, "expr", base.size, pad=1.25)
    items = [("base", base)]
    for role_name, spec in cfg.roles.items():
        if not spec.get("file"):
            continue
        res = process(cfg, role_name, spec["file"], nudge=tuple(spec.get("nudge", (0, 0))))
        for k, p in res["layers"].items():
            items.append((k, Image.open(p)))
    _grid(items, box, path, tile)
    return {"sheet": str(path), "tiles": [k for k, _ in items]}


def thumbs(cfg: AvatarConfig, files: list[str], path: Path, tile: int = 180) -> dict:
    """The faces of candidate images, as drawn (not aligned), labelled with their file names."""
    geo = _require_landmarks(cfg)
    base = Image.open(base_path(cfg)).convert("RGB")
    box = region_box(geo, "expr", base.size, pad=1.25)
    items = [("BASE " + cfg.base, base)]
    for f in files:
        src = cfg.file(f)
        if not src.exists():
            raise SystemExit(f"no such file: {f}")
        im = Image.open(src).convert("RGB")
        items.append((f, im if im.size == base.size else im.resize(base.size, Image.LANCZOS)))
    _grid(items, box, path, tile)
    return {"thumbs": str(path), "tiles": [k for k, _ in items]}


def landmark_preview(cfg: AvatarConfig, path: Path) -> dict:
    """The base image with the landmarks and role regions drawn on, to verify them."""
    geo = _require_landmarks(cfg)
    im = Image.open(base_path(cfg)).convert("RGB")
    d = ImageDraw.Draw(im)
    colours = {"mouth": (255, 60, 60), "eyes": (40, 160, 255), "brows": (60, 200, 90)}
    for region, col in colours.items():
        for cx, cy, rx, ry in geo.ellipses(region):
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=col, width=2)
    for x, y in (cfg.landmarks.eye_left, cfg.landmarks.eye_right, cfg.landmarks.mouth):
        d.line([x - 6, y, x + 6, y], fill="black", width=2)
        d.line([x, y - 6, x, y + 6], fill="black", width=2)
    x0, y0, x1, y1 = geo.face_box
    d.rectangle([x0, y0, x1, y1], outline=(255, 200, 0), width=1)
    if cfg.crop:
        d.rectangle(list(cfg.crop), outline=(150, 150, 150), width=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return {"preview": str(path)}
