# From images to a talking avatar: the whole process

This is the runbook. It needs this repository, a terminal and a browser, and nothing else:
no Claude, no cloud service, no AI model. The decisions are made by the project's own
agent (`agent/`). Its default `rules` provider is plain code: it runs the checks and
applies fixed rules. A local vision model (Qwen2.5-VL made the elf set's decisions) and
an image generator (FLUX.1-schnell generated `elf-gen`'s mouths) plug into the same agent;
see [system.md, "Where AI is used"](system.md#6-where-ai-is-used).

Tested end to end, last on 2026-12-27: starting from the `female` set's original images (no
`avatar.json`, no `l` mouth image), following these steps exactly, it finished with a
complete avatar of 20 layers and nothing adjusted by hand, in 2.5 minutes on 8 CPU cores.
`avatars/bald-dude` was built by following it, by hand, on 2026-12-24.

The other documents go deeper:
[image-checklist.md](image-checklist.md) (what images to make),
[avatar-pipeline.md](avatar-pipeline.md) (how images become layers, every check),
[agent.md](agent.md) (the agent, providers, image generation),
[mouth-shapes.md](mouth-shapes.md) (what each mouth shape is for).
The slide guide at `/guide/` shows earlier runs, which still had manual steps.

## 0. Once per machine

```sh
scripts/setup.sh                      # Python venv, packages, Piper voices
node --version                        # the agent needs Node.js 22 or newer
HOST=0.0.0.0 scripts/run.sh           # server on port 8000; leave it running
```

Plain `scripts/run.sh` listens on 127.0.0.1 only. Use Chrome or Chromium.

## 1. Make the images

Follow [image-checklist.md](image-checklist.md). In short:

- one **base**: neutral face, eyes open, mouth closed, front view, plain background;
- **required**: mouths B, C, D, E, F (`ee`, `eh`, `ah`, `aw`, `oo`) and eyes closed;
- **recommended**: mouth G (`f`/`v`);
- **optional**: eyes half closed, mouth H (`l`), a raised-brows image, expressions
  (`expr_<word>`), `eyes_empty` (plain white eyeballs) for moving eyes, `eyes_wide`,
  `eyes_squint` and `eyes_smile` (the same, wide open, narrowed, closed in a smile) and
  the mood mouths (`mouth_smile`, `mouth_laugh`, `mouth_frown`, `mouth_o`) for
  expressions made from the moving parts, and `no_brows` (no eyebrows) for the moving
  brows when hair crosses them. Without them, the build makes half-closed eyes, the `l`
  mouth and the moving brows from the set's other images.

A **layered** set (irises, brows, hair and blush as separate images, fitted to a
blueprint; no landmark clicks) has its own list and prompts:
[layered-avatar.md](layered-avatar.md).

Best results come from editing the base (inpainting only the mouth or the eyes) rather than
generating each image separately. Separate images work too; the pipeline aligns each one
to the base and copies only the region that matters.

**Name each file after its role** (`mouth_D.jpg`, `eyes_closed.png`, `expr_smile.webp`).
The agent checks files named after a role first. It still checks the measurements, so a
mislabelled file is caught (see step 5). Files with other names are checked as possible
mouths and eye states. They are never used as expressions, and they aren't used for a role another file
is named after.

## 2. Put them in a folder

```sh
mkdir -p avatars/mychar
cp ~/Downloads/mychar/* avatars/mychar/
```

The folder name is the avatar's name. Use lowercase letters, digits and dashes.

## 3. Describe the folder

```sh
.venv/bin/python -m avatarkit init avatars/mychar --name mychar --base neutral.png
```

This writes `avatars/mychar/avatar.json`. `--base` is the base image's file name.

## 4. Mark the eyes and the mouth

Open `http://localhost:8000/studio.html`, pick `mychar`, then click:

1. the centre of the eye on the left of the image;
2. the centre of the other eye;
3. the centre of the mouth;
4. optionally, the top-left and bottom-right corners of the area to show (the crop).
   Without them, the whole image is shown.

Check that the drawn regions cover the features, then save.

Without a browser, use the command line instead and look at the preview:

```sh
.venv/bin/python -m avatarkit landmarks avatars/mychar \
    --eye-left 312,322 --eye-right 444,320 --mouth 379,420 --preview /tmp/lm.png
```

This is the only step that needs a person. Everything after it is automatic.

Optionally, look at the images with only the mouth or eyes changed:

```sh
.venv/bin/python -m avatarkit normalize avatars/mychar /tmp/mychar-normalized
```

Each mouth and eye image is written as the base with only that region taken from it. That
makes a wrong mouth easy to spot without the stray brows or expressions an editor adds.
The build does the same transplant by itself, so this step changes nothing in the result.
To keep the normalized copies as the set's images, move the originals into a subfolder
(subfolders are ignored) and copy the normalized ones in. `avatars/bald-dude` is set up
this way.

## 5. Run the agent

```sh
node agent/bin/avatar-agent.js avatars/mychar
```

For every role, the agent:

1. lists the candidate images;
2. checks them: alignment, mouth openness and width, teeth, skin tone, leaks outside the
   region;
3. accepts the best one, or skips the role.

It then compares the mouths with each other and swaps images between mouth roles when they
are clearly the wrong way round. Finally, it builds the sprites into `web/sprites/mychar/`
and reviews the result, redoing any role that looks wrong.

The brows are always the base's own, moved by the page over a face without them (from a
`no_brows` image, or with skin painted in). A raised-brows image only sets how far they
move. The eyes and mouth layers keep the base's brows, so they can't drift between frames.

The tested run printed, among other lines (it built into a scratch folder, `/tmp/rb/sprites`):

```
[mouth_H] skipped (no candidate images left to check)
Mouth set: swapped mouth_D <-> mouth_E (now mouth_D: mouth_E.jpg, mouth_E: mouth_D.jpg; relation warnings 1 -> 0)
[mouth_C] mouth set: mouth_E is more open than mouth_C (0.31 vs 0.21); E should be slightly rounded and open no more than C
[mouth_E] mouth set: mouth_E is more open than mouth_C (0.31 vs 0.21); E should be slightly rounded and open no more than C
Built /tmp/rb/sprites/fresh: 20 layers
[brows_up] brows_up.jpg doesn't show a plausible raise (it moves them -11 px); default lift (6 k) used
[mouth_H] made from mouth_C with the tongue tip raised (tongue colour from the mouth itself)
Review: nothing flagged
Avatar is complete.
```

In that set, the images named `mouth_D` and `mouth_E` showed each other's shapes, so the
agent swapped them. Even then, E is more open than C, which the reference doesn't allow:
the remaining warning says so (a better E image would fix it). There was no `l` mouth
image, so the agent skipped `mouth_H`, and the build made it from `mouth_C` by raising the
tongue tip inside its opening.

## 6. Read the result

- **`Avatar is complete.`** means every required role has an image that passed. If
  required roles are missing, the line names them; see step 8.
- **Lines like `[mouth_H] made from ...`** name layers the build made itself rather than
  picked: the moving brows (always), the moving eyes (with `eyes_empty`), and the `l`
  mouth and half-closed eyes when no image was accepted for them.
  They're recorded under `made` in `agent-runs.jsonl`.
- **Skipped optional roles are fine.** The page falls back to the nearest shape:
  - H (`l`) to C, if even making it from C failed (C shows no opening);
  - G (`f`/`v`) to B;
  - half-closed eyes, if even making them failed (no lid line found): the blink goes
    straight to closed.

  An optional role is left empty rather than given an image that only passed with
  warnings, because a wrong mouth looks worse than a fallback.
- **Warnings** on an accepted image mean it passed, but something measured outside the
  usual range: `alignment`, `tone`, `leak`, `mouth_offset`, `content`, `teeth`, and for the
  set's mouths compared with each other `shape` and `proportion`. Expressions often get
  `content`, which is expected: they're meant to differ. All codes are listed in
  [avatar-pipeline.md](avatar-pipeline.md), "Checks".
- **Notes (level `info`)** never change which image is picked. For example: "the brows
  differ from the base (57% of them); they're kept from the base". They're listed in the
  build report:

  ```sh
  .venv/bin/python -m avatarkit build avatars/mychar
  ```

  It prints JSON, with each role's `problems` and their `level`.

What was decided, by whom and on which code version is recorded in
`avatars/mychar/agent-runs.jsonl`, and in the `by` field of each role in `avatar.json`.
See [agent.md](agent.md), "Records".

## 7. Look at it

```sh
.venv/bin/python -m avatarkit sheet avatars/mychar /tmp/sheet.png   # the picked images' layers on one image
```

The sheet shows the layers made from the set's images. The ones the build makes itself
(the moving brows and eyes, and the `l` mouth or half-closed eyes when there was no image
for them) aren't on it: check those on the page.

Open `http://localhost:8000/?avatar=mychar` (it is also in the **Avatar** dropdown) and:

- use the **Mouth test**: each button holds one sound's mouth shape, so you can compare
  it with [mouth-shapes.md](mouth-shapes.md) without guessing from running speech;
- type a sentence and press **Speak**;
- try each entry in the **Expression** dropdown, and a question ending in `?` (brows up).

## 8. When something is missing or wrong

Fix it with a better input, not by hand. Then rerun only that role:

```sh
# a better image: add it to the folder (named after the role), then
node agent/bin/avatar-agent.js avatars/mychar --roles mouth_D --redo

# let a local vision model judge instead of the rules (see agent.md, "Providers")
node agent/bin/avatar-agent.js avatars/mychar --roles mouth_D --redo --provider ollama --model <vision model>

# let the agent generate missing images with a local FOSS image model
# (see agent.md, "Generating missing images"; tested with stable-diffusion.cpp + FLUX.1-schnell)
node agent/bin/avatar-agent.js avatars/mychar --roles mouth_H --gen-cmd '<command template>'
```

As a last resort, you can pick an image yourself:
`avatarkit assign avatars/mychar ROLE FILE`, then `avatarkit build avatars/mychar`.
The assignment is recorded without `by`, i.e. as made by hand. That's a manual step, so
also note what the pipeline got wrong, so that it can be fixed for every set.

## 9. Optional: its own lines and voices

Add a persona to `avatar.json`. Its lines appear as buttons on the page:

```json
"persona": {"name": "Ada", "lines": ["Hello, I'm Ada.", "..."]}
```

Without one, the page offers neutral test sentences. Its voices, `{label: Piper voice}`,
the first the default (with more than one, the page shows a Voice picker):

```json
"voices": {"female": "en_US-ljspeech-high", "male": "en_US-norman-medium"}
```

Only voices with an open licence (data and weights): `setup.sh` downloads the ones named,
and after a new one, `scripts/check_sync.py --voice NAME` says whether it needs its own
cue lead. Rebuild the avatar (`avatarkit build`) so the page sees the change. If the
avatar has lines or voices of its own, run `.venv/bin/python scripts/build_demo.py`
afterwards, so the static demo can say them too (README, "Static demo").

## 10. Keep it

Commit the folder and the built sprites:

```sh
git add avatars/mychar web/sprites/mychar web/sprites/index.json   # + web/demo if re-rendered
git commit -m "Add the mychar avatar"
```

That covers the images, `avatar.json` and `agent-runs.jsonl`. Anyone with the repository
can rebuild the sprites with `avatarkit build` and get the same layers.

## Known gaps

- **Expressions can't be drawn by the build**, only picked or put together from parts.
  An expression changes the eyes' shape, which needs real drawing, not rearranging the
  set's pixels (an early attempt at "thinking", irises moved up and aside, painted the
  eye outlines white). With moving eyes and brows, and eye frames and mood mouths
  drawn as images, the page builds expressions from those parts (recipes, and the eye
  expressions that only move the irises); without them, or an `expr_*` image, an
  expression isn't offered.

- ~~The `l` mouth~~: closed on 2026-12-24. Without a usable image, the build makes H from C
  (see [avatar-pipeline.md](avatar-pipeline.md), "Normalising to the base").
- **Landmarks** (step 4) are clicked by a person. Automatic face landmarks would need a
  FOSS detector whose weights are also under an open licence; none has been added yet.
  A layered set needs no clicks: its landmarks are found on its parts (white eyeballs,
  the open mouth's change).
