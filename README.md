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

Settings, as environment variables: `HOST` (default `127.0.0.1`) and `PORT` (default `8000`)
for `run.sh`; `VOICE`, the Piper voice for `setup.sh` to download and the server to use
(default `en_US-ljspeech-high`). An avatar can offer several voices (`voices` in its
`avatar.json`; the page then shows a Voice picker). After changing the voice, check the lip-sync timing with
`scripts/check_sync.py` (below).

Page parameters: `?avatar=NAME` picks a sprite set, `?expr=NAME` an expression, and
`?pose=D` freezes the mouth on one shape, `?gaze=X,Y` holds the eyes looking one way
(each −1 to 1; X right, Y down), and `?brows=R,T,S` holds the brows (each −1 to 1: raised,
inner ends up, the right one higher), all handy for tuning. `?faces=images` shows the
expression images even where moving parts could make the expression,
`?browhair=over|under` puts a layered set's brows over or under its hair, to compare, and
`?speech=page|clips` (without the server) makes every line in the browser or uses the
pre-rendered clips where there are some.

### Static demo (GitHub Pages): Piper in the browser

Without the server, the page still says **anything you type**: it runs Piper itself
(`web/tts.js`). The lines it offers play instantly from speech pre-rendered by
`scripts/build_demo.py` into `web/demo/` (the default and expressive lines, each
avatar's persona lines, and the mouth test's words, in every voice an avatar offers).
Everything else (the animation, avatars, expressions, the mouth test) works as live.
The page decides by asking for itself (a HEAD request): the server marks its responses with an `X-Talking-Head` header, a static host doesn't.

- **How**: the steps of `server/app.py`, ported. eSpeak NG, compiled to WebAssembly
  (`web/vendor/phonemizer/`), turns the text into phonemes clause by clause; Piper's id
  map turns them into ids; the voice model runs in ONNX Runtime Web (`web/vendor/ort/`,
  in a worker, so the face keeps moving). The model is patched in memory, as Piper's
  `include_alignments` does (one more graph output, added to the protobuf bytes), so it
  also gives each phoneme's length: the same exact lip-sync timings as the server.
  `web/cues.js` turns them into cues with the server's own tables (`demo/visemes.json`).
  `tests/test_browser_tts.py` checks both give the same phonemes and, with the sampling
  noise off, the same cues.
- **The voice** is downloaded from Piper's voice repository on Hugging Face the first
  time (63 MB; at 114 MB, over GitHub's file limit, it couldn't be committed anyway) and
  kept in the browser's cache. On the dev VM: about 5 s to load, then speech three to
  four times faster than it plays (one thread; GitHub Pages can't enable threads).
- **Medium voices**: the default `en_US-ljspeech-high` took twice as long as it speaks
  in the page, so the page runs `en_US-ljspeech-medium`, the same speaker (public
  domain). Norman is a medium voice already. `BROWSER_VOICES` in `server/app.py` maps
  them, and the medium voice has its own cue lead (53 ms, `CUE_LEADS`).
- **Speech** (shown only without the server) switches between the pre-rendered clips
  (the default; anything without a clip is still made in the page) and **in the browser**,
  every line made in the page, to compare; `?speech=page` sets it.
- Without WebAssembly, the page falls back to the pre-rendered lines only.

- GitHub Pages serves the repository from the `master` branch, so the demo is at
  https://bwca.github.io/learning_talking-head/web/ (`?avatar=female`, `?avatar=bald-dude`,
  `?avatar=ambiguous` once this branch is merged)
  and updates on every push. `web/studio.html` is published too but needs the server.
- Re-render after changing the voice, the cue code, a persona, `web/default-lines.json`
  or the mouth test's words: `.venv/bin/python scripts/build_demo.py` (about 7 MB of
  WAV for two voices; WAV rather than MP3, whose encoder padding would shift the lip sync).
  After changing only the cue tables, a cue lead or `BROWSER_VOICES`: `--tables`, which
  rewrites `visemes.json` and `voices.json` and leaves the clips alone.
- Try it locally without the server: `cd web && python3 -m http.server 8090`.
- Piper samples randomly, so live speech differs slightly every time (about ±0.1 s per
  sentence); each demo clip is one such take.

Known issue: in Firefox (snap build, inside the VM) the page stops responding after a
click. The server answers normally, so the cause is in the browser; not yet
investigated. Chrome/Chromium works.

## How it works

```
text ─► FastAPI /api/say ─► Piper TTS (with phoneme alignments)
                              │
                              ├─ WAV audio
                              └─ phoneme timings ─► viseme cues (server/visemes.py)
browser ─► Web Audio playback + animation state from the cues (web/avatar.js)
            ─► a sprite set drawn from images (web/sprite-renderer.js)
```

- **Lip sync** uses Piper's own phoneme durations, so the timings are exact and there's no
  extra analysis step. Phonemes map to 9 mouth shapes (Preston Blair set, `A`–`H`, `X`).
  Tongue and throat consonants (t, d, n, k, g, h) take the shape of the vowel next to
  them, as real mouths do. Only s, z, sh, zh, th, y and "ee" show the teeth (`B`). Mapping every
  consonant to `B` made it half of all speech, and the avatar looked like it was grinning.
- **Mouth**: one mouth image at a time, the shape whose smoothed weight is highest,
  held at least 45 ms so fast cues don't flicker. (An earlier vector face that drew the
  mouth from continuous parameters was removed on 2026-12-27; it's in git history.)
- **Idle life**: random blinks (sometimes double), saccadic gaze, every 7 to 16 s an idle
  eye gesture (a glance aside, a look around, up or down), eye contact while talking
  with occasional glances away, breathing, noise-driven head sway that grows while
  speaking, and brows that rise on questions. Blinks are whole frames (half-closed and
  closed eyes), plus a subtle sway of the whole image. The brows are the base's own,
  cut out and moved by code over a face without them: raised, tilted, or one more than
  the other. With an
  `eyes_empty` image (the face with plain white eyeballs), the irises move: they're cut
  from the base (or, in a layered set, supplied whole) and slide inside the empty eye's
  whites, under the lids. Each moves on its own, which gives eye expressions: an eye
  roll, crossed eyes, dazed, shifty, side-eye, a stare.

### HTTP API

| endpoint | what it does |
|---|---|
| `POST /api/say` `{"text", "speed", "voice"?}` | speech: `text` up to 1000 characters, `speed` 0.5–2.0 (default 1), `voice` a Piper voice in `voices/` (default `VOICE`). Returns `{text, voice, duration, cues: [{start, end, viseme, ph}], audio, synth_ms}`; `audio` is a base64 WAV, times are in seconds. |
| `GET /api/voices` | the installed voices and the default: `{voices, default}` |
| `GET /api/visemes` | the phoneme-to-shape mapping speech uses: `{map, neutral, softer, vowel_shapes, rest, merge_next, merge_prev}` (for the Mouth test, and the page's own cues) |
| `GET /api/studio/avatars` | the folders in `avatars/` that have an `avatar.json` |
| `GET /api/studio/{folder}` | that folder's `avatar.json`, plus its image files |
| `GET /api/studio/{folder}/image/{file}` | one of its images |
| `POST /api/studio/{folder}/landmarks` `{"eye_left", "eye_right", "mouth", "crop"?}` | saves landmarks (and the crop) into `avatar.json`; the only thing the studio can write |

Everything else is served from `web/`, with `Cache-Control: no-cache` so an edited page or
a rebuilt avatar is picked up on reload.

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
(`CUE_LEAD`), so they are now within ±10 ms. After changing the voice, run it again
(`--voice NAME` for one of several). The male voice, `en_US-norman-medium`, lags less:
17 ms (`CUE_LEADS`).

The speed slider (0.5–1.6×) changes how fast Piper speaks, not just playback. Moving it
mid-sentence says the sentence again at the new speed.

## Avatars (your own art)

The avatar is a set of images (PNGtuber style), built from your pictures by the pipeline
below. Choose one in the **Avatar** dropdown, or open `/?avatar=<name>`; without one the
page shows the first set in `web/sprites/index.json`.

**[docs/workflow.md](docs/workflow.md) is the end-to-end runbook**: images, then folder,
eye and mouth clicks, the agent, reading the result, checking, committing. It needs no
cloud service and no AI model of its own (the images and the voice are AI-made; see
[where AI is used](docs/system.md#6-where-ai-is-used)). In short:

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
dropdown, or leave it on **auto**, which picks one from keywords in the text (laugh,
embarrassed, smile, sad, surprised, angry, then the eye expressions). Sets with moving
eyes and brows also get expressions made from those parts (recipes: an eye frame, a
brow pose, a gaze, a mood mouth, the blush; the eye expressions move the irises alone),
which keep the eyes alive; see [docs/avatar-pipeline.md](docs/avatar-pipeline.md),
"Expression recipes".

The current sets. `female` and `bald-dude` are each a base and edited variants made with
an online image editor; `ambiguous` is a **layered** set, its parts supplied whole:

- `avatars/female` (`?avatar=female`): its `l` mouth is made by the pipeline from `mouth_C`
  (the editor couldn't draw one), her eyes move, from an `eyes_empty` edit of her base,
  her brows move over a `no_brows` edit, drawn over her fringe as anime does, and "surprised" is made from
  an `eyes_wide` edit, "angry" from an `eyes_squint` drawn without brows, both with
  moving irises.
- `avatars/bald-dude` (`?avatar=bald-dude`, a new set of 2026-12-24 reusing an old name):
  built by hand following docs/workflow.md. Its mouth and eye images are normalized copies
  (originals in `originals/`); F's tooth was painted over by the pipeline, and its `l`
  mouth, half-closed eyes and the face without brows are made by the build. B (a slight grin) and E
  (more open than C) are still to be redone. Speaks with the male voice.
- `avatars/ambiguous` (`?avatar=ambiguous`, 2026-12-30): the layered experiment
  ([docs/layered-avatar.md](docs/layered-avatar.md)). Irises, brows, hair in front and
  behind, and the blush come as separate images, all generated with MAI Image 2.7 Flash;
  the build fits them to a blueprint. Mood mouths (smile, laugh, frown, "o") and smiling
  eyes give it laugh and embarrassed; its brows go under the hair. A female and a male
  voice to choose from.

Earlier sets (elf, elf-gen, the first bald-dude, placeholder) were removed on 2026-12-23
and remain in git history. Two were built by the agent's AI models: the elf's choices
were made by Qwen2.5-VL, and every mouth of elf-gen was generated by FLUX.1-schnell. The slide guide at
`http://localhost:8000/guide/` ([web/guide/index.html](web/guide/index.html)) shows those
earlier runs, which still had manual steps.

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

Both model-driven parts have built avatars: Qwen2.5-VL made the elf set's decisions, and
FLUX.1-schnell generated all six mouths of `elf-gen`. The current sets were built with
`rules`. Where AI comes in overall, and what each model did:
[docs/system.md](docs/system.md#6-where-ai-is-used). See [docs/agent.md](docs/agent.md).

## Repository layout

```
server/        FastAPI app: speech and cues (app.py, visemes.py), studio API (studio.py)
web/           the page (index.html, main.js, avatar.js, sprite-renderer.js, mouth-test.js,
               tts.js and cues.js (Piper in the page), default-lines.json), studio.html,
               guide/ (slides), sprites/ (built avatars + index.json), demo/ (pre-rendered
               speech), vendor/ (ONNX Runtime Web, eSpeak NG in WebAssembly)
avatars/       one folder per image set: source images, avatar.json, agent-runs.jsonl
avatarkit/     image pipeline, python -m avatarkit (docs/avatar-pipeline.md)
agent/         the avatar agent, Node.js (docs/agent.md)
scripts/       setup.sh, run.sh, check_sync.py, build_demo.py (the static demo's speech),
               inpaint_crop.py and vision-server.sh (the agent's image generator and vision model)
tests/         Python tests: visemes, checks, brows (moving ones too), eyes, tongue and teeth, gaze,
               layered sets, alignment helpers (imaging), Piper in the page against the
               server (tests/web/say.mjs; needs node and voices/en_US-ljspeech-medium)
```

Tests: `.venv/bin/python -m unittest discover tests` and `cd agent && node --test`.

## Documentation

- [docs/system.md](docs/system.md): every element of the system and what it's for (start here)
- [docs/workflow.md](docs/workflow.md): the runbook, from images to a committed avatar
- [docs/image-checklist.md](docs/image-checklist.md): which images to make, and how
- [docs/layered-avatar.md](docs/layered-avatar.md): the layered-avatar experiment: parts supplied whole, with prompts
- [docs/mouth-shapes.md](docs/mouth-shapes.md): the mouth-shape reference, and how the sets compare
- [docs/avatar-pipeline.md](docs/avatar-pipeline.md): how images become layers; every command and check
- [docs/agent.md](docs/agent.md): the agent, its providers (rules, vision models), records, image generation
- [web/guide/index.html](web/guide/index.html) (`/guide/`): slides of an earlier run, a record

## Components and licences (all FOSS)

| Part | Licence |
|---|---|
| [piper-tts](https://github.com/OHF-voice/piper1-gpl) | GPL-3.0 |
| Voice `en_US-ljspeech-high` (LJ Speech dataset) | public domain data |
| Voice `en_US-norman-medium` (LibriVox recordings) | public domain data |
| onnx / onnxruntime | Apache-2.0 / MIT |
| Voice `en_US-ljspeech-medium` (the page's, without the server; LJ Speech) | public domain data |
| ONNX Runtime Web 1.31.1 (`web/vendor/ort/`) | MIT |
| phonemizer.js 1.2.1 (`web/vendor/phonemizer/`) / eSpeak NG inside it | Apache-2.0 / GPL-3.0-or-later |
| FastAPI / uvicorn | MIT / BSD-3 |
| Pillow (sprite tooling) | MIT-CMU |
| numpy (sprite tooling) | BSD-3-Clause |
| Node.js (avatar agent; no npm dependencies at runtime) | MIT |
| Qwen2.5-VL 7B Instruct (the agent's vision model) / llama.cpp | Apache-2.0 / MIT |
| FLUX.1-schnell (the agent's image generator) / stable-diffusion.cpp | Apache-2.0 / MIT |
| Avatar art and code in this repo | yours |
