# System reference: every element and what it's for

This is the map of the whole project. Each part is listed with what it does and where it
sits in the two flows:

- **Talking (runtime)**: text in, a face that speaks it out.
- **Avatar building (pipeline)**: a folder of images in, a sprite set the page can animate out.

The other docs go deeper on each part; this one says what exists and why. Where AI
models come in, and what they did: [section 6](#6-where-ai-is-used). Everything here is FOSS (licences: [README](../README.md#components-and-licences-all-foss)).

```
                          AVATAR BUILDING (offline, once per avatar)
 images you made ──► avatars/<name>/ ──► studio.html ──► avatar-agent ──► avatarkit build
 (image editor)       + avatar.json      (eye/mouth       (picks images,    │
                                          clicks)          checks, fixes)   ▼
                                                                web/sprites/<name>/
                                                                         │
                          TALKING (runtime, every sentence)              ▼
 text ──► POST /api/say ──► Piper TTS ──► audio + phoneme timings ──► visemes.py ──► cues
                                                                                      │
 browser: main.js plays the audio and drives the face with the cues ◄─────────────────┘
          (avatar.js = animation state, sprite-renderer.js = draws the sprite set)
```

---

## 1. Talking: the runtime

### Server (`server/`, Python, FastAPI + uvicorn)

| element | what it is | used for |
|---|---|---|
| `server/app.py` | the web server | `POST /api/say`: runs Piper on the text, gets the WAV and the phoneme timings, turns them into viseme cues, returns both. `POST /api/say` takes an optional `voice` (any Piper voice in `voices/`, loaded on first use; default `VOICE`). `GET /api/voices`: the installed voices. `GET /api/visemes`: the sound-to-shape map and the cue tables, for the Mouth test and the page's own cues. `BROWSER_VOICES`: the voice the page runs for each when there's no server (a medium one where the server's is too slow in a browser). Serves `web/` with `Cache-Control: no-cache`. |
| Piper TTS (`piper-tts`, voices `en_US-ljspeech-high`, female, the default, and `en_US-norman-medium`, male) | the speech synthesiser, run in-process on the CPU | speech audio, plus exact per-phoneme durations (alignments). Because the timings come from the synthesiser itself, there's no separate lip-sync analysis step. |
| `CUE_LEAD` (35 ms, in `app.py`) | a constant offset | Piper's alignments run ~35 ms behind its audio; cues are moved earlier by this much. Per voice where it differs (`CUE_LEADS`: Norman 17 ms, the medium LJ Speech voice 53 ms). Measured by `scripts/check_sync.py --voice NAME`. |
| `server/visemes.py` | the phoneme-to-mouth-shape table | maps espeak-ng IPA phonemes to the 9 Preston Blair / Rhubarb shapes (`A`–`H`, `X`). Tongue and throat consonants (t d k g n h ...) borrow the neighbouring vowel's shape, and when that vowel is "ah" (`D`) they take `C`, since a consonant doesn't drop the jaw all the way. The reasoning: [mouth-shapes.md](mouth-shapes.md). |
| `server/studio.py` | the studio API | lists avatar folders, serves their source images, and saves the eye/mouth landmarks and crop into `avatar.json`, after checking they make sense (mouth below and between the eyes, crop not too small). It's the only thing the browser can write. |

The endpoints are listed in the [README](../README.md#http-api).

### Browser (`web/`, plain JavaScript, no build step)

| element | what it is | used for |
|---|---|---|
| `index.html`, `style.css` | the main page | text box, Speak, speed slider, Avatar, Voice (when the avatar offers several), Speech (without the server: pre-rendered or in the browser) and Expression dropdowns, the Mouth test panel |
| `main.js` | page logic | decides **live** or **demo** mode (does the page come with the server's `X-Talking-Head` header?). Live: calls `/api/say`; demo: plays the matching clip from `demo/`, and says anything else with Piper in the page (the Speech switch, `?speech=page`, makes every line in the page) (`tts.js`; only the clips, with the text box and speed slider greyed out, without WebAssembly). Plays the WAV with Web Audio, feeds the cues and the audio loudness to the face. Loads the chosen sprite set, and offers its voices (`voices` in the manifest; the choice goes to `/api/say`). In **auto** expression mode it picks laugh, embarrassed, smile, sad, surprised or angry, else one of the eye expressions (eyeroll, shifty, sideeye, stare, crosseyed, dazed), from keywords in the text (those the avatar has). Reads `?avatar=` (else the first set), `?expr=`, `?pose=`, `?gaze=`, `?brows=`, `?browhair=over|under`, `?speech=page|clips`, `?faces=images`. |
| `avatar.js` | the animation driver | plays the speech audio, follows the cues (smoothed weights per mouth shape), measures loudness, and runs the idle life: blinks, gaze (small saccades, and every 7 to 16 s an idle eye gesture: a glance aside, a look around, up or down), head sway, breathing, brows raised on questions (now and then one more than the other) and a little with loudness. Hands that state to the renderer every frame. |
| `sprite-renderer.js` | the sprite-set renderer | draws `web/sprites/<name>/` as stacked image layers. Per frame it shows one mouth layer (the strongest smoothed viseme, held ≥ 45 ms), blink frames (`eyes_half`, `eyes_closed`), and the expression layers. With a `brows` entry it draws the face without brows, the two brows raised and turned about their outer ends, and over a layered set's hair only if it asks (`browsOverHair`, as anime does), while no image expression shows. With a `gaze` entry it draws an eye frame (the empty eye, or a recipe's wide or squinting one) and the irises, shifted by the gaze (in whole source pixels) through a CSS mask of that frame's whites, while no image expression or blink frame shows. Expression **recipes** (eye frame, brow pose, gaze, mood mouth, blush; eye expressions: timed gaze paths, each eye on its own, iris size) stand in for expression images where the set has the parts; one with an eye frame replaces the image's eyes and brows. A layered set's `over` layers (the hair in front) go over the face, under or over the brows. The blush goes under the mouths. A squint's irises rest lower (the frame's `rest`), the pupils in its slit. Skips blinks for the expressions listed in `noBlink`. |
| `tts.js` | Piper in the page | speech without the server: eSpeak NG (WebAssembly) for the phonemes, Piper's id map, the voice model in ONNX Runtime Web (in a worker), patched in memory to also give each phoneme's length (as Piper's `include_alignments`: one more graph output, added to the protobuf bytes). Downloads the voice from Piper's voice repository on Hugging Face once and keeps it in the browser's cache. Returns what `/api/say` does. |
| `cues.js` | alignments to cues, in the page | the rules of `server/visemes.py`, on the server's own tables (`demo/visemes.json`) |
| `vendor/` | third-party files the page runs | ONNX Runtime Web (MIT), phonemizer.js (Apache-2.0) with eSpeak NG inside (GPL-3.0-or-later); versions and sources in `vendor/README.md` |
| `mouth-test.js` | the Mouth test panel | holds the face on one sound ("EE: cheese") so you can judge the shape by eye; 🔊 says the word slowly; a timeline of the last sentence's cues. The map comes from `/api/visemes`, so it shows exactly what speech uses. |
| `studio.html` | the landmark studio | the one manual step of the pipeline: click the two eyes and the mouth on the base image (and optionally drag a crop), then save. |
| `guide/` | slide guide | a record of an earlier avatar build, with screenshots. Historical, not instructions. |
| `default-lines.json` | what the page offers to say | neutral test sentences, and `expressive` ones that set off each automatic expression (offered when the avatar has expressions). An avatar's `persona` lines replace the neutral ones. |
| `demo/` | pre-rendered speech, for the static demo | `lines.json` (text, speed, voice, cues, clip; every line in every voice an avatar offers), `visemes.json` (also the cue tables), `voices.json` (per voice, the one the page runs and its cue lead), `audio/*.wav`; made by `scripts/build_demo.py` |
| `sprites/` | built avatars | the output of the pipeline (section 2). `sprites/index.json` fills the Avatar dropdown. |

---

## 2. Avatar building: the pipeline

The runbook, step by step: [workflow.md](workflow.md). Which images to make:
[image-checklist.md](image-checklist.md).

### Inputs

| element | what it is | used for |
|---|---|---|
| `avatars/<name>/` | one folder per character | the source images: a neutral **base**, mouth images, closed eyes, optional expressions (a layered set: the parts, see `layered.py`). Ideally named after their roles (`mouth_C.png`, `eyes_closed.png`, `expr_smile.png`). They can be generated separately; slight differences in hair or clothes are fine, because only small regions are taken from them. |
| `avatars/<name>/avatar.json` | that avatar's recipe | name, base file, landmarks (eye and mouth points), crop, optional `persona` (name and lines for the page to offer), `voices` (the voices the page offers), `layered` and `browsOverHair` (layered sets), and per role the chosen file (or a skip) and who chose it (`by`). It holds everything needed to rebuild the avatar from its images. Read and written by `avatarkit/config.py`. |
| `avatars/<name>/agent-runs.jsonl` | the agent's run log | one line per agent run: when, how long, provider and model, the outcome per role, swaps, flags, layers built and made, whether complete, and the path of the full log |
| `avatars/<name>/originals/` (optional) | untouched source images | kept when images were replaced by `avatarkit normalize` copies |

### Roles: the images an avatar is made of (`avatarkit/roles.py`)

| role | region | needed? | used for |
|---|---|---|---|
| base | whole image | yes | the neutral face, mouth closed. It's also mouth shapes `A` and `X` (closed / rest). |
| `mouth_B` | mouth | yes | teeth together: s, z, sh, th, y, "ee" |
| `mouth_C` | mouth | yes | open a little: "eh", most vowels |
| `mouth_D` | mouth | yes | wide open: "ah" |
| `mouth_E` | mouth | optional | slightly rounded: "aw", "er", r |
| `mouth_F` | mouth | optional | puckered: "oo", w, o |
| `mouth_G` | mouth | optional | upper teeth on lower lip: f, v |
| `mouth_H` | mouth | made if missing | tongue up: l. Made from `mouth_C` by `raise_tongue`. |
| `eyes_closed` | eyes | yes | blinks |
| `eyes_half` | eyes | made if missing | mid-blink frame. Made from the base and `eyes_closed` by `half_close_eyes`. |
| `eyes_empty` | eyes | optional | moving eyes: the face with plain white eyeballs. The base's irises are cut out (`gaze.py`), or in a layered set supplied, and slide inside its whites. |
| `eyes_wide`, `eyes_squint` | eyes | optional | the same, wide open and narrowed: the eye frames of the surprised and angry recipes, irises moving in them. |
| `brows_up` | brows | automatic | how far the brows rise on questions. The brows are the base's own, moved by the page; an image of raised brows only sets how far. |
| `no_brows` | brows | optional | moving brows: the face with no eyebrows, which the base's brows are drawn on (`brows.py`). Without it skin is painted in. |
| `eyes_smile` | eyes | optional | eyes closed in a happy curve (^^): the lids of the laugh recipe, shown as they are (no irises, no blinks). |
| `mouth_smile`, `mouth_laugh`, `mouth_frown`, `mouth_o` | mouth | optional | mood mouths: shown while silent by the expression recipes (smile, laugh, sad and angry, surprised); speech mouths take over while talking. With them, expressions need no whole-face images. |
| `expr_<name>` | eyes, brows and mouth | optional | expressions: smile, sad, surprised, thinking, angry, or any custom name. Their eyes and brows stay while talking, and their mouth gives way to the speech mouths. |

A missing optional mouth falls back to a near shape when the page plays it (E to C, F to E, G to B; the order is `MOUTH_FOR` in `sprite-renderer.js`).

### `avatarkit/`: the image pipeline (Python, Pillow + numpy)

Run as `.venv/bin/python -m avatarkit <command>`; every command prints JSON, so people
and the agent use it the same way. Details: [avatar-pipeline.md](avatar-pipeline.md).

| module | used for |
|---|---|
| `__main__.py` | the command line: `roles`, `init`, `status`, `landmarks`, `check`, `assign`, `skip`, `unassign`, `relations`, `normalize`, `build`, `sheet`, `thumbs`, `size`, `mask` |
| `config.py` | loading and saving `avatar.json`; unknown keys are kept |
| `roles.py` | the role list above: name, region, description, whether required or made automatically |
| `imaging.py` | the image work. **Geometry**: the region ellipses, sized from the eye distance. **Alignment**: scale, shift and sub-pixel refinement of each image onto the base. **Transplant**: copies only the changed pixels of one region onto the base, with feathered edges, matching the skin tone and guarding the brows. **Mouth placement**: centred sideways on the base's, and kept at its own distance below the nose (`nose_offset`, for generators that redraw the middle of the face). **Measurements**: mouth openness, width, teeth. **Makers and repairs**: `fill_brows`, `half_close_eyes`, `raise_tongue`, `hide_teeth`, `find_brows`, `brow_guard`, `brow_zone` (expressions replace the base's brows in full, so no doubled brows). |
| `brows.py` | moving brows: the face without brows (from `no_brows`, or painted), the two brows with their inner and outer ends, completed across hair that crosses them (they're drawn over it), and how far they move |
| `gaze.py` | moving eyes: cuts the irises from the base (lid-line fit, white/iris by colour, ellipse fitted to the outline against the white, upper half drawn anew from the iris's own colours, masks grown to the lid lines), finds an eye frame's whites, measures what a frame shows (iris left, opening), the range the irises may move and where they rest in a squint (`rest`: the pupils in its slit), the eye line work blink frames replace (`eye_ink`), and cleans the `eyes_empty` layer (whites taken whole, the image's own brows left out) |
| `layered.py` | layered sets (`"layered": true`, [layered-avatar.md](layered-avatar.md)): keys the parts off their flat backgrounds (magenta or whatever the generator gave, no fringe), finds the landmarks on the parts, fits the irises, brows, blush and hair to their blueprints (`neutral`, `neutral_hair`), and puts the face together: the base the role images are aligned to |
| `checks.py` | turns the measurements into a verdict with readable problems (`scale`, `alignment`, `tone`, `leak`, `mouth_offset`, `nose_offset`, `content`, `teeth`, `shape`, ...), plus the cross-mouth **relations** (D the most open, F the narrowest, ...) that catch mislabelled mouths |
| `pipeline.py` | the high-level steps: check one candidate, process and cache it, make the automatic layers, normalise, build the set, contact sheets. Results are cached in `.cache/avatars/<name>/`, keyed by file contents and an algorithm `VERSION`. |
| `sprites.py` | packs the base and the layers into `web/sprites/<name>/`: each layer cropped to its changed area, with `manifest.json` describing where each one goes, plus the entry in `web/sprites/index.json` |

### `agent/`: the avatar agent (Node.js 22+, no runtime dependencies)

It automates the decisions a person would otherwise make with `avatarkit`: for each role,
which image to use, or whether to skip it. Then it builds the set and reviews it.
Details: [agent.md](agent.md).

| element | used for |
|---|---|
| `bin/avatar-agent.js` | the command line: `node agent/bin/avatar-agent.js avatars/<name> [--provider ...]` |
| `src/avatar/orchestrator.js` | the fixed flow, in code: status, one task per missing role, `relations --fix`, build, review, redo flagged roles. Writes the records (`agent-runs.jsonl`, `by` in `avatar.json`, `.cache/agent-logs/`). |
| `src/avatar/tools.js` | the tools a provider may call. **Role tasks**: `list_candidates`, `check_candidate`, `accept_candidate`, `skip_role`, optionally `generate_candidate` and `ask_user`. **Review**: `view_sheet`, `flag_role`, `finish_review`. Check and generation budgets are enforced here. |
| `src/avatar/avatarkit.js` | the bridge that runs `python -m avatarkit` and parses its JSON. All image work stays in Python. |
| `src/avatar/hints.js` | guesses from file names ("grin.jpeg", "eyes closed.png"), used only to order candidates. Every candidate is still checked. |
| `src/avatar/rules-policy.js` | the default, offline decision-maker: what a careful person would do with only the automatic checks to go on |
| `src/avatar/prompts.js` | the short prompts for real models |
| `src/avatar/generators.js` | runs an image generator from a command template when no image fits a role (`--gen-cmd`; used with FLUX.1-schnell, section 6) |
| `src/core/` | the provider-neutral agent loop, message types and inline image handling |
| `src/providers/` | `rules` (default, offline), `openai-compatible` (any local chat-completions server: Ollama, llama.cpp, vLLM; `ollama` is a preset; run with Qwen2.5-VL, section 6), `mock` (scripted, for tests) |
| `src/factory.js`, `src/index.js` | turn a provider name into an agent; public API |

### Output

`web/sprites/<name>/`: `base.png`, one PNG per layer, and `manifest.json`. The format
is in [avatar-pipeline.md](avatar-pipeline.md#what-build-writes). It's committed with
the source folder, so the page needs neither Python nor the agent to show the avatar.

---

## 3. Scripts (`scripts/`)

| script | used for |
|---|---|
| `setup.sh` | creates `.venv`, installs `requirements.txt`, downloads the Piper voices (`VOICE`, and every voice an avatar's `voices` names) |
| `run.sh` | starts the server (`HOST`, `PORT`) |
| `build_demo.py` | pre-renders speech for the static demo: calls the server's own `say()` for every line the demo offers and writes `web/demo/`. Rerun after changing the voice, cue code, lines or personas; `--tables` rewrites only `visemes.json` and `voices.json`. |
| `check_sync.py` | measures how far the mouth cues are from the audio on the running server (correlates mouth openness with loudness); used to set `CUE_LEAD`, and to recheck after a voice change |
| `inpaint_crop.py` | the agent's image generator: inpaints one small region with FLUX.1-schnell on stable-diffusion.cpp, by sketching the target shape and refining a zoomed crop. It generated the `elf-gen` avatar's mouths. |
| `vision-server.sh` | starts the agent's vision model: Qwen2.5-VL on llama.cpp's `llama-server`, for the `openai-compatible` provider. Used for the elf set's model-driven runs. |

The models behind these two aren't installed on the VM right now (removed 2026-12-27);
see section 6.

## 4. Tests

| suite | covers |
|---|---|
| `tests/` (`.venv/bin/python -m unittest discover tests`) | `test_visemes`: the phoneme map. `test_checks`: verdicts and relations. `test_brows`: brow finding, the face without brows, the moving brows and a brow bridged across a strand, the `no_brows` check, no base brows left under an expression. `test_eyes`: half-closed eyes. `test_tongue`: the `l` mouth and hiding teeth. `test_gaze`: finding irises and whites, the range, a squint's rest, the eye frames' measures and checks, blink frames over the base's line work, layers with their own alpha. `test_layered`: keying parts off their background, placing a part in a box and fitting one to a shape, the landmarks found on the parts, the cheeks the blush goes on. `test_imaging`: the nose offset. `test_browser_tts`: Piper in the page (`tests/web/say.mjs`, run with node) against the server, the same phonemes and, with the sampling noise off, the same cues (needs `voices/en_US-ljspeech-medium`). |
| `agent/test/` (`cd agent && node --test`) | the agent loop, the openai-compatible provider (with a fake server), avatar units (file-name hints, rules policy, generator templates, made layers), and an integration run of the whole flow on real images |

Publishing: GitHub Pages serves the repository from the `master` branch; the static demo
is `web/`, at https://bwca.github.io/learning_talking-head/web/.

## 5. Files that aren't committed

| path | what it is |
|---|---|
| `.venv/` | Python environment (from `setup.sh`) |
| `voices/` | the downloaded Piper voices (`setup.sh`; `en_US-ljspeech-medium`, for the browser test and `check_sync.py`, by hand: `.venv/bin/python -m piper.download_voices --download-dir voices en_US-ljspeech-medium`) |
| `.cache/avatars/` | transplant cache; safe to delete, it's rebuilt |
| `.cache/agent-logs/` | full transcripts of agent runs |

## 6. Where AI is used

AI has been part of this project at four points. Two are in every avatar; two were the
agent's model-driven parts and built earlier avatars. The current three sets happen to
have been built without them, which doesn't make them less part of the system.

| AI | what it is | what it did |
|---|---|---|
| Image generators | the tools the source images were made with (outside this repo) | every avatar's base face, mouth shapes, closed eyes and expressions; all of the layered `ambiguous` set's parts were made with **MAI Image 2.7 Flash** (Budget tier) |
| **Piper** (`en_US-ljspeech-high`; `en_US-norman-medium` for male voices; `en_US-ljspeech-medium` in the page without the server) | a neural text-to-speech model (VITS, ONNX) | every word the avatar says, and the per-sound timings the lip sync is built on |
| **Qwen2.5-VL 7B Instruct** (Apache-2.0), on llama.cpp | a vision-language model, the agent's decision-maker through the `openai-compatible` provider | on the elf set (2026-12-18) it looked at the candidates and decided: it accepted the wide-open mouth for `mouth_D` ("wide open, fitting the role for a wide 'ah' sound"), the surprised face for `expr_surprised`, and the closed eyes. Its runs shaped the agent: the tool-calling chat template, one thread per core, and forgiving near-miss file names (it asked for `eyes_closed.jpeg` when the file was `eyes closed.jpeg`) |
| **FLUX.1-schnell** (Apache-2.0), on stable-diffusion.cpp | an image-generation model, the agent's generator through `scripts/inpaint_crop.py` | generated **all six mouth shapes** of the `elf-gen` avatar (2026-12-18): from a copy of the elf with every mouth image removed, the agent generated, checked and accepted mouths B to G, a complete avatar in 33 minutes. The sketch-then-refine method in `inpaint_crop.py` came out of those runs |

The rest is ordinary code: the `rules` provider (decisions written as code, the
default), `avatarkit` (image processing), the sound-to-shape table, and the page's
animation. The made layers (`l` mouth, half-closed eyes, the moving brows and irises) are
drawn by code too, not generated.

Qwen and FLUX ran on the development VM's CPU (8 cores). A vision-model turn took about a
minute and a generated mouth about 5, which is why `rules` became the default and the
models the second opinion and the fallback. Their weights and builds were removed from
the VM on 2026-12-27 for disk space; [agent.md](agent.md) has the setups to rebuild them,
and the agent's support for both is unchanged. The `elf` and `elf-gen` sets are in git
history (removed 2026-12-23, with the other early sets).
