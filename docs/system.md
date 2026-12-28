# System reference: every element and what it's for

This is the map of the whole project. Each part is listed with what it does and where it
sits in the two flows:

- **Talking (runtime)**: text in, a face that speaks it out.
- **Avatar building (pipeline)**: a folder of images in, a sprite set the page can animate out.

The other docs go deeper on each part; this one says what exists and why. Everything
here is FOSS (licences: [README](../README.md#components-and-licences-all-foss)).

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
          (avatar.js = built-in vector face, sprite-renderer.js = a sprite set)
```

---

## 1. Talking: the runtime

### Server (`server/`, Python, FastAPI + uvicorn)

| element | what it is | used for |
|---|---|---|
| `server/app.py` | the web server | `POST /api/say`: runs Piper on the text, gets the WAV and the phoneme timings, turns them into viseme cues, returns both. `GET /api/visemes`: the sound-to-shape map, for the Mouth test. Serves `web/` with `Cache-Control: no-cache`. |
| Piper TTS (`piper-tts`, voice `en_US-ljspeech-high`) | the speech synthesiser, run in-process on the CPU | speech audio, plus exact per-phoneme durations (alignments). Because the timings come from the synthesiser itself, there's no separate lip-sync analysis step. |
| `CUE_LEAD` (35 ms, in `app.py`) | a constant offset | Piper's alignments run ~35 ms behind its audio; cues are moved earlier by this much. Measured by `scripts/check_sync.py`. |
| `server/visemes.py` | the phoneme-to-mouth-shape table | maps espeak-ng IPA phonemes to the 9 Preston Blair / Rhubarb shapes (`A`–`H`, `X`). Tongue and throat consonants (t d k g n h ...) borrow the neighbouring vowel's shape, and when that vowel is "ah" (`D`) they take `C`, since a consonant doesn't drop the jaw all the way. The reasoning: [mouth-shapes.md](mouth-shapes.md). |
| `server/studio.py` | the studio API | lists avatar folders, serves their source images, and saves the eye/mouth landmarks and crop into `avatar.json`, after checking they make sense (mouth below and between the eyes, crop not too small). It's the only thing the browser can write. |

The endpoints are listed in the [README](../README.md#http-api).

### Browser (`web/`, plain JavaScript, no build step)

| element | what it is | used for |
|---|---|---|
| `index.html`, `style.css` | the main page | text box, Speak, speed slider, Avatar and Expression dropdowns, the Mouth test panel |
| `main.js` | page logic | calls `/api/say`, plays the WAV with Web Audio, feeds the cues and the audio loudness to the face. Loads a sprite set when one is chosen. In **auto** expression mode it picks smile, sad, surprised or angry from keywords in the text. Reads `?avatar=`, `?expr=`, `?pose=`. |
| `avatar.js` | the built-in vector (SVG) face, and the animation state | the mouth is drawn from continuous parameters (open, width, round, teeth, tongue) that ease between shapes. It also owns the idle life every face uses: blinks, gaze, head sway, breathing, brows raised on questions. |
| `sprite-renderer.js` | the sprite-set renderer | draws `web/sprites/<name>/` as stacked image layers. Per frame it shows one mouth layer (the strongest smoothed viseme, held ≥ 45 ms), blink frames (`eyes_half`, `eyes_closed`), `brows_up`, and the expression layers. Skips blinks for the expressions listed in `noBlink`. |
| `mouth-test.js` | the Mouth test panel | holds the face on one sound ("EE: cheese") so you can judge the shape by eye; 🔊 says the word slowly; a timeline of the last sentence's cues. The map comes from `/api/visemes`, so it shows exactly what speech uses. |
| `studio.html` | the landmark studio | the one manual step of the pipeline: click the two eyes and the mouth on the base image (and optionally drag a crop), then save. |
| `guide/` | slide guide | a record of an earlier avatar build, with screenshots. Historical, not instructions. |
| `sprites/` | built avatars | the output of the pipeline (section 2). `sprites/index.json` fills the Avatar dropdown. |

---

## 2. Avatar building: the pipeline

The runbook, step by step: [workflow.md](workflow.md). Which images to make:
[image-checklist.md](image-checklist.md).

### Inputs

| element | what it is | used for |
|---|---|---|
| `avatars/<name>/` | one folder per character | the source images: a neutral **base**, mouth images, closed eyes, optional expressions. Ideally named after their roles (`mouth_C.png`, `eyes_closed.png`, `expr_smile.png`). They can be generated separately; slight differences in hair or clothes are fine, because only small regions are taken from them. |
| `avatars/<name>/avatar.json` | that avatar's recipe | name, base file, landmarks (eye and mouth points), crop, optional `persona` (name and lines for the page to offer), and per role the chosen file (or a skip) and who chose it (`by`). It holds everything needed to rebuild the avatar from its images. Read and written by `avatarkit/config.py`. |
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
| `brows_up` | brows | always made | brows raised on questions. Made from the base by `lift_brows`; no image is needed. |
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
| `imaging.py` | the image work. **Geometry**: the region ellipses, sized from the eye distance. **Alignment**: scale, shift and sub-pixel refinement of each image onto the base. **Transplant**: copies only the changed pixels of one region onto the base, with feathered edges, matching the skin tone and guarding the brows. **Measurements**: mouth openness, width, teeth. **Makers and repairs**: `lift_brows`, `half_close_eyes`, `raise_tongue`, `hide_teeth`, `find_brows`, `brow_guard`. |
| `checks.py` | turns the measurements into a verdict with readable problems (`scale`, `alignment`, `tone`, `leak`, `mouth_offset`, `content`, `teeth`, `shape`, ...), plus the cross-mouth **relations** (D the most open, F the narrowest, ...) that catch mislabelled mouths |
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
| `src/avatar/generators.js` | optional: runs an image generator from a command template when no image fits a role |
| `src/core/` | the provider-neutral agent loop, message types and inline image handling |
| `src/providers/` | `rules` (default, offline), `openai-compatible` (any local chat-completions server: Ollama, llama.cpp, vLLM; `ollama` is a preset), `mock` (scripted, for tests) |
| `src/factory.js`, `src/index.js` | turn a provider name into an agent; public API |

### Output

`web/sprites/<name>/`: `base.png`, one PNG per layer, and `manifest.json`. The format
is in [avatar-pipeline.md](avatar-pipeline.md#what-build-writes). It's committed with
the source folder, so the page needs neither Python nor the agent to show the avatar.

---

## 3. Scripts (`scripts/`)

| script | used for |
|---|---|
| `setup.sh` | creates `.venv`, installs `requirements.txt`, downloads the Piper voice (`VOICE`) |
| `run.sh` | starts the server (`HOST`, `PORT`) |
| `check_sync.py` | measures how far the mouth cues are from the audio on the running server (correlates mouth openness with loudness); used to set `CUE_LEAD`, and to recheck after a voice change |
| `make_sprites.py` | the older route: variants inpainted on the base with pixel-identical framing, diffed directly. Superseded by `avatarkit`. |
| `inpaint_crop.py` | optional: inpaints one small region with stable-diffusion.cpp by working on a zoomed crop; a generator for the agent |
| `vision-server.sh` | optional: starts a local vision model (llama.cpp + Qwen2.5-VL) for the agent's `openai-compatible` provider |

The two optional tools aren't installed on the development VM (removed 2026-12-27);
[agent.md](agent.md) has the steps to set them up again. The default flow needs neither.

## 4. Tests

| suite | covers |
|---|---|
| `tests/` (`.venv/bin/python -m unittest discover tests`) | `test_visemes`: the phoneme map. `test_checks`: verdicts and relations. `test_brows`: brow finding and lifting. `test_eyes`: half-closed eyes. `test_tongue`: the `l` mouth and hiding teeth. |
| `agent/test/` (`cd agent && node --test`) | the agent loop, the openai-compatible provider (with a fake server), avatar units (file-name hints, rules policy, generator templates, made layers), and an integration run of the whole flow on real images |

## 5. Files that aren't committed

| path | what it is |
|---|---|
| `.venv/` | Python environment (from `setup.sh`) |
| `voices/` | the downloaded Piper voice (`setup.sh`) |
| `.cache/avatars/` | transplant cache; safe to delete, it's rebuilt |
| `.cache/agent-logs/` | full transcripts of agent runs |
