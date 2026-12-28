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
  them, as real mouths do. Only s, z, sh, zh, th, y and "ee" show the teeth (`B`). Mapping every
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
[docs/mouth-shapes.md](docs/mouth-shapes.md) has the reference table and how the current
sets compare with it.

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

**[docs/workflow.md](docs/workflow.md) is the end-to-end runbook**: images, then folder,
eye and mouth clicks, the agent, reading the result, checking, committing. It needs no
cloud service and no AI model. In short:

```sh
mkdir -p avatars/mychar && cp ~/Downloads/mychar/* avatars/mychar/   # images named after roles
.venv/bin/python -m avatarkit init avatars/mychar --name mychar --base neutral.png
# http://localhost:8000/studio.html: click the eyes and the mouth, save
node agent/bin/avatar-agent.js avatars/mychar      # checks, picks, builds, reviews
# http://localhost:8000/?avatar=mychar, use the Mouth test
```

Each image set lives in its own folder under `avatars/`, described by an `avatar.json`.
The images can be generated separately: `avatarkit` aligns each face to the base and copies
only the mouth, eyes or expression region onto it. It colour-matches the skin and rejects
images that would look broken. Which images to make: [docs/image-checklist.md](docs/image-checklist.md).
How it works, and every check: [docs/avatar-pipeline.md](docs/avatar-pipeline.md).

`expr_<name>` images become expressions. Their eyes and brows stay while the avatar
talks, and their mouth gives way to the speech mouths. Pick one in the **Expression**
dropdown, or leave it on **auto**, which picks smile, sad, surprised or angry from keywords
in the text.

The current sets, each a base and edited variants made with an online image editor:

- `avatars/female` (`?avatar=female`): its `l` mouth is made by the pipeline from `mouth_C`
  (the editor couldn't draw one).
- `avatars/bald-dude` (`?avatar=bald-dude`, a new set of 2026-12-24 reusing an old name):
  built by hand following docs/workflow.md. Its mouth and eye images are normalized copies
  (originals in `originals/`); F's tooth was painted over by the pipeline, and its `l`
  mouth, half-closed eyes and raised brows are made by the build. B (a slight grin) and E
  (more open than C) are still to be redone.

Earlier sets (elf, elf-gen, the first bald-dude, placeholder) were removed on 2026-12-23
and remain in git history. The slide guide at
`http://localhost:8000/guide/` ([web/guide/index.html](web/guide/index.html)) shows those
earlier runs, which still had manual steps.

`scripts/make_sprites.py` is the older route, for variants inpainted on the base with
pixel-identical framing. It diffs each image against the base directly.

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
| numpy (sprite tooling) | BSD-3-Clause |
| Node.js (avatar agent; no npm dependencies at runtime) | MIT |
| [Inox2D](https://github.com/Inochi2D/inox2d) (puppet renderer, compiled to WebAssembly) | BSD-2-Clause |
| Rust crates in the wasm module (wasm-bindgen, glow, glam, image…) | MIT / Apache-2.0 / Zlib / BSD |
| Avatar art and code in this repo | yours |
