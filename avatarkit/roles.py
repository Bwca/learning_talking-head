"""The images an avatar is made of.

Each role is one image of the character that differs from the base only in one region.
`region` says which part of the face the role replaces; `prompt` is what an image
generator (or a person) should be asked for; `visemes` lists the speech sounds it is
shown for. The pipeline, the checks, the agent and the docs all read this table.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Role:
    name: str
    region: str            # "mouth", "eyes", "brows" or "expr" (upper face + mouth)
    prompt: str            # what the image should show (generation prompt fragment)
    required: bool = False
    visemes: tuple[str, ...] = field(default_factory=tuple)
    auto: bool = False     # made from the base by the pipeline; an image is optional


ROLES: dict[str, Role] = {r.name: r for r in [
    # Descriptions follow Rhubarb Lip Sync's mouth-shape reference (docs/mouth-shapes.md).
    Role("mouth_B", "mouth", "lips slightly parted, upper and lower teeth together, mouth no wider than "
         "at rest and corners not raised (not a smile), as when saying 'ee' or 's'",
         required=True, visemes=("B",)),
    Role("mouth_C", "mouth", "mouth open, jaw relaxed and dropped a little, as when saying 'eh'",
         required=True, visemes=("C",)),
    Role("mouth_D", "mouth", "mouth wide open, jaw dropped, as when saying 'ah'", required=True, visemes=("D",)),
    Role("mouth_E", "mouth", "slightly rounded mouth, open no more than for 'eh', as when saying 'aw' or 'er'",
         required=True, visemes=("E",)),
    Role("mouth_F", "mouth", "lips puckered forward with a small round opening, narrower than at rest, "
         "as when saying 'oo' or 'w'", required=True, visemes=("F",)),
    Role("mouth_G", "mouth", "upper teeth resting on the lower lip, mouth nearly closed, no lower teeth, "
         "as when saying 'f' or 'v'", visemes=("G",)),
    Role("mouth_H", "mouth", "mouth open a little more than for 'eh', tongue tip raised behind the upper "
         "teeth, as when saying 'l'", visemes=("H",)),
    Role("eyes_closed", "eyes", "eyes fully closed, relaxed", required=True),
    Role("eyes_half", "eyes", "eyes half closed, mid-blink"),
    # the empty eye the irises move in (avatarkit/gaze.py); without it the eyes stay still
    Role("eyes_empty", "eyes", "the same face with plain white eyeballs: no iris, no pupil, no highlights; "
         "eyelids and lashes unchanged"),
    # the same, wide open and squinting: lid frames for emotions, the irises move in them too
    Role("eyes_wide", "eyes", "eyes opened wide, with plain white eyeballs: no iris, no pupil, no highlights; "
         "brows unchanged"),
    Role("eyes_squint", "eyes", "eyes narrowed in a squint, with plain white eyeballs: no iris, no pupil, "
         "no highlights; brows unchanged"),
    # eyes closed in a happy curve (^^): the lids of the laugh recipe
    Role("eyes_smile", "eyes", "eyes closed in a happy upward curve, as when smiling with the eyes"),
    # mood mouths: shown while silent by the expression recipes (speech mouths take over
    # while talking); with these, expressions need no whole-face images
    Role("mouth_smile", "mouth", "a gentle closed-mouth smile, corners of the mouth raised"),
    Role("mouth_laugh", "mouth", "an open, laughing smile, upper teeth showing, corners raised"),
    Role("mouth_frown", "mouth", "mouth closed, corners turned down, as when sad or displeased"),
    Role("mouth_o", "mouth", "a small round open mouth, as when surprised ('oh!'), not puckered"),
    # the base's own brows are moved by the page; an image of raised brows only sets how far
    Role("brows_up", "brows", "eyebrows raised slightly, everything else unchanged", auto=True),
    # the face the moving brows are drawn on (avatarkit/brows.py); without it skin is painted in
    Role("no_brows", "brows", "the same face with no eyebrows: plain skin where the brows were; "
         "hair, eyes and everything else unchanged"),
    Role("expr_smile", "expr", "friendly smile, closed or slightly open mouth, happy eyes"),
    Role("expr_sad", "expr", "sad, sympathetic expression, brows tilted up in the middle"),
    Role("expr_surprised", "expr", "pleasantly surprised, brows raised, small open mouth"),
    Role("expr_thinking", "expr", "thinking, eyes looking up and to the side, lips pressed"),
    Role("expr_angry", "expr", "annoyed, brows lowered, mouth tight"),
]}


def role(name: str) -> Role:
    """Look up a role; unknown expr_<name> roles are allowed (custom expressions)."""
    if name in ROLES:
        return ROLES[name]
    kind = name.split("_", 1)[0]
    if kind == "expr" and "_" in name:
        return Role(name, "expr", f"{name.split('_', 1)[1]} expression")
    if kind in ("mouth", "eyes", "brows") and "_" in name:
        return Role(name, kind, f"{name} (custom {kind} variant)")
    raise KeyError(f"unknown role {name!r}; known: {', '.join(ROLES)} (or expr_<anything>)")
