# Avatar pipeline (`avatarkit`)

`avatarkit` turns a folder of face images into a sprite avatar for the web renderer
(`web/sprites/<name>/`). The images can be generated separately: the hair, earrings and
clothes don't have to match. Only the mouth, eye or expression region of each image is
used, and it is aligned and blended onto one **base** image.

It is a plain command line tool. Every command prints JSON, so people and the
[agent](agent.md) can drive it the same way.

```sh
.venv/bin/python -m avatarkit <command> ...     # from the project root
```

The usual route is to let the [agent](agent.md) run these commands. See
[workflow.md](workflow.md) for the whole process.

## Concepts

**Base.** A neutral face: eyes open, mouth closed, looking at the camera. Every other
image is transplanted onto it, so this is what the avatar's hair, outfit and framing will
look like.

**Landmarks.** The pixel centres of the left eye, the right eye and the mouth on the base.
All regions are derived from them: the scale is the eye distance divided by 115 px.

**Roles.** What each layer is for (shapes as in [mouth-shapes.md](mouth-shapes.md)). `python -m avatarkit roles` prints the catalogue,
with a prompt describing each one.

| role | region | required | used for |
|---|---|---|---|
| `mouth_B` | mouth | yes | slightly open, teeth together, not a smile (s, z, sh, ee) |
| `mouth_C` | mouth | yes | open (eh, uh, short i; also l when no `mouth_H` can be made) |
| `mouth_D` | mouth | yes | wide open (ah) |
| `mouth_E` | mouth | yes | slightly rounded, no more open than C (aw, er, r) |
| `mouth_F` | mouth | yes | puckered, small round opening (oo, oh, w) |
| `eyes_closed` | eyes | yes | blinks |
| `mouth_G` | mouth | no | f/v: upper teeth on the lower lip |
| `mouth_H` | mouth | no | l: open, tongue tip raised behind the upper teeth (made from `mouth_C` when no image is accepted) |
| `eyes_half` | eyes | no | smoother blinks (made from the base and `eyes_closed` when no image is accepted) |
| `eyes_empty` | eyes | no | moving eyes: the face with plain white eyeballs; the base's irises slide inside it (see "Moving eyes") |
| `eyes_wide` | eyes | no | the same, opened wide: the eye frame of the "surprised" recipe, irises moving in it |
| `eyes_squint` | eyes | no | the same, narrowed: the eye frame of the "angry" recipe, irises moving in it |
| `eyes_smile` | eyes | no | eyes closed in a happy curve (^^): the lids of the "laugh" recipe, shown as they are |
| `mouth_smile`, `mouth_laugh`, `mouth_frown`, `mouth_o` | mouth | no | mood mouths, shown while silent by the recipes (smile and embarrassed, laugh, sad and angry, surprised) |
| `brows_up` | brows | automatic | how far the brows rise on questions; the brows themselves are the base's, moved by the page (an image only sets how far) |
| `no_brows` | brows | no | moving brows: the face with no eyebrows, which they're drawn on (without it skin is painted in; see "Moving brows") |
| `expr_<name>` | expr | no | an expression (smile, sad, surprised, thinking, angry, or your own name) |

An `expr_*` image produces two layers: `expr_<name>` (eyes and brows, kept while talking)
and `exprm_<name>` (its mouth, shown only while silent).

**`avatar.json`.** The avatar's configuration, next to the images (an abridged example; the
roles show the kinds of entry):

```json
{
  "name": "female",
  "base": "neutral.jpeg",
  "landmarks": {"eye_left": [312, 322], "eye_right": [444, 320], "mouth": [379, 420]},
  "crop": [99, 60, 659, 732],
  "style": "anime illustration, young woman with short silver-grey bob hair, ...",
  "persona": {"name": "Ada", "lines": ["Hello, I'm Ada. ...", "..."]},
  "roles": {
    "mouth_B": {"file": "mouth_B.jpg"},
    "mouth_D": {"file": "mouth_E.jpg", "note": "swapped: the most open of the set"},
    "mouth_G": {"file": "mouth_G.jpg", "nudge": [0, 1]},
    "expr_scared": {"file": "scared.jpeg", "force": true}
  }
}
```

- `crop`: the part of the image the browser shows, as `x0,y0,x1,y1`.
- `nudge`: a manual shift in pixels, applied after alignment.
- `force`: build the role even though its check fails.
- `persona` (optional): a name and the lines the web page offers as buttons for this
  avatar. `build` copies it into `manifest.json`. Avatars without one get neutral default lines (`DEFAULT_PERSONA` in `web/main.js`) that set off no
  expression. The page picks an expression from keywords in the text
  ("thank you" smiles, "sadly" looks sad, "Oh!" looks surprised, "How dare" looks angry),
  so give each expression the avatar has a line that uses it.
- `voices` (optional): the voices the page offers for this avatar, `{label: Piper
  voice}`, the first the default; with more than one the page shows a Voice picker.
  `ambiguous` has `{"female": "en_US-ljspeech-high", "male": "en_US-norman-medium"}`,
  `bald-dude` `{"male": "en_US-norman-medium"}`. Without it, the server's default voice.
  `setup.sh` downloads every voice an avatar names; `build` copies it into `manifest.json`.

## Workflow

```sh
A=avatars/female                                      # folder with the images
.venv/bin/python -m avatarkit init $A --name female --base neutral.jpeg
.venv/bin/python -m avatarkit landmarks $A --eye-left 312,322 --eye-right 444,320 \
    --mouth 379,420 --preview /tmp/lm.png            # look at /tmp/lm.png
.venv/bin/python -m avatarkit status $A               # assigned / missing / unused images
.venv/bin/python -m avatarkit check $A mouth_D mouth_E.jpg --preview /tmp/c.png
.venv/bin/python -m avatarkit assign $A mouth_D mouth_E.jpg
...                                                   # repeat for each role
.venv/bin/python -m avatarkit build $A                # writes web/sprites/female/
.venv/bin/python -m avatarkit sheet $A /tmp/sheet.png # the picked images' layers, for review
```

Instead of typing coordinates, open **`http://localhost:8000/studio.html`** while the
server runs. Click the two eyes and the mouth on the base (and optionally two corners of
the area to show), check that the drawn regions cover the features, and save. This
writes `landmarks` and `crop` into `avatar.json`. The studio lists every folder in
`avatars/` that has an `avatar.json`, and it can't write anything else.

Without a crop the whole image is shown. After changing landmarks or crop, rebuild and
open `http://localhost:8000/?avatar=female`.

Other commands:

- `skip ROLE --reason TEXT` records that no usable image exists for a role. `status`
  lists it under `skipped` instead of `missing_*`, and `build` ignores it.
- `unassign ROLE` forgets an assignment or a skip.
- `relations [--fix] [--all]` compares the assigned mouths with each other and, with
  `--fix`, swaps mislabelled ones (see "Checks").
- `assign ... --force` builds the role even if its check fails.
- `normalize OUT_DIR` writes, for each file named after a mouth or eye role, a copy that
  is the base with only that region taken from the file, as `OUT_DIR/<role>.png`.
  Everything else (brows, eyes or mouth, nose) is the base's, which removes the stray
  emotion an image editor adds when asked for a mouth. It's the transplant `build` does
  anyway; the copies are for looking at, comparing, or editing further, and build into
  the same layers. Expressions are left out, since they're meant to differ.
- `size` prints the base image's width and height.
- `build --out-root DIR` writes `DIR/<name>/` instead of `web/sprites/<name>/`.
- `thumbs OUT.png FILE...` writes a contact sheet of candidate faces, as drawn, with
  their file names. It's handy for picking candidates by eye, and the agent shows it to
  vision models.

`check --preview` writes three tiles: the base, the candidate after alignment, and the
result. `mask ROLE OUT.png` writes the inpainting mask for a role, for when you'd rather
redraw the region with an image generator than generate whole new images.

### What `build` writes

```
web/sprites/<name>/
  base.png          the base image, cut to avatar.json's crop (if any)
  <layer>.png       one per layer: mouth_B..mouth_H (A and X, the closed mouth, are the
                    base itself), eyes_closed, eyes_half, and per expression
                    expr_<name> (eyes and brows) and exprm_<name> (its mouth); the
                    moving brows brows_bare, brow_l and brow_r; with eyes_empty (and eyes_wide, eyes_squint) also
                    those frames, iris_l, iris_r and a white_<frame> mask for each;
                    eyes_smile and the mood mouths (mouth_smile, mouth_laugh,
                    mouth_frown, mouth_o); a layered set's hair_front and blush
  manifest.json
web/sprites/index.json   the list of sets, which fills the Avatar dropdown
```

`manifest.json` holds `name`, `width` and `height` (of `base.png`), `base`, and `layers`:
for each layer its `file` and its place on the base, `x`, `y`, `w`, `h`, since a layer is
cropped to the area it changes. Also `noBlink` (see below), `gaze` when the eyes move
(`irises`, and `frames`: per eye frame its white `mask` and `range`, how many pixels
the irises may move `left`, `right`, `up` and `down` in it, and in a squint `rest`, how
many pixels lower they sit at rest), `brows` when the brows move (`bare`, `brows`:
each brow's `layer` with its `inner` and `outer` end in `base.png`'s pixels, and `range`:
`up` and `down` in pixels, `tilt` in degrees), `over` (a layered set's layers drawn
over the face: the hair in front), `browsOverHair` (a layered set's brows over that hair,
from `avatar.json`; default false, under it), and, if `avatar.json` has them,
`persona` and `voices`.
Most layers get their transparency from where they differ from the base; the iris, mask,
brow and hair layers bring their own (an iris or a brow at rest *is* the base). Every build replaces the folder's PNGs, so files from roles that were dropped
don't linger. The page loads only these files; the source images in `avatars/` aren't
served to it.

## Layered sets

A set with `"layered": true` in `avatar.json` supplies its moving parts whole instead of
having them cut from one picture: `face` (white eyeballs, no brows), `irises`, `brows`,
optionally `neutral_hair` with `hair_front` and `hair_back`, and `blush`. The list, with
prompts: [layered-avatar.md](layered-avatar.md). Files are found by name (`face.*`,
`irises.*`, ...) or by a `"parts"` entry in `avatar.json`. `avatarkit/layered.py` puts
them together before anything else runs, cached in `.cache/avatars/<name>/layered.<key>/`
(keyed by the part images and `layered.VERSION`):

- **Keying.** A part comes on a flat background: magenta, or whatever the generator
  gave (a cream one came back for the irises, a red-pink one for the blush). The
  background is the border's median colour; alpha rises with the distance from it, and
  on the soft edge the background's share is taken back out of the colour, then what is
  left of its tint (a purple fringe on blond hair). Specks are dropped.
- **Landmarks** are found on the parts when `avatar.json` has none: the eyes are the
  centres of `face`'s white eyeballs, the mouth the centre of what `mouth_D` (else
  `mouth_C`) changes between the eyes' columns. They're saved to `avatar.json`. The one
  manual step of other sets isn't needed.
- **Fitting.** Generators don't keep a part's size or place (irises came 4 to 5 times
  too big, brows 1.7 times too long). Each part is fitted to its blueprint: each iris as
  wide as the blueprint's iris (its outline fit, as `gaze.irises` finds it), centred on
  it, its bottom on the bottom of what shows, its colours moved to the blueprint's;
  each brow into the box of the blueprint's brow; the blush onto the blueprint's
  cheeks (pinker than the forehead), in one flat colour (unmixing its soft edge from a
  red-pink background left a dark rim), softened, at half strength. The hair blueprint is
  laid on the face blueprint through the eyes (scale and shift); `hair_front` was drawn
  on the hair blueprint, so it follows; `hair_back` is fitted to the hair the blueprint
  shows (a search over scale and shift: covering it, not the background). `hair_back`
  is clipped to the blueprint's hair outline and `hair_front`'s (grown, soft: pale
  strand ends fall outside the silhouette): it came out wider, a second outline beside
  the front's. `hair_front` isn't clipped: its curls reach past the blueprint's, and
  cut there they faded out. The ears are found on the bald
  blueprint (the head beside the eyes that a fill from the face's middle doesn't reach,
  closed off by the ear's line); where `hair_front` covers them, the front layer takes
  the hair blueprint's own pixels there, moved to the face's skin tone, soft-edged, from well around the ear up to the
  face's line (the blueprint's ear sits a little off ours): the ear with the strands across it as the blueprint drew it. (The generator asked for only
  the front hair drew it over the ears.) Below the eyes, `hair_front` is taken off the
  face (inside its line work, and the line itself): the hair blueprint's face is
  narrower, so front hair drawn beside its jaw lay over the face's cheeks and hid the
  jaw line. The limit: hair the blueprint hangs over the cheeks goes too.
- **The face put together**: `face` with the irises at rest inside its whites and the
  brows: the image every role image is aligned to and transplanted into (without hair:
  generated images are bald, and hair would throw off the alignment). The built base
  adds `hair_back` behind the head; every layer gets it where it didn't change
  anything. `hair_front` is a layer over the face (`over`). The brows go under it unless
  `avatar.json` has `"browsOverHair": true` (the page's `?browhair=over|under` overrides
  this, to compare). With the hair its own layer, nothing needs them over it; only
  anime's convention does: a brow raised under a fringe hides behind it, as `ambiguous`'s
  outer ends do in "surprised".
- **The rest is the ordinary build**: `face.jpg` as `eyes_empty`, the eye frames, the
  blink frames, the mouths. The moving irises are the supplied ones, the moving brows
  the supplied ones over the face without them.

The build reports what it fitted under `layered` (scales, what was left out).

## How a candidate is processed

1. **Align.** Search over scale (0.90–1.12) and shift (±24 px) for the best match of edge
   maps inside the face box. The role's own region is ignored, because it is supposed to
   differ. A sub-pixel search refines the result.
   A mouth is then centred sideways on the base's (`mouth_offset`), and kept at its own
   distance below the nose (`nose_offset`, `imaging.nose_offset`): the strip between
   the eyes and the mouth is matched up and down, and when the image has the nose 4 k
   or more higher or lower than the base, the mouth moves by as much. A generator can
   redraw the middle of the face shorter while the eyes and jaw still line up;
   `ambiguous`'s second `mouth_D` had its nose 46 px higher, and without this its open
   mouth sat right under the base's nose. Expression mouths don't move: their upper
   face, nose included, comes from the same image.
2. **Transplant.** Cut the role's region (ellipses around the landmarks) out of the aligned
   image. Only pixels that really changed are kept, then the mask is median-filtered,
   grown and feathered. This avoids grey halos. Mouth regions get two more rules:
   - The lips and the shadow under the lower lip are always replaced in full. Blending
     them by "how much changed" left the base's lip shadow half visible under an open
     mouth, like a second shadow.
   - Beside the mouth, a thin band along the base's lip line is replaced too, but only
     on pixels where that line actually is (where the base is darker than the variant).
     Otherwise the base's closed line showed as short dashes at the corners of an open
     mouth. The band used to be a solid ellipse; on the `female` set, whose variants
     have slightly darker skin than the base, it showed as a grey stripe across the cheeks.
   - Nothing above a line just under the nostrils is taken. The grown edge of the mask
     used to reach the nose, and a variant's slightly shifted nostrils showed as a
     second pair while that mouth was on screen.
   Blink layers (`eyes_closed`, `eyes_half`) stop just under the base's brows. The cut
   follows the bottom of the brow column by column (`brow_guard`), because brow shading
   and the top lashes can be only ~6 px apart. Otherwise brows drawn a little differently
   in the blink image (thinner, grey instead of brown, in the `female` set) swapped in
   with every blink.
   Expression layers (`expr_*`, the upper face) do the opposite: over the brows of both
   images, grown by 3 k, the image is taken whole (`brow_zone`). The zone also takes in
   the base's dark pixels within 8 k of the brows wherever the image changed them. This
   catches thin outer tips drawn low, which the brow finder misses. Before, the feathered
   mask covered the base's brows with an alpha of only 0.86–0.97, and the region ellipses
   missed the outer ends of wide brows. So the old brows showed faintly beside the
   expression's own: doubled brows on both sets.
3. **Match colours.** Shift the patch's colours towards the base's skin colour. The
   shift is the median difference over pixels that are skin in both images, in and
   around the region. A plain mean over a ring took in hair and overstated it by up to 10
   levels, which left a pale streak where the base's brow had been.
4. **Centre mouths.** Shift the mouth horizontally so the centre of its line work sits on
   the base mouth. Separately generated mouths often drift by a few pixels, which looks
   like the mouth jumping during speech.
5. **Diff and pack.** `build` diffs each composited layer against the base and writes it as
   a feathered RGBA PNG, cropped to the changed area, plus `manifest.json`. Isolated
   changed pixels (JPEG speckle) are dropped, but thin lines are kept, and every changed
   pixel is fully opaque: with a plain median filter and blur, the painted-out ends of the
   `female` base's wide lip line showed through a small round mouth as faint whiskers.

`build` also lists in the manifest, as `noBlink`, the expressions the blink frames
would damage: those whose brows or lids reach into the area just above the eyes where the
blink layer paints (angry, sad and surprised in the `female` set). The page doesn't blink
during those.

### Normalising to the base

The aim is a pipeline that needs no adjusting afterwards, so each role may only change
its own part of the face, and everything else always comes from the base:

| role | may change | kept from the base |
|---|---|---|
| mouths | lips, teeth, jaw opening | nose (nose guard), eyes, brows |
| blinks | lids, lashes | brows (cut per column under them) |
| moving brows | the skin where the brows were (`no_brows`'s, or painted) | the brows themselves (completed across hair) and the hair |
| `mouth_H` without an image | inside of C's opening | everything else, as C |
| `mouth_F` with teeth showing | the teeth, painted dark | everything else, as drawn |
| `eyes_half` without an image | the upper lid's line work, lowered | everything else, as the base |
| `eyes_empty`, `eyes_wide`, `eyes_squint` | lids, lashes, the whites (taken whole) | brows, including the image's own |
| irises (with those frames) | nothing is copied | cut from the base |
| expressions | brows (taken whole over both images' brows), eyes, mouth | everything outside those regions |

**Moving brows** (`avatarkit/brows.py`). The page draws, over the base, the face without
brows (`brows_bare`) and the base's two brows (`brow_l`, `brow_r`), raised and turned by
code. This replaced a whole "raised brows" frame, which could only be on or off.

The brows are drawn **over the hair**, as anime does so expressions read in every pose
(in a layered set, whose hair is its own layer, under it unless it asks; see "Layered sets").
At first the hair was redrawn on top, keeping the base exactly as drawn; but the part of
a brow under a strand was never drawn, so a moved brow showed a gap where the strand had
crossed it. Now each brow is completed across the strands (`bridge`), and at rest the
`female` set's left brow sits on top of the strand that crossed it.

- **Finding the brows.** `find_brows` locates them: dark-by-colour shapes above each eye
  (brow shading can be as bright as skin, but not the same colour), dropping shapes that
  come down from above (hair, whose colour is learnt from the top of the search box) or
  reach the lashes; a brow joined to hair is found by mirroring the other one across the
  face. `brow_mask` adds thin dark tips just past their ends, which the search box misses
  (bald-dude's outer ends, drawn low): they stayed behind as specks when the brow moved.
- **The face without brows** comes from a `no_brows` image when the set has one: its
  brow area, aligned and colour-matched, is taken whole over the base's brows (grown by
  3 k), except where hair is. Without one, `fill_brows` paints skin in, interpolating each
  column between the skin above and below the brow, and the hair is kept. Where a strand
  crosses a brow, painted skin can't know what's under the strand, so the build warns
  (`hair`) that a `no_brows` image gives a clean result.
- **The hair** (where a brow is bridged, and what the face without brows keeps) is learnt
  from the top of the area above each brow (only hair can be there
  that isn't skin, as on `female`'s fringe): pixels of that colour, or of its saturation
  and no lighter, connected to that top band, plus the strands' dark outlines beside them
  (not the brow). Only above the lashes, since the eye's whites can be as grey. A bald
  face has none.
- **The brows** are what the base has and the bare face doesn't, near the brows, without
  the hair over them, then bridged across it. In each column the brow is its main run of
  pixels; a column is clean when no hair touches that run. Between clean columns, the
  run's top and bottom edges are interpolated and its colour carried at the same depth
  from both sides. An end hidden under hair isn't extended, since the brow may end there.
  Each brow comes with its inner and outer end: the page turns it about the outer end.
- **The range.** Up is the lift measured on a `brows_up` image (the assigned one, or one
  named `brows_up.*`) when it shows a plausible raise (2–14 k), otherwise 6 k. Down is
  0.6 of that (a third barely showed in the angry recipe), and the turn is up to 15°. The `female` set's `brows_up.jpg` lowers the
  brows by 11 px, so it gets the default, with a note saying so.

The page raises the brows on questions (now and then one more than the other), a little
with loudness, and hides them while an image expression shows, since it brings its own.

**`mouth_H` is made from C when there's no image for it.** Image editors asked for an "l"
draw the tongue sticking out, and generators change the style. So `raise_tongue` takes
the built `mouth_C` layer and paints a raised tongue tip inside its opening, in the
colour of its own tongue, from the top of the opening down. The tip is about 60% of the
opening wide. The lips, teeth and line work stay exactly as in C. The opening is found
against the skin around the mouth:

- the cavity is the largest area clearly darker than the skin;
- tongue pixels are redder than the skin and lie within the cavity's span in their
  column, i.e. above the inner lower-lip line.

Red lips without such a line are therefore never painted. If no tongue shows, a default
deep pink is used. If C has no opening, nothing is made, and `l` uses C. The build report
gives `mouth_H` an `auto` note saying which happened. On `female`, the result is hard to
tell from a tip painted by hand.

**`eyes_half` is made when there's no image for it.** `half_close_eyes` fits the base's
upper lid line (a parabola through the first very dark pixel of each column, ignoring
points off it, such as a pupil touching the lid). It then moves the lid's line work down to
half the eye's height: the lid line, the lashes above it, and the flicks past the corners,
with their soft edges. Behind the lowered lid, the `eyes_closed` layer's lid skin shows,
faded in from above so its edge doesn't show. The strip that moves stops under the brows.

**Moving eyes** (`avatarkit/gaze.py`), with an `eyes_empty` image. The page draws the
empty eye over the base's and the irises on top, shifted by the gaze, through a mask of
the empty eye's whites, so they slide under the lids rather than over them. The shift is
in whole source pixels: moved by fractions of one, the iris's sharp rim blurred in and
out and it seemed to change size.

- **The empty eye** is the role's transplant with two changes: inside the aligned image's
  whites, its pixels are taken whole (the transplant takes only strong changes, which
  left a pale ring of the old iris), and over the base's eyes and their line work
  (`eye_ink`: the base's partly covered upper lashes showed as faint arcs above a
  squint's lowered lids). The image's own brows are left out (an angry
  squint's brows sit lower than where the base's are guarded). The lid line and lashes,
  within 16 k above the frame's whites, are never taken for brows: a wide-open eye's
  lashes reach into the brow finder's box, and its lid line was erased with them.
  Eye frames aren't cut under the base's brows either, as blinks are: a wide-open lid
  can reach higher.
- **Blink and smiling-eye frames** (`eyes_closed`, `eyes_half`, `eyes_smile`: every
  other eye role) are taken whole over the base's eye line work too (`lid_frame`), with
  a lower bar for what counts as line work (18 from the skin's colour, not 40) and up to
  38 k above the eye: the faint crease and lower lashes of the open eye stayed under
  closed lids, as a doubled crease and a ghost of the lashes (`ambiguous`'s large eyes
  have their outer crease above the usual box).
- **The irises are cut from the base.** Under the lid line (its lower edge fitted as one
  curve, so a dark band at the top of the iris isn't taken for it) and inside the eye's
  outline, the white is the unsaturated part and the iris the coloured one. An ellipse is
  fitted to the iris, which brings its outline and highlights along: first from the
  colour's widest rows plus 2 k for the outline, then refined to where the drawn outline
  meets the white (rays inwards from the white to the first pixel that isn't; the
  height held to the width in the first fit's ratio, since the lid hides the top, and
  outliers dropped). The first fit alone was a few pixels too wide where the outline
  was drawn thicker, and the filled-out iris showed that outline as a dark arc inside
  a flattened oval. Its top, hidden under the lid, reaches 3 k past the lid line. Wide-open
  eyes show the whole iris, and what the base shows of its upper half isn't usable
  either: the lid casts a shadow over it whose edge, an arc following the lid, reads as
  a line once the lid is raised, and the lid's line and reddish shading reach into it.
  So the upper half is drawn anew: per column (smoothed sideways), a gradient from the
  iris's colour just under the middle up to its own top colour, darkened (anime irises
  are darkest at the top), with the base's highlights and pupil put back with a pixel of
  their own anti-aliasing. The lower half is the base's, minus the eye's white where the
  drawing is narrower than the ellipse and any reddish strokes, filled from the clean
  iris around them. The outline is drawn round it all in the dark shade it has where it
  shows, its inner edge anti-aliased, and the seam at the middle is blurred. The whole
  ellipse is the layer; its rim is soft over a pixel. No separate iris image is needed:
  one drawn apart never matched the base's style.
- **The masks** the irises are drawn through are each frame's whites, grown (up to 2 k)
  over the pale anti-aliased pixels between them and the lid's line, not over the line.
  Faded there, the iris was half transparent over the eye's grey edge: a pale line
  between the iris and the lid.
- **The range** comes from the white beside the irises: 0.65 of the roomier eye's, so an
  iris close to an inner corner slides partly under it. It's measured across the middle
  of the iris's height, or, for a squint whose slit sits lower (white in fewer than half
  of those rows), on the rows of the iris's height that have white. Up is a fifth of the iris's
  height; down stays small (5 %), since it would show the made-up top.
- **Resting lower in a squint** (`gaze.rest`). Where a frame's upper lid comes down past
  the iris's centre (the squint of "angry"), the irises at rest drop so their centre, the
  pupil, sits in the middle of the slit (`rest` in the frame's entry); else only the
  iris's bottom edge showed under the lid and the eyes looked blank. The lower lid hides
  the rest. `ambiguous`'s squint: 41 px.
- **Other eye frames.** `eyes_wide` and `eyes_squint` are made the same way, each with
  its own white mask and range, so the irises move inside wide-open or narrowed eyes
  too. The page shows one frame at a time: the empty eye, or the frame of the recipe
  showing (see "Expression recipes").
- The build's `gaze` entry gets an `auto` note with the ranges; `female` has 6.3 px left,
  3.7 px right, 5.2 px up in `eyes_empty`, and 10.5 / 9.9 / 5.2 px in `eyes_wide`.
  Without an eye frame, or if no iris is found, the eyes stay still.

Making `eyes_empty` in a first, automatic version (painting the iris out with the
white's colour, row by row) left stripes and stark patches; a real empty eye is what
makes it clean.

**Expression recipes** (on the page, `RECIPES` in `web/sprite-renderer.js`): expressions
made from the moving parts, an eye frame, a brow pose and a gaze:

| recipe | eye frame | brows | gaze |
|---|---|---|---|
| surprised | `eyes_wide` | raised | — |
| sad | — | a little up, inner ends up | — |
| angry | `eyes_squint` | down, inner ends down | — |
| thinking | — | a little up, the right one more | up and to the side |

A recipe is offered when the set has its parts. One with an eye frame replaces the
expression image's eyes and brows, which would freeze the eyes; the image's mouth
still shows while the avatar is silent. Brows alone looked much weaker than a drawn
expression (`female`'s sad), so a recipe without an eye frame is used only where there's
no image. `?faces=images` shows the images anyway, for comparison. On `female` today:
surprised and angry are recipes; sad and thinking are the images.

**Eye expressions** are recipes of the irises alone (`eyes` in a recipe), offered on any
set with moving eyes (`eyes_empty`). Each eye can move on its own, and the irises can
shrink:

| recipe | the irises | brows | auto mode, on |
|---|---|---|---|
| eyeroll | up to one side, over the top, down the other (1.1 s), then a little up; no blinks while it plays | up, one side more | ugh, seriously, whatever, yeah right |
| crosseyed | each toward the nose, by a fifth of the iris's width; 75 % size | up, inner ends up | derp, cross-eyed, my brain hurts |
| dazed | apart, drifting slowly; 80 % size | inner ends up | dizzy, dazed, my head is spinning |
| shifty | quick looks to one side and the other, held a moment each | down, inner ends down | act natural, nobody saw, nothing to see, I didn't do it |
| sideeye | hard to one side, kept there | one raised, inner ends down | suspicious, uh-huh, sure you did, if you say so |
| stare | straight ahead, 72 % size, no blinks | up | oh no, I can't even, speechless |

- They own the gaze: the idle glances fade out under them. A path's clock starts when
  the expression reaches half its weight, and the eye motion is at full strength from
  there (expressions fade in over about a second, which made a roll start feeble).
- They reach past the usual range, up to 1.6 times it, into the corners and upward:
  the iris slides under the lids. Not downward, which would show the made-up top of an
  iris cut from the base. The usual range (`ambiguous`: about 8 px sideways for irises
  about 98 px wide) barely showed crossed eyes; crossing is measured in the iris's width.
- The eye rules come after the others in auto mode: "Ugh, this is unacceptable!" is
  angry.

**Idle eye gestures** (`web/avatar.js`). Between the small saccades, while the avatar is
silent with no expression, every 7 to 16 s the eyes do something on purpose: a glance
aside, a look around (one side, the other, back), a look up as if thinking, or a glance
down. Each is a few timed holds; the saccades wait while one plays.

`female`'s first `eyes_squint.jpg` had lowered grey brows drawn right onto the lids,
below where the brow finder looks, so angry showed two pairs of brows. Painting them out
left blocks and faint lashes of the base, and a squint made by lowering the empty eye's
lid (as for `eyes_half`) read as sleepy, not angry. A squint drawn with **no brows** at
all solved it: above its lids there's only skin, and the moving brows are drawn on top.
That image is a regenerated picture (no fringe, smaller head), but around the eyes it
aligns like the other edits (error 218).

**Brows drawn low** (bald-dude's reach 20 k above the eye) used to be missed:
`find_brows` threw out any shape touching the bottom of its search box, as lashes. Now a
shape rising well above the bottom (12 k or more) counts as a brow, and is followed below
the box by its strongly dark pixels, not the lighter lid shading under it. `brow_guard`
also keeps every row the brows are found in, so blink frames don't notch them.

**What was ignored is reported** as `info` (never a warning, so it doesn't affect which
image is picked): a blink image whose brows differ from the base ("kept from the base"),
a mouth image whose eyes or brows differ ("only the mouth is used"). The measure is
`locked_change`, the share of those pixels that differ by more than 40 levels.

Results are cached in `.cache/avatars/<name>/`, keyed by the image contents, landmarks,
role and nudge, so re-checking and rebuilding are fast. Changing a threshold doesn't
invalidate the cache: verdicts are recomputed from the stored metrics.

## Checks

`check` returns `{ok, problems: [{level, code, message}], metrics}`. An **error** means the
layer would look broken; a **warn** means it's usable but worth a look. The limits are
in `avatarkit/checks.py`; alignment, tone and leak limits are for 768–1024 px images.

Nothing in the mouth checks is tuned to one set of drawings. Mouth openness (the share of
the mouth region that isn't skin) depends on the art style: one set's closed mouth
measures 0.07, thick dark lips 0.23. So a mouth is measured by its `open_delta`, the
opening beyond the avatar's own closed mouth. Per image, only gross misses are errors (a
"wide open" D barely open, a puckered F wide open). Whether the shapes are right is
judged by comparing the set's mouths with each other (`relations`), which holds in any
style:

| relation | catches |
|---|---|
| D is the most open mouth | D and E (or C) swapped |
| B, F and G are less open than C, E and H | a lips-apart shape drawn wide open |
| F is the narrowest of the open mouths, and narrower than at rest | an "oo" that isn't puckered |
| G is no more open than B | an f/v mouth drawn open |
| E is no wider than C | an "aw" without its corners drawn in |
| E is no more open than C | an "aw" drawn as big as "ah" (Rhubarb: E is "not open wider than C") |
| H is at least as open as C (less 0.02) | an "l" drawn nearly closed |

These are warnings, naming both mouths, since either may be the wrong one. All but "E no
more open than C" have the code `shape` and can point at swapped files. That one has the
code `proportion`: a too-open E isn't a C, so it never drives a swap. Both sets made so far
get it: `female`'s E measures 0.31 against C's 0.21, and bald-dude's original E 0.38
against 0.16. `check` compares
a candidate with the mouths already assigned, and `build` reports them for the whole set.
In the `female` set they flagged the editor's swapped D and E (0.37 vs 0.31).

`relations CONFIG` lists the warnings for the assigned mouths. With `--fix` it also swaps
images between mouth roles while that removes warnings, as long as both images still pass
in their new roles; it only moves assignments the agent made, unless `--all`. The agent
runs it after filling roles (see [agent.md](agent.md)).

Teeth count as open too. On pale skin (the `female` set) teeth are close to the skin
colour, so a smile with teeth measured as closed and `mouth_B`/`mouth_G` were rejected
with "mouth looks closed". Those two roles now skip that error when they show teeth.
Likewise `mouth_F` when it is much narrower than the closed mouth (under 0.7 of its
width): `ambiguous`'s closed mouth is a long line, which covers as much of the mouth
region as its F's small round opening (0.097 against 0.092), so a clear pucker was
rejected as closed.

| code | catches | metric |
|---|---|---|
| `scale` | face drawn at a very different size (alignment hit the search limit) | `scale_at_limit` |
| `alignment` | different head pose or proportions; ghosting | `align_error` (error above 1150, warn above 1000) |
| `no_change` | the image shows the base again | `change_ratio` (below 0.04) |
| `tone` | different skin tone or lighting | `tone_shift` (warn above 18, error above 28) |
| `leak` | hands or hair over the face, a different pose | `leak` (warn above 0.45, error above 0.65) |
| `mouth_offset` | mouth drawn off-centre (corrected automatically) | `mouth_offset_px` |
| `nose_offset` | the face drawn shorter or longer from the eyes to the nose; the mouth moved to keep its distance below the nose (corrected automatically) | `nose_offset_px` |
| `content` | the image doesn't show what the role says | see below |
| `teeth` | teeth in an F mouth that couldn't be painted over | `teeth_share`, see below |
| `shape` | the set's mouths compare wrongly (may be swapped files) | relations, above |
| `proportion` | E more open than C (not a swap sign) | relations, above |
| `locked` (info) | what was ignored outside the role's region | `locked_change` |
| `auto` (info) | what the pipeline made or painted itself | — |
| `hair` (warn) | hair crosses the brows and there's no `no_brows`: painted skin under it shows when they move | the build's `brows` entry |

The **content** checks are colour heuristics, not image understanding:

- `eye_open_ratio`: how much eye white and iris is visible, relative to the base.
  Iris colour is green to blue, plus the base's own iris hue (saturated pixels round the
  eyes' centres): brown irises weren't counted, so `ambiguous`'s base looked barely
  open and its blink frames were rejected as open.
  `eyes_closed` must be below 0.25. `eyes_half` must be at most 0.88 (warn above 0.7).
- `iris_left`: for the eye frames, how much of the base's iris colour is still there,
  where its iris is (lid shading and lashes don't match it). Above 0.3 is an error (the
  eyes still show irises). `female`'s frames: 0.00–0.05; the base itself: 1.0.
- `open_area`: an eye frame's opening (its whites) over the base's (whites and iris).
  `eyes_wide` must be at least 1.15; `eyes_squint` between 0.25 and 0.85 (narrower, but
  not closed). `female`'s: empty 1.12, wide 1.49, squint 0.68.
- `brows_left`: for `no_brows`, how much brow the brow finder still sees in the image,
  as a share of the base's. Above 0.3 is an error (the brows are still there).
  `female`'s: 0.0; the base itself: 1.0.
- `mouth_open`: the share of the mouth region that isn't skin; checks use `open_delta`,
  its difference from the base. `OPEN_DELTA` holds the gross limits: for example a
  `mouth_D` opening less than 0.15 is an error, and so is a `mouth_F` opening more than 0.25.
- `mouth_w_ratio`: width of the mouth's line work relative to the base, used by the
  relations above.
- `teeth`: bright, unsaturated pixels in the mouth. `mouth_B` and `mouth_G` warn when
  there are none.
- `teeth_share`: the share of the mouth's inside (dark opening, teeth, tongue, lips) that is
  teeth. Rhubarb's F is puckered lips round a dark opening, so above 0.10 on `mouth_F`
  the teeth are painted over (`hide_teeth`): bright patches enclosed by the opening's dark
  outline get a dark, reddish mouth interior made from the outline's own colour, darkest
  at the top. Shine on the lips isn't enclosed, so it stays. The report says so with an
  `info` note. Only when nothing can be painted does it warn (code `teeth`). bald-dude's
  first F, with a tooth in the opening, measured 0.14–0.16; `female`'s, without, 0.05.

On the elf set (removed on 2026-12-23, in git history), the checks of the time passed every
good image and rejected these:

- the two images with hands over the face (`tone`, `leak`)
- the oversized "scared" face (`scale`)
- the neutral image offered as `mouth_D` (`no_change`, `content`)
- `mouth_D.jpeg` offered as `eyes_closed` (`content`)
- `mouth_B.jpeg` offered as `mouth_D` (`content`)
- `mouth_D.jpeg` offered as `mouth_F` (`content`)

They are measurements, not image understanding. A vision model in the agent is the second
opinion for anything subtler: a wrong expression, artefacts, another art style.

## Older scripts

- `scripts/align_set.py` and `scripts/make_sprites.py` (for pixel-identical inpainted
  variants) were replaced by `avatarkit` and removed; they're in git history.
  `avatarkit` handles such sets too: their alignment comes out as no shift.
