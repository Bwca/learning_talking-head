# just a talking head

A 2D talking avatar (think "virtual HR interviewer") built only from FOSS.
Type text → the avatar says it with lip sync, blinks, gaze, breathing and head motion.
No LLM yet, that's the next step.

## Run

```bash
scripts/setup.sh          # venv, deps, voice model
scripts/run.sh            # http://127.0.0.1:8000
HOST=0.0.0.0 scripts/run.sh   # reach it from the VM host's browser (audio is easier there)
```

## How it works

```
text ─► FastAPI /api/say ─► Piper TTS (with phoneme alignments)
                              │
                              ├─ WAV audio
                              └─ phoneme timings ─► viseme cues (server/visemes.py)
browser ─► Web Audio playback + SVG face driven by cues (web/avatar.js)
```

- **Lip sync** uses Piper's own phoneme durations, so the timings are exact and there's no
  extra analysis step. Phonemes map to 9 mouth shapes (Preston Blair set, `A`–`H`, `X`).
- **Mouth** is drawn from continuous parameters (open, width, round, teeth, tongue) that
  ease toward each viseme's target, so shapes blend (coarticulation) instead of snapping.
  Audio loudness scales the opening slightly for emphasis.
- **Idle life**: random blinks (sometimes double), saccadic gaze, eye contact while talking
  with occasional glances away, breathing, noise-driven head sway that grows while
  speaking, and brows that rise on questions.
- `?pose=D` freezes the mouth on one viseme, which is handy for tuning shapes.

## Sprite avatars (your own art)

Besides the vector face, the page can animate a set of images (PNGtuber style). Choose one
in the **Avatar** dropdown, or open `/?avatar=<name>`.

1. Generate one **base** image: neutral face, eyes open, mouth closed. Then use
   inpainting on the same image to make variants where *only* the mouth or eyes change.
   The framing must stay pixel-identical.

   | file | what changes |
   |---|---|
   | `base` | neutral, eyes open, mouth closed (required) |
   | `mouth_B` | lips slightly apart, teeth visible (s, t, ee) |
   | `mouth_C` | mouth half open (eh, uh) |
   | `mouth_D` | mouth wide open (ah) |
   | `mouth_F` | small rounded "oo" pucker |
   | `eyes_half` | eyes half closed (optional, smoother blinks) |
   | `eyes_closed` | eyes closed |
   | `brows_up` | brows raised (optional, used on questions) |

2. Put them in a folder as `.png`, `.webp` or `.jpg`, then run:

   ```sh
   .venv/bin/python scripts/make_sprites.py path/to/folder myavatar [--crop x0,y0,x1,y1]
   ```

   The script diffs each variant against the base, cuts out only the changed region as
   a feathered layer, and writes `web/sprites/myavatar/` plus an entry in
   `web/sprites/index.json`. The browser crossfades the layers by viseme weight, and the
   whole image gets a slight sway and breathing motion.

### Images generated separately (not inpainted)

If each image was generated on its own, hair, jewellery and clothes won't match, so the
images can't be diffed directly. `scripts/align_set.py` handles this. It aligns each image's
face to the base (scale and shift), copies only the mouth, eyes or expression region onto
the base, colour-matches the skin and feathers the edge. You pass it the eye and mouth
centres on the base, in pixels. The result goes through `make_sprites.py` as usual:

```sh
.venv/bin/python scripts/align_set.py elf /tmp/elfset --base neutral.jpeg \
    --eyes 320,272,435,275 --mouth 377,360 \
    --map mouth_B=mouth_B.jpeg --map mouth_C=mouth_C.jpeg --map mouth_D=mouth_D.jpeg \
    --map mouth_E=mouth_E.jpeg --map mouth_F=mouth_F.jpeg --map mouth_G=mouth_G-1.jpeg \
    --map "eyes_closed=eyes closed.jpeg" --map eyes_half=eyes_half-1.jpeg \
    --map expr_smile=grin.jpeg --map expr_sad=sad.jpeg \
    --map expr_surprised=surprised.jpeg --map expr_angry=angry.jpeg
.venv/bin/python scripts/make_sprites.py /tmp/elfset elf --crop 120,0,648,490
```

`expr_<name>` images become expressions. Their eyes and brows stay while she talks, and
their mouth gives way to the speech mouths. Pick one in the **Expression** dropdown,
or leave it on **auto**, which picks smile, sad or surprised from keywords in the text.
Faces drawn at a very different size (big "shocked" eyes, for example) align poorly and
are best left out.

`placeholder` is a rough set cut from a two-panel reference image by
`scripts/placeholder_from_panels.py`, just to exercise the pipeline.

## Components and licences (all FOSS)

| Part | Licence |
|---|---|
| [piper-tts](https://github.com/OHF-voice/piper1-gpl) | GPL-3.0 |
| Voice `en_US-ljspeech-high` (LJ Speech dataset) | public domain data |
| onnx / onnxruntime | Apache-2.0 / MIT |
| FastAPI / uvicorn | MIT / BSD-3 |
| Pillow (sprite tooling) | MIT-CMU |
| Avatar art and code in this repo | yours |
