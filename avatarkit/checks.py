"""Turn transplant metrics into a verdict with human-readable problems.

Thresholds were tuned on the elf set (separately generated 768px images). Anything
"error" means the layer would look broken; "warn" means it is usable but worth a look.
"""

from __future__ import annotations

# limits, on 768px source images with ~115px between the eyes
ALIGN_ERROR_FAIL = 1150.0
ALIGN_ERROR_WARN = 1000.0
CHANGE_RATIO_MIN = 0.04       # below this the region looks like the base
MOUTH_OFFSET_WARN = 6.0       # px, before auto-centring
TONE_SHIFT_WARN = 18.0        # max channel difference of the skin around the region
TONE_SHIFT_FAIL = 28.0
LEAK_WARN = 0.45              # share of the face outside the regions that changed
LEAK_FAIL = 0.65              # e.g. hands or hair in front of the face, different pose

# Content expectations per role, from features(). They are heuristics tuned on one
# anime set: clear misses are errors, borderline values only warnings.
#   eye_open_ratio: eye white + iris visible, relative to the base
#   mouth_open:     share of the mouth region that isn't skin (base is ~0.07)
# Openness is compared relative to the avatar's own base: thick or dark lips count as
# "not skin", so a closed mouth measures 0.07 on the elf but 0.23 on bald-dude. The
# ranges below are for a base of REFERENCE_BASE_OPEN; other avatars are shifted.
REFERENCE_BASE_OPEN = 0.07
MOUTH_OPEN = {             # role: (error below, warn below, warn above, error above)
    "mouth_B": (None, 0.09, 0.30, 0.40),
    "mouth_C": (0.12, 0.15, 0.40, 0.50),
    "mouth_D": (0.25, 0.35, None, None),
    "mouth_E": (0.15, 0.20, 0.50, None),
    "mouth_F": (None, None, 0.20, 0.28),
    "mouth_G": (None, 0.09, 0.30, 0.40),
    "mouth_H": (0.15, 0.20, 0.55, None),
}
NEEDS_TEETH = {"mouth_B", "mouth_G"}

# Typical (mouth_open, mouth_w_ratio, teeth) of each mouth shape, measured on the elf set.
# A candidate whose measurements are closer to another shape gets a "shape" warning,
# e.g. a round "oh" offered as the half-open "eh". B and G look alike, so they count as one.
MOUTH_SHAPES = {
    "mouth_B": (0.135, 1.28, 0.045),
    "mouth_C": (0.22, 1.00, 0.02),
    "mouth_D": (0.54, 1.10, 0.10),
    "mouth_E": (0.33, 0.93, 0.03),
    "mouth_F": (0.10, 1.02, 0.0),
    "mouth_G": (0.125, 1.30, 0.05),
    "mouth_H": (0.30, 1.02, 0.02),     # estimate (no measured set yet): between C and D
}
SHAPE_SCALE = (0.08, 0.15, 0.04)   # how much each measure may differ before it counts
SHAPE_FAMILY = {"mouth_G": "mouth_B", "mouth_H": "mouth_C"}   # look-alikes count as one


def relative_open(metrics: dict) -> float:
    """Mouth openness moved onto the elf's scale, so one set of ranges fits every avatar."""
    base = metrics.get("mouth_open_base")
    shift = (base - REFERENCE_BASE_OPEN) if base is not None and base > REFERENCE_BASE_OPEN else 0.0
    return round(metrics["mouth_open"] - shift, 3)


def closest_mouth(metrics: dict) -> tuple[str, dict[str, float]]:
    """The mouth shape whose typical measurements are nearest, and the distance to each."""
    v = (relative_open(metrics), metrics.get("mouth_w_ratio", 1.0), metrics.get("teeth", 0.0))
    dist = {r: round(sum(((a - b) / sc) ** 2 for a, b, sc in zip(v, p, SHAPE_SCALE)) ** 0.5, 2)
            for r, p in MOUTH_SHAPES.items()}
    return min(dist, key=dist.get), dist


def evaluate(role_name: str, region: str, metrics: dict) -> dict:
    problems: list[dict] = []

    def add(level: str, code: str, msg: str) -> None:
        problems.append({"level": level, "code": code, "message": msg})

    if metrics["scale_at_limit"]:
        add("error", "scale", "the face is drawn at a very different size than the base, so it can't be aligned "
                              "reliably; use an image with the same framing")
    if metrics["align_error"] > ALIGN_ERROR_FAIL:
        add("error", "alignment", f"faces don't line up (error {metrics['align_error']:.0f} > {ALIGN_ERROR_FAIL:.0f}); "
                                  "head pose or proportions differ from the base")
    elif metrics["align_error"] > ALIGN_ERROR_WARN:
        add("warn", "alignment", f"alignment is loose (error {metrics['align_error']:.0f}); check for ghosting")
    if metrics["change_ratio"] < CHANGE_RATIO_MIN:
        add("error", "no_change", f"the {region} region barely differs from the base "
                                  f"({metrics['change_ratio']:.0%} changed); it doesn't show '{role_name}'")
    if region == "mouth" and abs(metrics["mouth_offset_px"]) > MOUTH_OFFSET_WARN:
        add("warn", "mouth_offset", f"mouth drawn {metrics['mouth_offset_px']:+.0f}px off-centre (auto-corrected)")
    if TONE_SHIFT_FAIL >= metrics["tone_shift"] > TONE_SHIFT_WARN:
        add("warn", "tone", f"skin tone differs from the base by {metrics['tone_shift']:.0f} levels; "
                            "a visible patch is possible")
    if LEAK_FAIL >= metrics["leak"] > LEAK_WARN:
        add("warn", "leak", f"{metrics['leak']:.0%} of the rest of the face changed too "
                            "(different drawing or lighting); only the region is used")
    if metrics["tone_shift"] > TONE_SHIFT_FAIL:
        add("error", "tone", f"skin tone or lighting is very different ({metrics['tone_shift']:.0f} levels); "
                             "the patch would be visible")
    if metrics["leak"] > LEAK_FAIL:
        add("error", "leak", f"{metrics['leak']:.0%} of the rest of the face differs: something covers the "
                             "face (hands, hair) or the pose is different")

    # content: does the image show what the role says?
    eyes = metrics.get("eye_open_ratio")
    if eyes is not None:
        if role_name == "eyes_closed" and eyes > 0.25:
            add("error", "content", f"eyes don't look closed (eye whites/iris at {eyes:.0%} of the base)")
        elif role_name == "eyes_half":
            if eyes > 0.88:
                add("error", "content", f"eyes look open, not half closed ({eyes:.0%} of the base)")
            elif eyes > 0.7:
                add("warn", "content", f"eyes are only slightly closed ({eyes:.0%} of the base)")
            elif eyes < 0.12:
                add("warn", "content", "eyes look fully closed rather than half closed")
        elif region in ("mouth", "upper", "expr") and eyes < 0.5:
            add("warn", "content", f"eyes look partly closed ({eyes:.0%} of the base); the face may blink oddly")
    raw_mo = metrics.get("mouth_open")
    if raw_mo is not None and role_name in MOUTH_OPEN:
        mo = relative_open(metrics)
        err_lo, warn_lo, warn_hi, err_hi = MOUTH_OPEN[role_name]
        if err_lo is not None and mo < err_lo:
            add("error", "content", f"mouth is not open enough for {role_name} (openness {mo:.2f})")
        elif warn_lo is not None and mo < warn_lo:
            add("warn", "content", f"mouth is less open than expected for {role_name} (openness {mo:.2f})")
        if err_hi is not None and mo > err_hi:
            add("error", "content", f"mouth is too open for {role_name} (openness {mo:.2f})")
        elif warn_hi is not None and mo > warn_hi:
            add("warn", "content", f"mouth is more open than expected for {role_name} (openness {mo:.2f})")
        shows_teeth = role_name in NEEDS_TEETH and metrics.get("teeth", 0) >= 0.015
        if raw_mo < metrics.get("mouth_open_base", 0) + 0.015 and not shows_teeth:
            # (f/v is nearly closed by design; its teeth are what set it apart)
            add("error", "content", "mouth looks closed, like the base")
        if role_name in NEEDS_TEETH and metrics.get("teeth", 1) < 0.015:
            add("warn", "content", "no teeth visible")
        if role_name in MOUTH_SHAPES and "mouth_w_ratio" in metrics:
            best, dist = closest_mouth(metrics)
            if SHAPE_FAMILY.get(best, best) != SHAPE_FAMILY.get(role_name, role_name) and dist[best] < dist[role_name] - 0.3:
                add("warn", "shape", f"the mouth looks more like {best} than {role_name} "
                                     f"(openness {mo:.2f}, width x{metrics['mouth_w_ratio']:.2f} of the base)")

    ok = not any(p["level"] == "error" for p in problems)
    return {"ok": ok, "problems": problems}
