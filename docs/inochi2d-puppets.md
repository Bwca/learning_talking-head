# Inochi2D puppets in the page

Besides the vector face and the image sets, the page can show an
[Inochi2D](https://github.com/Inochi2D) puppet. Unlike the image sets, which switch
between mouth pictures, a puppet bends a layered drawing with meshes:

- the mouth opens and changes shape continuously
- blinks close the eyelids
- the head turns and tilts
- the hair swings with physics

> **2026-12-23:** the example puppets (Aka and Midori) were removed along with all image
> sets, to start over with a fresh face. `web/puppets/index.json` is empty. The renderer
> and this page stay; "Adding a puppet" below shows how to bring one back.

A listed puppet shows as **<name> (Inochi2D)** in the Avatar menu, or at
`http://localhost:8000/?avatar=puppet:<name>`.

## Adding a puppet

Put the `.inx` or `.inp` file in `web/puppets/` (git-ignored, as puppets are large) and add an
entry to `web/puppets/index.json`. This is the one Aka had:

```json
[
  {
    "name": "aka",
    "file": "Aka.inx",
    "credit": "Aka by seagetch (design and rigging), CC-BY-4.0",
    "licenseURL": "https://creativecommons.org/licenses/by/4.0/",
    "camera": { "x": 67, "y": 1560, "height": 1500 },
    "persona": { "name": "Aka", "lines": ["Hello! I'm Aka. Welcome to the shrine."] }
  }
]
```

`camera` is the centre of the view and the visible height, in puppet units; find them with
`web/puppet/test.html?p=<file without .inx>&x=…&y=…&s=…`. Aka and Midori were downloaded from
`https://media.githubusercontent.com/media/Inochi2D/example-models/main/<name>.inx`
(SHA-256 `dbf82ffb…81e0f` and `bfa33997…c870a`).

## How it works

```
speech cues ─► Avatar (web/avatar.js) ─► smoothed mouth {open, width, round, press},
                                         blink, gaze, breath, head motion
                     │
                     ▼
            PuppetRenderer (web/puppet-renderer.js) ─► puppet parameters
                     │
                     ▼
            PuppetView (puppet-wasm/, Inox2D in WebAssembly) ─► WebGL2 canvas
```

- **`puppet-wasm/`** is a small Rust crate around [Inox2D](https://github.com/Inochi2D/inox2d),
  the official Rust port of Inochi2D (BSD-2-Clause), pinned to commit `d4dd9dd`. It exposes
  one class:

  ```js
  const view = new PuppetView(canvas, bytes);   // parse .inx/.inp, set up WebGL2
  view.set_param('Mouth:: Shape', form, open);   // false if the puppet has no such parameter
  view.set_camera(x, y, scale);
  view.resize(w, h);
  view.frame(dt);                                 // apply parameters, step physics, draw
  ```

  The build output, `web/puppet/pkg/` (770 KB of wasm plus JS glue), is committed, so the
  page works without Rust.
- **`web/puppet-renderer.js`** has the same interface as the image renderer: `render(state)`
  is called every frame. It maps the shared animation state onto the rig's parameters:

  | state | parameter |
  |---|---|
  | mouth `open`, `press` | `Mouth:: Shape` y (open) |
  | mouth `width`, `round`, smile | `Mouth:: Shape` x (form: 0 frown, 0.5 neutral, 1 smile) |
  | blink | `Eye:: Left/Right:: Blink` |
  | gaze | `Eye:: Left/Right:: Move`, a little head yaw |
  | head motion, roll | `Head:: Yaw-Pitch`, `Head:: Roll`, a little `Body:: Yaw-Pitch` |
  | breathing | `Breath` |

  The mouth test works with it: held sounds show the puppet's version of each shape.
- **`web/puppets/index.json`** lists the puppets, with this for each one:
  - the file
  - the credit line, shown on the stage
  - the camera (centre and visible height, in puppet units)
  - a persona with preset lines

  The `.inx` files themselves are git-ignored.

## The example puppets

[Aka and Midori](https://github.com/Inochi2D/example-models) are by seagetch (design and
rigging), licensed **CC-BY-4.0**. They can be used and shared with credit, which the stage
shows. They were used to build and test this, and have since been removed.

Both use the same parameter names (`Mouth:: Shape`, `Eye:: Left:: Blink`,
`Head:: Yaw-Pitch` …), which are the usual Inochi2D rig. A puppet with other names needs a
different mapping in `puppet-renderer.js`.

The mouth has two axes, open and form, not our 8 shapes. The cues still drive it: wide
sounds lean to the smile side, rounded ones (oo, oh) narrow it, and m, b, p close it. Shapes
the rig doesn't have (upper teeth on the lower lip for f/v, the tongue for l) can't show.

## Performance

Measured in headless Chrome with software WebGL (SwiftShader) on this CPU-only VM:

| step | time |
|---|---|
| parse a 17.7 MB puppet and upload its textures | about 0.8–1 s |
| one frame (apply parameters, physics, draw) | about 1.2–1.5 ms |

A real browser with the VM's GPU driver should be faster.

## Known issues

- Inox2D skips a parameter whose value is exactly (0, 0), so the puppet falls back to its
  drawn pose (an open mouth, for Aka). The renderer keeps values just off zero.
- Inox2D's physics panics on a negative time step; the wrapper clamps steps to 0–0.1 s.
- Aka shows a faint orange shape above her head ornament. This looks like a rendering
  difference in Inox2D, which is a prototype and doesn't yet support every feature (mesh
  groups, for example).
- WebGL warns `texParameter: invalid parameter` while loading; rendering is unaffected.

## Rebuilding the wasm module

```sh
# once, in ~/.cargo and ~/.rustup (about 720 MB):
#   rustup (minimal profile) with the wasm32-unknown-unknown target
#   cargo install wasm-bindgen-cli --version 0.2.130 --locked   # must match Cargo.lock
puppet-wasm/build.sh        # cargo build (6 jobs, niced) + wasm-bindgen into web/puppet/pkg/
```

`web/puppet/test.html` is a bare test page with sliders for open, form, blink and yaw. It takes
`?p=Midori&x=67&y=1640&s=0.6` to pick the puppet and camera.

## Your own puppet

A character of our own would need:

1. **Layered art.** For a head that means roughly 15–20 layers:
   - face and nose
   - eye white, iris, lids and lashes for each eye
   - brows
   - upper lip, lower lip, mouth inside, teeth, tongue
   - front hair, back hair, ears
2. **A rig made in Inochi Creator**, the official app (BSD-2-Clause). Meshes are placed on the
   layers, and each parameter (open, form, blink, head turn) gets keyed deformations.

Neither step is automated yet. Splitting a flat generated image into layers and painting the
hidden parts (the eyeball under the lids, the inside of the mouth) could reuse avatarkit's
landmarks and the FLUX repainting. For a head-only rig, a simple puppet could also be generated
in code. See [inochi2d-trial.md](inochi2d-trial.md) for the evaluation that led here.
