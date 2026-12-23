# just a talking head

A 2D talking avatar built only from FOSS.
Type text → the avatar says it with lip sync, blinks, gaze, breathing and head motion.
No LLM yet, that's the next step.

## Run

```bash
scripts/setup.sh          # venv, deps, voice model
scripts/run.sh            # http://127.0.0.1:8000
HOST=0.0.0.0 scripts/run.sh   # reach it from the VM host's browser (audio is easier there)
```

Known issue: in Firefox (snap build, inside the VM) the page stops responding after a
click. The server answers normally, so the cause is in the browser; not yet
investigated. Chrome/Chromium works.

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
  Tongue and throat consonants (t, d, n, k, g, h) take the shape of the vowel next to
  them, as real mouths do. Only s, z, sh, th and "ee" show the teeth (`B`). Mapping every
  consonant to `B` made it half of all speech, and the avatar looked like it was grinning.
  Tests: `.venv/bin/python -m unittest discover tests`.
- **Mouth** is drawn from continuous parameters (open, width, round, teeth, tongue) that
  ease toward each viseme's target, so shapes blend (coarticulation) instead of snapping.
  Audio loudness scales the opening slightly for emphasis.
- **Idle life**: random blinks (sometimes double), saccadic gaze, eye contact while talking
  with occasional glances away, breathing, noise-driven head sway that grows while
  speaking, and brows that rise on questions.
- `?pose=D` freezes the mouth on one viseme, which is handy for tuning shapes.

## Checking lip sync by eye: the mouth test

Open **Mouth test** under the controls. It lists sounds with an example word
("EE: ch**ee**se", "OO: f**oo**d", "F V: **f**ive", ...):

- **Click a sound** to hold the mouth on it until you click again. The stage shows the
  sound, the shape speech uses for it, and which image layer is drawn, e.g.
  `EE · cheese → B (mouth_B)`. Then you can judge whether that is what a mouth saying
  "ee" looks like.
- **🔊** says the example word at 0.6× speed, then holds the sound.
- **The timeline** lists the shapes of whatever was said last (any text). The playing
  one lights up, and clicking one holds the mouth on it.

While a sound is held, the panel shows the reference description of its shape, after
[Rhubarb Lip Sync's illustrated mouth shapes](https://github.com/DanielSWolf/rhubarb-lip-sync#mouth-shapes).
[docs/image-checklist.md](docs/image-checklist.md) lists every image a new avatar needs.
[docs/mouth-shapes.md](docs/mouth-shapes.md) has the reference table and how the two elves
compare with it.

The sound-to-shape mapping comes from the server (`GET /api/visemes`), so the test
shows exactly what speech uses. The face stays in view while you scroll.

Timing is checked by `scripts/check_sync.py`. It correlates mouth openness with the
audio's loudness and reports how far the cues are off. Piper's alignments ran a
constant ~35 ms behind its audio; the server moves cues earlier by that much
(`CUE_LEAD`), so they are now within ±10 ms. After changing the voice, run it again.

The speed slider (0.5–1.6×) changes how fast Piper speaks, not just playback. Moving it
mid-sentence says the sentence again at the new speed.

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
   | `brows_up` | brows raised, for questions (optional: made automatically from the base; an image only sets how far) |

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
images can't be diffed directly. The `avatarkit` package handles this. It aligns each
image's face to the base, copies only the mouth, eyes or expression region onto the base,
colour-matches the skin and feathers the edge. It also checks every candidate and rejects
images that would look broken (hands over the face, a different face size, the wrong
mouth shape). Each image set lives in its own folder under `avatars/`, described by an
`avatar.json` next to the images:

```sh
.venv/bin/python -m avatarkit status avatars/myface    # what's assigned, missing, unused
.venv/bin/python -m avatarkit check avatars/myface mouth_D mouth_D.jpeg --preview /tmp/c.png
.venv/bin/python -m avatarkit assign avatars/myface mouth_D mouth_D.jpeg
.venv/bin/python -m avatarkit build avatars/myface     # writes web/sprites/myface/
```

Eye and mouth positions are set by clicking on the base image at
`http://localhost:8000/studio.html`. The full workflow, the roles and the checks are described in
[docs/avatar-pipeline.md](docs/avatar-pipeline.md).

A step-by-step walkthrough with screenshots of real runs (the `bald-dude` folder, from
images to a talking, tested avatar, and the `female` set made in an image editor) is at `http://localhost:8000/guide/`
([web/guide/index.html](web/guide/index.html)). Arrow keys move between slides.

The image sets made so far (elf, elf-gen, bald-dude, placeholder) were removed on
2026-12-23 to start over with a fresh face and better mouth images. They're in git history,
and docs still use them as examples.

The current set is `avatars/female` (`?avatar=female`): a base and edited variants made with an
online image editor, one image per mouth shape, eye state and expression. Its `l` mouth
(`mouth_H`) was generated with FLUX (see [docs/agent.md](docs/agent.md)).

`expr_<name>` images become expressions. Their eyes and brows stay while she talks, and
their mouth gives way to the speech mouths. Pick one in the **Expression** dropdown,
or leave it on **auto**, which picks smile, sad, surprised or angry from keywords in the text.
Faces drawn at a very different size (big "shocked" eyes, for example) align poorly and
are best left out.

## The avatar agent

`agent/` automates the image-picking work. For every role it finds candidate images,
runs the checks, compares them, accepts one or skips the role, then builds and reviews
the avatar. It retries whatever looks wrong. It's provider-agnostic: an offline rules
provider (the default) or any local OpenAI-compatible server, such as Ollama with a FOSS
vision model.

```sh
node agent/bin/avatar-agent.js avatars/myface                      # offline
node agent/bin/avatar-agent.js avatars/myface --provider ollama    # with a local vision model
```

See [docs/agent.md](docs/agent.md).

## Inochi2D puppets

Rigged 2D puppets bend a layered drawing instead of switching pictures: the mouth opens
smoothly, the eyelids close, the head turns, and the hair swings. The page can run them
through Inox2D compiled to WebAssembly. Put an `.inx`/`.inp` file in `web/puppets/` and list
it in `web/puppets/index.json`; it then shows as "<name> (Inochi2D)" in the Avatar menu.
The example puppets used to build this (Aka and Midori) were removed on 2026-12-23.

See [docs/inochi2d-puppets.md](docs/inochi2d-puppets.md). The evaluation that led there is in
[docs/inochi2d-trial.md](docs/inochi2d-trial.md). A puppet of your own needs layered art and a
rig made in Inochi Creator.

## Components and licences (all FOSS)

| Part | Licence |
|---|---|
| [piper-tts](https://github.com/OHF-voice/piper1-gpl) | GPL-3.0 |
| Voice `en_US-ljspeech-high` (LJ Speech dataset) | public domain data |
| onnx / onnxruntime | Apache-2.0 / MIT |
| FastAPI / uvicorn | MIT / BSD-3 |
| Pillow (sprite tooling) | MIT-CMU |
| Node.js (avatar agent; no npm dependencies at runtime) | MIT |
| [Inox2D](https://github.com/Inochi2D/inox2d) (puppet renderer, compiled to WebAssembly) | BSD-2-Clause |
| Rust crates in the wasm module (wasm-bindgen, glow, glam, image…) | MIT / Apache-2.0 / Zlib / BSD |
| Avatar art and code in this repo | yours |
