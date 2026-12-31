"""Turn transplant metrics into a verdict with human-readable problems.

Anything "error" means the layer would look broken; "warn" means it is usable but worth
a look; "info" says what was ignored (it never affects which image is picked). Alignment, tone and leak limits are for 768-1024 px images. Mouth shapes are
judged against the avatar's own closed mouth and the set's other mouths (`relations`).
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

# Content expectations per role, from features():
#   eye_open_ratio: eye white + iris visible, relative to the base
#   mouth_open:     share of the mouth region that isn't skin
# Mouths are judged against the avatar's own closed mouth (thick or dark lips count as
# "not skin": a closed mouth measures 0.07 on one set, 0.23 on another), so only
# `open_delta`, the opening beyond the base, is used. Per image, only gross misses are
# errors; how the mouths of a set should compare with each other (D the most open, F the
# narrowest...) is checked across the set, in `relations`, not against numbers taken
# from one set of drawings.
OPEN_DELTA = {             # role: (error below, error above), in open_delta
    "mouth_B": (None, 0.30),
    "mouth_C": (0.05, None),
    "mouth_D": (0.15, None),
    "mouth_E": (0.05, None),
    "mouth_F": (None, 0.25),
    "mouth_G": (None, 0.30),
    "mouth_H": (0.05, None),
}
NEEDS_TEETH = {"mouth_B", "mouth_G"}
F_PUCKER_W = 0.7          # mouth_F narrower than this share of the closed mouth: a pucker, not closed
F_TEETH_WARN = 0.10        # share of mouth_F's opening that is teeth (0.05 drawn without, 0.16 with)
IRIS_LEFT_MAX = 0.3     # eye frames (eyes_empty, eyes_wide, eyes_squint): iris colour left
WIDE_OPEN_MIN = 1.15    # eyes_wide: eye opening over the base's
SQUINT_OPEN = (0.25, 0.85)   # eyes_squint: narrower than the base, still open
BROWS_LEFT_MAX = 0.3    # no_brows: brow left in it, as a share of the base's brows
OPEN_TOL = 0.02            # openness differences below this count as equal
WIDTH_TOL = 0.03

# Look-alikes per shape in the reference: lips apart (B, F, G) and open (C, D, E, H).
LIPS_APART = ("mouth_B", "mouth_F", "mouth_G")
OPEN_MOUTHS = ("mouth_C", "mouth_D", "mouth_E", "mouth_H")


def open_delta(metrics: dict) -> float:
    """How much more open than the avatar's own closed mouth."""
    return round(metrics["mouth_open"] - metrics.get("mouth_open_base", 0.0), 3)


def relations(mouths: dict[str, dict]) -> dict[str, list[dict]]:
    """How the mouths of one set compare with each other, from the reference shapes.

    `mouths` maps role -> metrics for the mouths assigned (or being tried). Returns
    role -> warnings; each warning names the other role, so either may be the wrong
    one. Holds for any art style: nothing here depends on the size of the numbers.
    """
    o = {r: open_delta(m) for r, m in mouths.items() if "mouth_open" in m}
    w = {r: m["mouth_w_ratio"] for r, m in mouths.items() if "mouth_w_ratio" in m}
    out: dict[str, list[dict]] = {r: [] for r in mouths}

    def warn(roles, msg):
        for r in roles:
            out[r].append({"level": "warn", "code": "shape", "message": msg})

    if "mouth_D" in o:
        for r in o:
            if r != "mouth_D" and o[r] > o["mouth_D"] + OPEN_TOL:
                warn((r, "mouth_D"), f"{r} is more open than mouth_D ({o[r]:.2f} vs {o['mouth_D']:.2f}); "
                                     "D should be the biggest mouth (swapped files?)")
    for a in LIPS_APART:
        for b in OPEN_MOUTHS:
            if a in o and b in o and b != "mouth_D" and o[a] > o[b] + OPEN_TOL:
                warn((a, b), f"{a} is more open than {b} ({o[a]:.2f} vs {o[b]:.2f}); "
                             f"{a} should be the smaller opening")
    if "mouth_F" in w:
        for b in OPEN_MOUTHS:
            if b in w and w["mouth_F"] > w[b] + WIDTH_TOL:
                warn(("mouth_F", b), f"mouth_F is wider than {b} (x{w['mouth_F']:.2f} vs x{w[b]:.2f} of the base); "
                                     "F should be the narrowest, puckered")
    if "mouth_G" in o and "mouth_B" in o and o["mouth_G"] > o["mouth_B"] + OPEN_TOL:
        warn(("mouth_G", "mouth_B"), f"mouth_G is more open than mouth_B ({o['mouth_G']:.2f} vs {o['mouth_B']:.2f}); "
                                     "G should be nearly closed")
    if "mouth_E" in w and "mouth_C" in w and w["mouth_E"] > w["mouth_C"] + WIDTH_TOL:
        warn(("mouth_E", "mouth_C"), f"mouth_E is wider than mouth_C (x{w['mouth_E']:.2f} vs x{w['mouth_C']:.2f}); "
                                     "E should have its corners drawn in")
    if "mouth_E" in o and "mouth_C" in o and o["mouth_E"] > o["mouth_C"] + OPEN_TOL:
        # not a sign of swapped files (a rounded E isn't a C), so it doesn't drive swaps
        for r in ("mouth_E", "mouth_C"):
            out[r].append({"level": "warn", "code": "proportion",
                           "message": f"mouth_E is more open than mouth_C ({o['mouth_E']:.2f} vs {o['mouth_C']:.2f}); "
                                      "E should be slightly rounded and open no more than C"})
    if "mouth_H" in o and "mouth_C" in o and o["mouth_H"] < o["mouth_C"] - OPEN_TOL:
        warn(("mouth_H", "mouth_C"), f"mouth_H is less open than mouth_C ({o['mouth_H']:.2f} vs {o['mouth_C']:.2f}); "
                                     "H should be open a little more than C")
    return out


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
    if region == "mouth" and metrics.get("nose_offset_px"):
        add("warn", "nose_offset", f"face drawn {abs(metrics['nose_offset_px'])}px "
                                   f"{'longer' if metrics['nose_offset_px'] > 0 else 'shorter'} from eyes to nose; "
                                   "the mouth moved to keep its distance below the nose (auto-corrected)")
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
    iris = metrics.get("iris_left")
    if iris is not None and iris > IRIS_LEFT_MAX:
        add("error", "content", f"the eyes still show their irises ({iris:.0%} of the base's iris colour); "
                                f"{role_name} needs plain white eyeballs")
    opening = metrics.get("open_area")
    if opening is not None and role_name == "eyes_wide" and opening < WIDE_OPEN_MIN:
        add("error", "content", f"the eyes aren't wider than the base's (opening {opening:.0%} of it)")
    if opening is not None and role_name == "eyes_squint" and not SQUINT_OPEN[0] <= opening <= SQUINT_OPEN[1]:
        shown = "closed" if opening < SQUINT_OPEN[0] else "not narrower than the base's"
        add("error", "content", f"the eyes are {shown} (opening {opening:.0%} of the base's); a squint narrows them")
    left = metrics.get("brows_left")
    if role_name == "no_brows" and left is not None and left > BROWS_LEFT_MAX:
        add("error", "content", f"the brows are still there ({left:.0%} of the base's); no_brows needs "
                                "plain skin where the brows were")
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
    if raw_mo is not None and role_name in OPEN_DELTA:
        d = open_delta(metrics)
        lo, hi = OPEN_DELTA[role_name]
        if lo is not None and d < lo:
            add("error", "content", f"mouth is not open enough for {role_name} "
                                    f"(opening {d:.2f} beyond the closed mouth)")
        if hi is not None and d > hi:
            add("error", "content", f"mouth is too open for {role_name} (opening {d:.2f} beyond the closed mouth)")
        shows_teeth = role_name in NEEDS_TEETH and metrics.get("teeth", 0) >= 0.015
        # a pucker much narrower than the closed mouth isn't the closed mouth, even when
        # it covers as much (a long closed line counts as much as a small round opening)
        pucker = role_name == "mouth_F" and metrics.get("mouth_w_ratio", 1) < F_PUCKER_W
        if d < 0.015 and not shows_teeth and not pucker:
            # (f/v is nearly closed by design; its teeth are what set it apart)
            add("error", "content", "mouth looks closed, like the base")
        if role_name in NEEDS_TEETH and metrics.get("teeth", 1) < 0.015:
            add("warn", "content", "no teeth visible")
        if role_name == "mouth_F" and metrics.get("teeth_hidden"):
            add("info", "auto", "teeth in the opening painted over with a dark mouth interior "
                                "(F, oo/w, shows none)")
        elif role_name == "mouth_F" and metrics.get("teeth_share", 0) > F_TEETH_WARN:
            add("warn", "teeth", f"teeth show in the opening ({metrics['teeth_share']:.0%} of it); "
                                 "F (oo, w) is puckered lips round a dark opening, no teeth")
        if role_name == "mouth_F" and metrics.get("mouth_w_ratio", 0) >= 1.0:
            add("warn", "shape", f"mouth_F isn't narrower than the closed mouth "
                                 f"(x{metrics['mouth_w_ratio']:.2f}); it should be puckered")

    # informational: what was ignored because the role may not change it
    lc = metrics.get("locked_change")
    if lc is not None and region == "eyes" and lc > 0.15:
        add("info", "locked", f"the brows differ from the base ({lc:.0%} of them); they're kept from the base")
    elif lc is not None and region == "mouth" and lc > 0.05:
        add("info", "locked", f"the eyes or brows differ from the base ({lc:.0%}); only the mouth is used")

    ok = not any(p["level"] == "error" for p in problems)
    return {"ok": ok, "problems": problems}
