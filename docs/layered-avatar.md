# A layered avatar (experiment)

The current sets start from one picture. The build cuts the moving parts out of it:
the irises from the base, the brows from the base, eye frames as edits of it. Whatever
the base hides (the top of an iris under the lid, the skin under a brow) has to be made
up, and that shows, mostly in wide-open eyes.

A layered set supplies those parts whole, as 2D rigs do: the iris drawn in full, the
eye's white painted in full, the brows alone. Nothing hidden has to be invented. This
page lists the images such a set needs and how to make them. The plan is to build one
layered avatar beside `female` and `bald-dude` and compare the two approaches.

## What moves, and why these parts

The widely used reference for what a 2D face rig moves is Live2D's standard parameter
list ([standard parameters](https://docs.live2d.com/en/cubism-editor-manual/standard-parameter-list/)).
Other VTuber tools reuse its names. Inochi2D, the FOSS (BSD-2) rigging framework, has no
published standard list yet. How it maps onto this project:

| Standard movement | Here |
|---|---|
| Eye open/close per eye (0 closed, 1 open, over 1 wide) | blink frames `eyes_half`, `eyes_closed`; frames `eyes_wide`, `eyes_squint` |
| Eye "smile" per eye (^^) | frame `eyes_smile` (optional) |
| Eyeball X, Y (gaze) | the irises, slid inside the eye's white |
| Brow up/down, angle, left/right | the brows, moved by the page |
| Brow shape (bending it) | not done (needs mesh warping) |
| Mouth open, mouth form | whole mouth images per sound (visemes), plus expressions |
| Cheek (blush), eyeball scale | not done |
| Head angle X/Y/Z, body, breathing | head tilt and bob only; turning needs mesh warping |
| Hair sway (front, side, back) | not done; needs the hair split into bangs, sides and back |

Rigging guides split the eyes into sclera, iris, pupil, highlights, lids and lashes,
and paint the whole sclera in advance, since it shows when the iris moves
([layering the character](https://community.live2d.com/discussion/comment/731),
[layer splitting](https://lobehub.com/blog/live2d-layer-splitter-agent)). Highlights
often get their own layer, so they can move less than the iris (reflected light).
Mouths there are split into lips, teeth and the inside to be warped; swapping whole
mouths per sound needs no warping and loses nothing for lip-sync.

## The images

Every file is a PNG on the same canvas as `neutral.png`, with the character in exactly
the same place: a part sits where it belongs on the face. "Transparent" means a real
alpha channel. A checkerboard painted into the picture is not transparency. Where a
tool can't make one, use a flat magenta background (`#FF00FF`), which clashes with
neither a green iris nor white highlights; the build will key it out (the layered
mode is still to be built).

**Make `neutral.png` first, and every other image as an edit of it** (an image-edit
model, or by hand in GIMP or Krita), so the style stays the same. A part generated on
its own never matched (the `female` set's separately drawn eyeballs had another green,
another pupil and another iris pattern).

The prompts are for an image-edit model given `neutral.png` (rows 2 to 17). Row 1 is
for generating the base; put your character's description in place of `<character>`.
Each edit prompt ends with what must stay unchanged: edit models drift otherwise.

| # | File | Need | Background | Prompt |
|---|---|---|---|---|
| 1 | `neutral.png` | required | normal | `<character>`, anime style, clean line art, head and shoulders, front view, looking straight at the viewer, neutral expression, mouth closed, eyes open, even soft lighting, plain light background |
| 2 | `face.png` | required | normal | the same face with plain white eyeballs, no iris, no pupil, no highlights, and no eyebrows, plain skin where the brows were; eyelids, lashes, hair and everything else unchanged |
| 3 | `irises.png` | required | transparent | only the two irises, each drawn whole as a full oval, nothing hidden by the eyelids, with pupils and the darker top, in the same place and size; everything else removed, flat magenta background |
| 4 | `brows.png` | required | transparent | only the two eyebrows, in the same place, shape and size, the parts under the hair drawn in; everything else removed, flat magenta background |
| 5 | `eyes_half.png` | required | normal | eyes half closed, mid-blink; everything else unchanged |
| 6 | `eyes_closed.png` | required | normal | eyes fully closed, relaxed; everything else unchanged |
| 7 | `mouth_B.png` | required | normal | lips slightly parted, upper and lower teeth together, mouth no wider than at rest and corners not raised (not a smile), as when saying 'ee' or 's'; everything else unchanged |
| 8 | `mouth_C.png` | required | normal | mouth open, jaw relaxed and dropped a little, as when saying 'eh'; everything else unchanged |
| 9 | `mouth_D.png` | required | normal | mouth wide open, jaw dropped, as when saying 'ah'; everything else unchanged |
| 10 | `mouth_E.png` | required | normal | slightly rounded mouth, open no more than for 'eh', as when saying 'aw' or 'er'; everything else unchanged |
| 11 | `mouth_F.png` | required | normal | lips puckered forward with a small dark round opening, narrower than at rest, no teeth, as when saying 'oo' or 'w'; everything else unchanged |
| 12 | `mouth_G.png` | optional | normal | upper teeth resting on the lower lip, mouth nearly closed, no lower teeth, as when saying 'f' or 'v'; everything else unchanged |
| 13 | `mouth_H.png` | optional | normal | mouth open a little more than for 'eh', tongue tip raised behind the upper teeth, as when saying 'l'; everything else unchanged |
| 14 | `eyes_wide.png` | optional | normal | edit `face.png`: eyes opened wide, plain white eyeballs, no iris, no pupil, no highlights, no eyebrows; everything else unchanged |
| 15 | `eyes_squint.png` | optional | normal | edit `face.png`: eyes narrowed in a squint, plain white eyeballs, no iris, no pupil, no highlights, no eyebrows; everything else unchanged |
| 16 | `eyes_smile.png` | optional | normal | edit `face.png`: eyes closed in a happy upward curve, as when smiling with the eyes, no eyebrows; everything else unchanged |
| 17 | `highlights.png` | optional | transparent | only the white highlights of the eyes, in the same place and size; everything else removed, flat magenta background (`irises.png` is then made without them) |

### Expressions from parts

A layered set needs no whole-face expression images (`expr_*`): an expression is a
recipe of parts, an eye frame, a brow pose, a gaze, and a mood mouth shown while
silent (speech mouths take over while talking). The mood mouths, and a blush, are the
only extra images:

| # | File | Need | Background | Prompt |
|---|---|---|---|---|
| 18 | `mouth_smile.png` | recommended | normal | a gentle closed-mouth smile, corners of the mouth raised; everything else unchanged |
| 19 | `mouth_laugh.png` | optional | normal | an open, laughing smile, upper teeth showing, corners raised; everything else unchanged |
| 20 | `mouth_frown.png` | recommended | normal | mouth closed, corners turned down, as when sad or displeased; everything else unchanged |
| 21 | `mouth_o.png` | optional | normal | a small round open mouth, as when surprised ("oh!"), not puckered; everything else unchanged |
| 22 | `blush.png` | optional | transparent | only the blush on both cheeks, soft pink, in the same place; everything else removed, flat magenta background |

How the recipes would use them:

| Expression | Eyes | Brows | Mouth (silent) | Other |
|---|---|---|---|---|
| smile | open (or `eyes_smile`) | slightly up | `mouth_smile` | |
| laugh | `eyes_smile` | up | `mouth_laugh` | blush |
| sad | open | inner ends up | `mouth_frown` | |
| angry | `eyes_squint` | down, inner ends down | `mouth_frown` | |
| surprised | `eyes_wide` | up | `mouth_o` | |
| thinking | open, looking up and aside | one up | closed | |
| embarrassed | open, looking down | inner ends up | `mouth_smile` | blush |

### Hair

The bald images above stay as they are: hair comes as its own layers, laid over and
under the bald face. A set can then swap hairstyles without redoing anything else.
`neutral_hair.png` is the hair's blueprint, as `neutral.png` is the face's: where the
layers go, and what the assembled head is checked against.

Draw order, back to front: `hair_back`, the face and eyes, `hair_front`, the brows (over
the hair, as anime draws them).

| # | File | Need | Background | Prompt |
|---|---|---|---|---|
| 23 | `neutral_hair.png` | required for hair | normal | edit `neutral.png`: the same character with `<hairstyle>`; face, eyes, brows and everything else unchanged |
| 24 | `hair_front.png` | required for hair | transparent | edit `neutral_hair.png`: only the hair in front of the face and head (bangs, side locks), in the same place; everything else removed, flat magenta background |
| 25 | `hair_back.png` | required for hair | transparent | edit `neutral_hair.png`: only the hair behind the head, drawn whole, including the part the head covers; everything else removed, flat magenta background |
| 26 | `hair_shadow.png` | optional | transparent | edit `neutral_hair.png`: only the soft shadow the bangs cast on the forehead, in the same place; everything else removed, flat magenta background |
| 27 | `hair_side_l.png`, `hair_side_r.png` | later | transparent | as row 24, one side lock each, for swaying them separately |

Notes on hair:

- Brows go over the hair; the eyes go under it. Bangs that cover part of an eye then
  hide the iris too, without any extra mask.
- Row 25's hidden part (behind the head) only shows when the hair moves against the
  head (sway, turns). For a still back it can be left as it comes.
- Hair over the eyes or brows is where checks matter: `hair_front` laid over the bald
  face should match `neutral_hair`.

Notes:

- Rows 2 and 14 to 16 have **no brows** on purpose. The brows come from `brows.png`
  and are drawn over the face (and over the hair, as anime does). Edit models asked for
  lowered lids tend to draw lowered brows onto them, which can't be told apart from lid
  shading. Starting the frames from `face.png` avoids that.
- Rows 3 and 4 are the hardest for an edit model. Check them first, before making the
  rest. If a model won't isolate the parts, they can be made by hand from row 1: copy
  the irises onto their own layer and paint in the hidden top, then the same for the
  brows.
- The mouth prompts are based on the role prompts the agent uses (`python -m avatarkit
  roles`), with the notes from [image-checklist.md](image-checklist.md) (F: dark
  opening, no teeth), so a layered set's mouths are checked the same way as any
  other set's.
