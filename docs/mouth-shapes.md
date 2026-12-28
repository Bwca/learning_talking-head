# Mouth shapes: reference and how the avatars compare

The nine shapes (A–H, X) are the ones used by
[Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync#mouth-shapes), which
follow Preston Blair's classic animation mouth chart. Rhubarb's README shows a drawing
of each shape; use it as the picture reference. The descriptions below paraphrase it.

| shape | should look like | sounds | test words |
|---|---|---|---|
| A | closed, lips pressed together slightly | p, b, m | **m**um |
| B | **slightly** open, teeth **clenched**: not a smile | s, z, sh, zh, th, y, "ee" (Rhubarb: also k, t...) | ch**ee**se, **s**ee |
| C | open | "eh" (men), "ae" (bat), "uh", short "i" | b**e**d, c**a**t |
| D | wide open | "ah" (father) | f**a**ther |
| E | slightly rounded, **no wider open than C** | "aw" (off, law), "er" (bird), r | l**aw**, b**ir**d |
| F | puckered lips, small round opening | "oo" (you), "oh" (show, go), w | f**oo**d, g**o**, **w**e |
| G | upper teeth resting on the lower lip | f, v | **f**ive |
| H | tongue raised behind the upper teeth; open at least like C, less than D | long l | **l**ove |
| X | idle: lips closed and relaxed | silence | |

Where this project differs from Rhubarb, on purpose:

- **Consonants made with the tongue or throat** (t, d, n, k, g, h) borrow the shape of
  the neighbouring vowel instead of always using B (`server/visemes.py`). With a wide B
  image, B on every consonant made the avatar look like it was grinning. With a B drawn
  as the reference describes, going back to B for these would also be fine.
- **H** has its own optional role, `mouth_H`. Without an image, the build makes it from C with the
  tongue tip raised; if that isn't possible, H uses C, which the reference allows as a size.

## Checking an avatar

Open the page's **Mouth test**, click a sound, and compare the held mouth with the
reference description shown above the list (and Rhubarb's drawing of that shape).

## `female`, compared with the reference (December 2026)

Made by editing one base in an image editor (see [image-checklist.md](image-checklist.md)).

| shape | `female` |
|---|---|
| A, X | ✓ base mouth |
| B | ~ a small smile with teeth, as asked; wider than the reference but reads fine in speech |
| C | ✓ |
| D | ✓ (`mouth_E.jpg`: the editor's D and E came out the wrong way round) |
| E | ~ rounded and smaller than D, but more open than C (0.31 vs 0.21) |
| F | ✓ small round opening |
| G | ✓ upper teeth on the lower lip |
| H | ✓ made by the pipeline from `mouth_C`, tongue tip raised |

The set check compares the mouths of a set with each other (D the most open, F the
narrowest...), so it doesn't depend on any one set: see
[avatar-pipeline.md](avatar-pipeline.md), "Checks". It caught the editor's swapped D and E,
and gives one warning: E is more open than C.

## `bald-dude`, compared with the reference (December 2026)

The second set of that name, made on 2026-12-24 by editing one base. Its mouth and eye
images are normalized copies (the base with only that region from the edited image); the
originals are in `avatars/bald-dude/originals/`.

| shape | `bald-dude` |
|---|---|
| A, X | ✓ base mouth |
| B | ✗ a slight grin: corners raised (to be redone) |
| C | ✓ upper teeth and tongue |
| D | ✓ the most open |
| E | ✗ more open than C (0.35 vs 0.15; to be redone) |
| F | ✓ puckered; the editor drew a tooth in the opening, which the pipeline painted dark |
| G | ~ upper teeth only, as it should, but the lower lip isn't pressed up into them |
| H | ✓ made by the pipeline from `mouth_C` (default tongue colour: C shows no tongue) |

The set check gives the same single warning as for `female`: E is more open than C.

## The elves, compared with the reference (December 2026)

These sets were removed on 2026-12-23; the comparison is kept for the record.

| shape | `elf` (hand-made images) | `elf-gen` (generated mouths) |
|---|---|---|
| A, X | ✓ base mouth | ✓ base mouth |
| B | ✗ teeth fine, but wide: reads as a smile | ✗ wider still, a grin |
| C | ✓ | ✓ |
| D | ✓ | ✓ |
| E | ✗ big round "O!", more open than C | ~ about as open as C, OK |
| F | ~ closed pout, no opening | ~ closed pout, no opening |
| G | ✗ a grin with teeth, like B | ✓ upper teeth on the lower lip |
| H (= C) | ✓ | ✓ |

The shape check of the time compared each mouth with typical values measured on the
hand-made elf set, so it accepted that set's wide B and G and its open E. It was
replaced by comparisons within each set.
