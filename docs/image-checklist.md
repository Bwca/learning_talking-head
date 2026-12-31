# Images for a new avatar: the checklist

Everything a new sprite avatar needs from an image generator, and how to make it
easy for the pipeline. The mouth shapes follow the reference in
[mouth-shapes.md](mouth-shapes.md), after Rhubarb Lip Sync's
[illustrated chart](https://github.com/DanielSWolf/rhubarb-lip-sync#mouth-shapes).

A layered set (parts supplied whole: irises, brows, a face without them) is an
experiment with its own list and prompts: [layered-avatar.md](layered-avatar.md).

## Rules for every image

The pipeline aligns each image to the base and copies only the mouth, the eyes or the
brows. What it needs:

- **Same framing.** The head is straight and facing the viewer, the same size and at
  the same place in every image. Alignment copes with about ±10 % size and ±24 px shift,
  but **not with tilt or turning**: an elf's `scared.jpeg` failed for its scale.
- **Nothing in front of the face.** No hands, hair, props or text near the mouth or
  eyes: the elf images with hands on the face failed the colour and leak checks.
- **Same lighting and colours.** Skin tone is matched automatically, but only for small
  differences.
- **Only the named part changes.** A mouth image keeps neutral eyes and brows, and an
  eye image keeps a neutral, closed mouth. Hair, clothes and earrings may differ
  between images: they're never copied.
- **Square, 768–1024 px**, PNG (or a high-quality JPEG). Images of another size than the
  base are scaled to it (bald-dude's base is 768 px, its variants 992 px), so the same
  framing matters more than the same size.
- **Best: edit the base rather than generate from scratch.** If your tool can inpaint
  or "vary region", repaint only the mouth (or eyes) of the base image. Everything else
  then matches exactly.

## Using an image editor (what the `female` set taught)

The `female` set was made by editing one generated base in an online AI image editor, one
instruction per image. It is the most consistent set so far: every mouth passed on the
first build (the "E no more open than C" check, added later, flags its E). What to watch for:

- **The editor redraws whatever it touches.** Asked to close the eyes, it also redrew
  the brows (thinner, grey instead of brown, a few pixels lower), and it leaves faint
  traces of what it erased. The page swaps layers, so the upper face is where this
  shows: brows that change with every blink. Say what must stay: *"close the eyes,
  keep the eyebrows exactly as they are"*.
- **Check that the edit did what was asked.** Its `brows_up` lowered the brows (the
  pipeline then uses a default raise), and its `mouth_D` / `mouth_E` came out the wrong way
  round (D must be the biggest mouth); the agent now swaps such files itself. Look at the
  contact sheet (`avatarkit sheet`) and the page's Mouth test anyway.
- **Some shapes it can't do.** For L (`mouth_H`) every try stuck the tongue out. Leave it
  out: the pipeline makes it from `mouth_C` by raising the tongue tip inside its opening.
- The instructions that worked for the mouths, B to G: *small smile with teeth* · *little
  open, jaw lowered a little* · *open, jaw dropped a little* · *open, jaw dropped a little,
  corners drawn in* · *lips forward, small round opening* · *upper teeth resting on the
  lower lip, mouth nearly closed*. B came out as a small smile; that reads fine in speech.

t, d, n, k, g and h have no shape of their own: they take the shape of the vowel next to
them (see [mouth-shapes.md](mouth-shapes.md)).

## Name the files after the role

With names like `mouth_B.png`, the agent finds them without guessing (any image
extension; spaces are fine but underscores are safer).

## The images

### Required: 7 images

| file | what it shows | for the sounds |
|---|---|---|
| `neutral.png` | **The base.** Neutral face, eyes open looking at the viewer, mouth closed and relaxed. Shapes A (m, b, p) and X (silence) use this mouth. | m b p, silence |
| `mouth_B.png` | Lips slightly parted, **upper and lower teeth together**. The mouth is **no wider than at rest and the corners are not raised: not a smile.** | s z sh zh th y, "ee" (cheese) |
| `mouth_C.png` | Mouth open, jaw relaxed and dropped a little. Upper teeth may show a little. | "eh" (bed), "a" (cat), "uh" (cup), "i" (sit) |
| `mouth_D.png` | **Wide** open, jaw dropped, tongue low. The biggest mouth of the set. | "ah" (father) |
| `mouth_E.png` | Slightly rounded, corners drawn in a little, **opening no bigger than C**. | "aw" (law), "er" (bird), r |
| `mouth_F.png` | Lips **puckered forward** with a **small, dark round opening**, narrower than at rest, **no teeth** (teeth in the opening are painted over). | "oo" (food), "oh" (go), w |
| `eyes_closed.png` | Eyes fully closed and relaxed (as in a blink), mouth as in the base. | blinking |

### Recommended: 1 image, and 2 the pipeline can make

| file | what it shows | for |
|---|---|---|
| `mouth_G.png` | **Upper teeth resting on the lower lip**, lower lip tucked under them slightly, mouth nearly closed, no lower teeth. | f, v |
| `eyes_half.png` | Eyes half closed. | smoother blinks (without it, made from the base and `eyes_closed`) |
| `mouth_H.png` | Mouth open a little more than C, **tongue tip raised** behind the upper teeth. | l (without it, made from `mouth_C`) |

### Optional

| file | what it shows | used for |
|---|---|---|
| `eyes_empty.png` | **Plain white eyeballs**: no iris, no pupil, no highlights. Eyelids and lashes unchanged. Easiest as an edit of the base: paint the irises white in GIMP or Krita, or mask them in an image editor with "plain white eyeballs, no iris or pupil, eyelids and lashes unchanged". | **moving eyes**: the irises are cut from the base and slide inside it. Without it the eyes stay still. |
| `eyes_wide.png` | Like `eyes_empty`, but the eyes **opened wide**. Brows unchanged. | the "surprised" recipe: wide eyes with moving irises. |
| `eyes_squint.png` | Like `eyes_empty`, but the eyes **narrowed**. Best with **no brows** at all (start from `no_brows`): editors tend to draw lowered brows onto the lids, and those can't be told from lid shading (`female`'s first was skipped for it). | the "angry" recipe: narrowed eyes with moving irises (they rest lower in it, the pupils in the slit). |
| `eyes_smile.png` | Eyes **closed in a happy upward curve** (^^), no brows. | the "laugh" recipe |
| `mouth_smile.png`, `mouth_laugh.png`, `mouth_frown.png`, `mouth_o.png` | Mood mouths: a closed smile, an open laughing smile with upper teeth, corners turned down, a small round "oh". Only the mouth changes; keep the nose where it is. | shown while silent by the recipes (smile, laugh, sad and angry, surprised), so expressions need no whole-face image |
| `no_brows.png` | **No eyebrows**: plain skin where the brows were; hair, eyes and everything else unchanged. Easiest as an edit of the base (mask the brows: "no eyebrows, plain skin"). Worth it when hair crosses the brows: without it skin is painted in, and that can't know what's under a strand. | **moving brows**: the base's brows are drawn on it, raised and turned by the page. |
| `brows_up.png` | Not needed: the page moves the base's own brows. An image of brows **raised** only sets how far. | questions |
| `expr_smile.png` | Friendly smile, closed or slightly open mouth, happy eyes. | "thank you", "welcome"... |
| `expr_sad.png` | Sad, sympathetic: brows tilted up in the middle. | "sadly", "sorry"... |
| `expr_surprised.png` | Pleasantly surprised: brows raised, small open mouth. | "Oh!", "impressive"... |
| `expr_angry.png` | Annoyed: brows lowered, mouth tight. | "How dare", "Enough!" |
| `expr_thinking.png` | Thinking: eyes looking up and to the side, lips pressed. | (not triggered automatically yet) |

An expression image changes eyes, brows and mouth together. Its eyes and brows stay
while the avatar talks, and its mouth shows while it is silent. Any `expr_<name>.png`
works.

The mouth images can also be generated from the base, so they match it exactly
everywhere except the mouth: see "Generating missing images" in [agent.md](agent.md).

## Prompts

Use one style prompt for every image and add the line for the image. Example, for an
editing (inpainting) tool working on the base:

> *[style]*, same character, same pose, same framing, front view, plain light
> background. Only the mouth changes: lips slightly parted, upper and lower teeth
> together, mouth no wider than at rest, corners not raised, not smiling.

Put the target **shape** in the prompt, never the sound in quotes: image models draw
quoted words as text (a test image came out with "oh." written in the mouth).
Negative prompt, if the tool has one: *smile, grin, hands, text, tilted head*.

## Then

The full runbook is [workflow.md](workflow.md). In short:

```sh
mkdir -p avatars/mychar && cp ~/Downloads/*.png avatars/mychar/
.venv/bin/python -m avatarkit init avatars/mychar --name mychar --base neutral.png
# open http://localhost:8000/studio.html, pick mychar, click the eyes, the mouth and
# the crop corners, save
node agent/bin/avatar-agent.js avatars/mychar     # checks every image, picks, builds
# open http://localhost:8000/?avatar=mychar and use the Mouth test
```

Add `"persona": {"name": ..., "lines": [...]}` to `avatars/mychar/avatar.json` for its own
lines (see [avatar-pipeline.md](avatar-pipeline.md)). Missing mouths can be generated
instead (see [agent.md](agent.md), "Generating missing images").
