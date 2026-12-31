# Avatar agent

`agent/` is a provider-agnostic agent that turns a folder of face images into a sprite
avatar. It does the back-and-forth a person would otherwise do with
[`avatarkit`](avatar-pipeline.md):

- for each role, find a candidate image and check it
- compare the candidates, accept one or give up
- build the avatar, look at the result, redo whatever looks wrong

Every step goes through the same tools, whether the "model" is an offline rule set or a
local vision LLM.

```sh
node agent/bin/avatar-agent.js avatars/female              # offline, no model needed
node agent/bin/avatar-agent.js avatars/female --provider ollama   # local vision model
```

Node 22+, no npm dependencies at runtime (TypeScript is only for the optional type check). It calls `python -m avatarkit` for all image work, so the
project's `.venv` must exist (see the README).

The whole process, from images to a committed avatar, is in [workflow.md](workflow.md).

## What it does

```
status ─┬─> role task for each missing role ──> mouth set check ──> build ──> review ──> redo flagged roles ──> rebuild
        │   (fresh agent, own budget,          (swap mouth images              (agent looks    (without the rejected
        │    retried if it doesn't decide)      between roles if                at the sheet)    image)
        │                                       that fixes the set)
        └─ landmarks missing? stop: set them in studio.html first
```

The **flow is code** (`src/avatar/orchestrator.js`). It decides:

- which roles to fill: by default every missing required role, then the optional ones
- the budgets, retries and order
- when to build and review

The **model makes the judgement calls**, through tools: which image to try, whether a
result looks right, and whether to accept or give up. This split keeps small local
models on track. Each role is a short, separate task with a few tools, not one long
conversation.

Each role task gets a fresh agent with these tools:

| tool | what it does |
|---|---|
| `list_candidates` | images in the folder, most likely first (by file name), plus a contact sheet of their faces |
| `check_candidate` | align, cut out, run the checks; returns PASSED/FAILED, problems, measurements and a preview (base, candidate, result) |
| `generate_candidate` | only with `--gen-cmd`: redraw the role's region of the base with an image generator |
| `ask_user` | only with `--ask`: ask you a question in the terminal |
| `accept_candidate` | **final**: use a checked image that passed. Written to `avatar.json` with the reason. |
| `skip_role` | **final**: nothing usable. Optional roles are recorded as skipped. Required ones stay missing, so the next run tries again. |

The review task gets `view_sheet`, `flag_role` and `finish_review` (**final**). Flagged
roles are unassigned and redone once, without the flagged image. The reviewer's reason
is passed on to the redo.

### Guard rails (in code, not left to the model)

- **Budgets.** `--checks` (default 6) and `--generations` (default 2) per role. When one
  runs out, the tool tells the model to decide.
- **Only checked, passing images can be accepted.** `accept_candidate` refuses anything
  else, and the model is told why.
- **Terminal tools.** A role task ends only when the model calls `accept_candidate` or
  `skip_role`. A text reply instead gets up to two reminders. If the turn limit runs
  out, the role is retried once with a "be decisive" note (`attempts`), then reported
  as unfinished.
- **Tool errors are returned to the model**, never thrown, so it can correct itself:
  a wrong file name, an over-budget call or bad JSON arguments.
- **Mouth set check.** Each image is checked on its own, but some mistakes only show
  across the set: the image editor's `mouth_D.jpg` and `mouth_E.jpg` were labelled the
  wrong way round, each passed, and the rules policy accepted both by name. After the
  roles are filled (and after mouths are redone in review), `avatarkit relations --fix`
  tries swapping images between pairs of mouth roles. It keeps the swap that removes the
  most relation warnings (D the most open, F the narrowest...; see
  [avatar-pipeline.md](avatar-pipeline.md), "Checks"), only if both images still pass in
  their new roles, and repeats while that helps. It only moves the agent's own
  assignments (notes starting `agent:`); images you assigned by hand stay. Swaps and
  warnings that remain are printed and written to the log.
- **Persistent state.** Every decision is in `avatar.json`, so a second run only does
  what's left. To redo a role, use `--roles mouth_C --redo`.

### Output

```
[mouth_D] start
[mouth_D] list_candidates({}) -> Candidates for mouth_D:
[mouth_D] check_candidate({"file":"mouth_D.jpeg"}) -> mouth_D.jpeg for mouth_D: PASSED with no warnings
[mouth_D] accept_candidate({"file":"mouth_D.jpeg","reason":"..."}) -> Accepted mouth_D.jpeg for mouth_D.
...
Built web/sprites/female: 20 layers
Review: nothing flagged
Avatar is complete.
```

### Records: which provider decided what

Three records, from lasting to detailed:

- **`avatars/<name>/agent-runs.jsonl`**, kept with the images and committed with them: one
  line per run with the run id and time, `provider`, `model`, `server` (the URL for
  `ollama` / `openai-compatible`), whether vision was on, the generator, budgets, the roles
  planned, each role's outcome, mouth swaps, layers the build made itself (`made`: raised
  brows, an `l` mouth from C, half-closed eyes), roles flagged in review, the number of layers
  built, whether the avatar is complete, the code it ran on (`git` commit, uncommitted
  changes in `avatarkit/` or `agent/`, avatarkit's cache `VERSION`) and the path of the
  detailed log.
- **`avatar.json`**: each assignment or skip the agent writes has `"by": {"provider",
  "model", "run"}`, the run matching a line in `agent-runs.jsonl`. Assignments without
  `by` were made by hand (`avatarkit assign`).
- **`.cache/agent-logs/<time>.jsonl`**: every event of a run, every tool call and the
  model's text. Its first line names the run, avatar and provider. `.cache` isn't
  committed and may be cleared; `agent-runs.jsonl` is what stays. Previews the model saw
  are in `.cache/avatars/<name>/agent/`.

`avatars/female/agent-runs.jsonl` starts with the set's first run, reconstructed from its
detailed log, and a line recording the decisions made by hand afterwards; the third line is
the run that redid `mouth_H` once the build could make it.

## Providers

The agent core is the same as in a plain tool-calling agent. An abstract `Agent`
(`src/core/agent.js`) runs the loop. Each provider subclass implements three hooks that
translate to and from its API:

- `addUserMessage(text, images)`
- `callModel()`
- `addToolResults(results)`

`src/factory.js` maps provider names to classes.

| provider | what it is |
|---|---|
| `rules` (default) | An offline policy in code (`src/avatar/rules-policy.js`). No model, no network. |
| `ollama` | Ollama's OpenAI-compatible API, by default at `http://localhost:11434/v1` (`OLLAMA_BASE_URL`). |
| `openai-compatible` | Any chat-completions server: llama.cpp `llama-server`, vLLM, LocalAI, ... Needs `--base-url` (or `AGENT_BASE_URL`), plus `AGENT_API_KEY` if the server wants one. |
| `mock` | A scripted replay, for tests. |

### The rules provider

The rules provider works through the same loop and tools, reading the structured check
results instead of images:

1. It checks likely candidates first and accepts the first one that passes with no
   warnings.
2. If a file named after the role (`mouth_C.jpeg` for `mouth_C`) passes, it takes that one,
   warnings or not: the warnings are heuristics, and whoever named the file has seen it.
   (On the first bald-dude set, `mouth_G.jpeg` measured "cleaner" as C than `mouth_C.jpeg` did.)
3. Otherwise, if every pass had warnings, it takes the one with the fewest warnings,
   but only for a required role, or if the image was generated for it. An optional role
   (`mouth_G`, `mouth_H`, `eyes_half`, expressions) is skipped instead: the page falls back
   to a neighbouring shape, and a wrong image is worse than that. (On a from-scratch run of
   the `female` images without an `l` mouth, `mouth_H` took the surprised face's mouth
   with a `shape` warning; the mouth set check then moved it into `mouth_D`.)
4. For mouth and eye roles it also tries unnamed images. Their content can be measured
   (how open the eyes are; how open and wide the mouth is, and whether teeth show).
   Images named after another role (`expr_surprised.jpg`, `mouth_D.jpg`) are left to
   that role.
5. Expressions and raised brows need a file name hint ("grin.png", "sad.jpg"),
   because rules can't tell a smile from a frown. So does `no_brows` ("no_brows.jpg",
   "browless.png"); its check then rejects an image that still shows brows.

On the elf images (removed on 2026-12-23), the rules provider reproduced the hand-picked set. With all files
renamed to `img00.jpeg` … `img17.jpeg`, it still filled all eight mouth and eye roles
correctly, in about 40 s on CPU.

### Vision models

A vision model adds the judgement that measurements can't give:

- matching expressions without name hints
- noticing artefacts
- reviewing the finished sheet

Images are sent as data URLs. Images returned by tools go in a user message right after
the tool results, because the chat-completions format has no images in tool messages.
Only the newest two image messages are kept (`settings.keepImages`), since each image
costs a lot of prompt time on CPU.

FOSS vision models that work with this (check the licence of the exact model and size
you download; it can differ between sizes of the same family):

| model | licence | Ollama tag |
|---|---|---|
| Qwen2.5-VL 7B Instruct (default for `ollama`) | Apache-2.0 | `qwen2.5vl:7b` |
| Qwen3-VL 8B Instruct | Apache-2.0 | `qwen3-vl:8b` |

On a CPU-only machine, expect tens of seconds to minutes per turn with images. `rules`
is the fast path; a vision model is worth it for expressions and the final review.

Small models sometimes write a tool call as JSON text instead of using the tool API. The
provider recognises `{"name": ..., "arguments": ...}` replies and treats them as calls.
Invalid argument JSON becomes `{}`, which produces a readable tool error.

Text-only models work with `--no-vision`. They then judge only from the check text and
measurements, much like the rules provider.

File names the model gets slightly wrong (`eyes_closed.jpeg` for `eyes closed.jpeg`:
case, spaces, `_` and `-`) are matched to the real file when exactly one matches.
Otherwise the error lists the closest names, and no check budget is spent.

### Running a local vision model (tested setup)

Both setups below were used for real avatars: Qwen2.5-VL made the elf set's decisions,
and FLUX.1-schnell generated all six of `elf-gen`'s mouths
([system.md, "Where AI is used"](system.md#6-where-ai-is-used)). Their builds and weights
were removed from the development VM on 2026-12-27 for disk space. The steps rebuild
them, into the paths the scripts expect by default (`~/tools/...`, `~/models/...`).

This is the setup used on the development VM (CPU only, 8 cores exposed as 16 vCPUs,
26 GB RAM). Everything in it is FOSS:

- [llama.cpp](https://github.com/ggml-org/llama.cpp) `llama-server` (MIT), built from
  source
- Qwen2.5-VL-7B-Instruct (Apache-2.0), in the GGUF files from
  [ggml-org/Qwen2.5-VL-7B-Instruct-GGUF](https://huggingface.co/ggml-org/Qwen2.5-VL-7B-Instruct-GGUF)

```sh
# build (cmake from pip if the system has none: python3 -m venv v && v/bin/pip install cmake ninja)
git clone --depth 1 https://github.com/ggml-org/llama.cpp ~/tools/llama.cpp
cd ~/tools/llama.cpp && cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF
cmake --build build --target llama-server -j8

# model: 4.7 GB + 0.85 GB; compare sha256 with the Hugging Face file pages
mkdir -p ~/models/qwen2.5-vl-7b && cd ~/models/qwen2.5-vl-7b
for f in Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf; do
  curl -L -C - -o $f https://huggingface.co/ggml-org/Qwen2.5-VL-7B-Instruct-GGUF/resolve/main/$f
done

# run it (paths, port and threads can be overridden; see the script)
scripts/vision-server.sh

node agent/bin/avatar-agent.js avatars/mychar --provider openai-compatible \
  --base-url http://127.0.0.1:8081/v1 --model qwen2.5-vl-7b
```

Lessons learned on this machine:

- **Threads: one per physical core.** `-t 8` generated 4.7 tokens/s; `-t 16` (every
  hardware thread) gave 0.9. VMs often show threads as cores, so the script defaults to
  half of `nproc`.
- **Use the Qwen2.5 tool-calling chat template.** The template inside the VL GGUF
  doesn't declare tools, so the model writes the tool name as plain text instead of
  calling it. `--chat-template-file models/templates/Qwen-Qwen2.5-7B-Instruct.jinja`
  (shipped with llama.cpp) gives proper `tool_calls`.
- **Don't build while the model runs.** A parallel compile plus the loaded model ran the
  VM out of memory once. Build with `-j` at most the core count, with the server stopped.
- **Speed.** A turn with one image is roughly a minute (prompt processing about 20
  tokens/s), so a role usually takes 3–6 minutes. Use `rules` for the bulk and the
  vision model where judgement is needed, e.g. `--roles expr_thinking,expr_surprised`.

## Generating missing images

With `--gen-cmd`, a role with no usable image can get new candidates from any inpainting
tool. The agent writes a mask of the role's region and runs your command. The
placeholders are:

| placeholder | value |
|---|---|
| `{base}` | the base image |
| `{mask}` | white where the role's region should be redrawn |
| `{prompt}` | the avatar's `style` plus the model's description of the region |
| `{out}` | the PNG to write, in the avatar folder (`gen_<role>_....png`) |
| `{seed}`, `{width}`, `{height}`, `{role}` | the obvious |

The command runs **without a shell**, so nothing in a prompt can run commands. Quote
arguments in the template as you would in a shell. Inpainting keeps hair, clothes and
framing identical to the base, so generated candidates align much better than
separately generated images.

The role descriptions name sounds ("as when saying 'oh'"). Image models draw quoted
words as text in the picture: the first test produced a mouth with "oh." written in
it. So `generate_candidate` drops "as when saying ..." clauses and quoted words before
building `{prompt}` (`imagePrompt` in `src/avatar/tools.js`).

### Tested setup: stable-diffusion.cpp + FLUX.1-schnell

Everything here is FOSS:

- [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) (MIT), built
  from source; the binary is `sd-cli`.
- FLUX.1-schnell (Apache-2.0), 10.4 GB in total. Compare each file's sha256 with its
  Hugging Face page.

| file | from | size |
|---|---|---|
| `flux1-schnell-q4_0.gguf` | `leejet/FLUX.1-schnell-gguf` | 6.9 GB |
| `t5-v1_1-xxl-encoder-Q4_K_M.gguf` | `city96/t5-v1_1-xxl-encoder-gguf` | 2.9 GB |
| `clip_l.safetensors` | `comfyanonymous/flux_text_encoders` | 0.25 GB |
| `ae.safetensors` | `Comfy-Org/Lumina_Image_2.0_Repackaged` (`split_files/vae/`)\* | 0.34 GB |

\* This copy is byte-identical (same sha256) to the one in `black-forest-labs/FLUX.1-schnell`,
which needs a Hugging Face login.

```sh
git clone --depth 1 --recursive https://github.com/leejet/stable-diffusion.cpp ~/tools/stable-diffusion.cpp
cd ~/tools/stable-diffusion.cpp && cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target sd-cli -j6     # not with a model server running: RAM
# put the four files in ~/models/flux1-schnell/
```

`scripts/inpaint_crop.py` wraps `sd-cli` for the agent. Inpainting the whole 768×768
image took 20 minutes and gave a smudge, because the mouth is a tiny part of the
picture. The wrapper instead:

1. **Sketches the target mouth** (with `--sketch ROLE`, for mouth roles). It paints a
   rough opening of the right size and shape for the viseme over the closed mouth.
   Sizes are in eye distances, from the landmarks in `avatar.json`. Without a sketch,
   the model has to invent the mouth: at low strength it keeps the closed mouth, at
   high strength it draws one in its own style. With a sketch, moderate strength
   refines the shape in the base's style.
2. Crops a square around the mask and scales it to 512×512.
3. Inpaints that, with "extreme close-up detail of one face" before the prompt. The
   style prompt describes the whole character, and at strength 0.75 the model drew a
   tiny complete elf face where the mouth should be.
4. Shifts the colour to match the base in a ring around the mask. The model drifts,
   which otherwise shows as a pale square.
5. Pastes it back through a feathered mask.

The memory cap (`systemd-run ... MemoryMax`) makes a runaway run get killed instead of
freezing the machine.

```sh
node agent/bin/avatar-agent.js avatars/mychar --roles mouth_E --redo --generations 2 \
  --gen-cmd "systemd-run --user --scope -q -p MemoryMax=14G -p MemorySwapMax=0
             $PWD/.venv/bin/python $PWD/scripts/inpaint_crop.py --base {base} --mask {mask}
             --out {out} --prompt {prompt} --seed {seed} --pad 2.2 --sketch {role}"
```

Findings on the elf, on the development VM (8 cores, CPU only). The elf and the first
bald-dude set below were removed on 2026-12-23; the findings are kept for the record.

| setup | time | result |
|---|---|---|
| whole image, strength 0.85 | 20 min | smudge where the mouth was |
| crop, strength 1.0, prompt quoting 'oh' | 8.5 min | huge glossy mouth with "oh." written inside |
| crop, strength 0.8 | 8.5 min | pouty glossy lips and a pale square. Passed every check, wrong style |
| crop + colour match, strength 0.7 | 7 min | kept the closed mouth. Check failed: not open |
| sketch + crop, strength 0.45 / 0.6 | 4.5 / 5.5 min | good: anime-style open mouth matching the hand-made set, clean checks |
| sketch + crop, strength 0.75 | 7 min | a tiny whole face in the mouth. Only a shape warning |
| sketch + crop, strength 0.55 (default), all six mouths | about 5 min each | all six pass with no warnings and look right; F comes out nearly closed |

End to end: on a copy of the elf with every mouth image removed (base, eyes, angry and
sad left), the agent (`rules` provider, `--generations 2`) generated, checked and
accepted all six mouth shapes on the first try, each with no warnings. It took
33 minutes and the result was a complete avatar.

Checking each sound by eye (the page's mouth test) caught one wrong shape. The sketch
for `mouth_G` (f, v) was the same as `mouth_B`'s, so FLUX drew a grin. It now sketches
only the upper teeth, resting on a lower lip pushed up over them. The shape check of the
time, calibrated on the hand-made elf's wider G, called the result "more like C" (a
warning only); checks now compare a set's mouths with each other instead.

On a second avatar (the first bald-dude set: separately drawn, with weak G and E and no H), the same method was run by hand for those three shapes, with 3–4 seeds each:

| shape | tries | good | the others |
|---|---|---|---|
| G (f, v) | 3 | seed 2 | too faint; nearly closed (check: "looks closed") |
| E (aw) | 4 | seed 4 (no warnings) | nearly closed; a dark blob with a stray line above it (twice) |
| H (l) | 4 | seed 4 (no warnings) | no upper teeth and a doubled lower lip; tongue sticking out over the lip; a blob |

Fixes that came out of it:

- His closed lips are wider than the elf's. The sketch now paints out a band along the
  whole lip line (to 44 k), and the mouth layer replaces that band outright
  (`mouth_layer_mask`, to 50 k). Before, the old line's ends showed as dashes beside the
  new mouth.
- FLUX also redrew the nose tip, and the soft edge of the layer let it through as a
  smudge. The generator now pastes nothing above 17 k over the mouth, fading in to 13 k.
  The tallest sketch (D) starts about 12 k above the mouth, so this can't go lower.
- Two results had a 2 px dot beside a mouth corner and a faint mark under the nose
  (inside the 13–17 k fade). They were painted over with the base's pixels before assigning.

Pick by eye: the checks passed some of the failures above, or only warned about them.

Used memory rises by about 4.5 GB while generating. The weights are memory-mapped, so
they sit in the page cache.

The measurement checks catch wrong shapes and sizes. Style and nonsense (a face inside
a mouth) need eyes: use a vision model with generation, or look at the previews before
accepting.

Generated files are checked like any other candidate before they can be accepted.

## Command line

```
node agent/bin/avatar-agent.js FOLDER [options]

  --provider NAME     rules | ollama | openai-compatible (default rules)
  --model NAME        model for the provider
  --base-url URL      server URL
  --no-vision         don't send images
  --roles A,B         only these roles (default: every missing role)
  --redo              with --roles: redo them even if already assigned
  --required-only     skip missing optional roles
  --checks N          check budget per role (default 6)
  --generations N     generation budget per role (default 2; needs --gen-cmd)
  --gen-cmd CMD       generator command template
  --no-review         skip the final review
  --no-build          only fill roles
  --sprites-dir DIR   build into DIR/<name>/ instead of web/sprites/
  --max-turns N       per agent run (default: budget + 6, at least 12)
  --temperature T
  --ask               let the agent ask you questions
  --quiet / --json    less output / summary as JSON
```

Typical sessions:

```sh
# a new character
mkdir -p avatars/mychar && cp ~/Downloads/*.png avatars/mychar/
.venv/bin/python -m avatarkit init avatars/mychar --name mychar --base neutral.png
# open http://localhost:8000/studio.html and click the eyes and mouth
node agent/bin/avatar-agent.js avatars/mychar

# the mouth looks off: redo it with a vision model, allowing more checks
node agent/bin/avatar-agent.js avatars/mychar --roles mouth_C --redo --provider ollama --checks 10
```

## Code layout

```
agent/
  bin/avatar-agent.js          command line
  src/core/                    Agent loop, types (images, terminal tools), image reading
  src/providers/               rules, mock, openai-compatible (+ ollama preset)
  src/factory.js               provider name -> Agent
  src/avatar/
    avatarkit.js               runs python -m avatarkit, parses its JSON
    tools.js                   role and review tools, budgets
    hints.js                   file-name hints
    rules-policy.js            the offline policy
    prompts.js                 system prompts and task texts
    generators.js              --gen-cmd
    orchestrator.js            the flow
  test/                        node --test
```

**Adding a provider.** Write an `Agent` subclass in `src/providers/` that implements
the three hooks, and register it in `src/factory.js`. Nothing else changes.

**Adding a tool.** Add an object with `name`, `description`, `parameters` (JSON Schema)
and `run` to `src/avatar/tools.js`. `run` returns text, or `{text, images, data}`. Set
`terminal: true` if a successful call should end the task.

## Tests

```sh
cd agent && node --test
```

The tests cover:

- the loop: terminal tools, reminders, tool errors, budgets
- the OpenAI-compatible wire format, including images, against a fake local server
- the rules policy
- two end-to-end runs on a copy of `avatars/female`: filling roles, building and
  reviewing; and the mouth set check swapping the editor's mislabelled D and E. They are
  skipped when those images or `.venv` are missing.

`npm run typecheck` needs `npm install` first, for `typescript` and `@types/node`.

### `female`: the `l` mouth (`mouth_H`), 2026-12-23

The online editor used for this set couldn't draw a raised tongue tip without the tongue
sticking out. Three FLUX runs (`--sketch mouth_H`, strength 0.55, seeds 11, 23, 37, about
5 minutes each) all came out in a different style: hard grey outlines round the lips, unlike
the set's soft lineless mouths. Claude then painted a tongue tip into `mouth_C.jpg` with a
one-off script, in the colour of its own tongue, reaching up to the upper teeth. That
worked so well that it became a pipeline step (`raise_tongue`, 2026-12-24). Without an
`l` image, the build now makes H from C for every set, and `female` uses that instead of
the painted file. When a set has its own style, editing a neighbouring mouth beats
generating one.

