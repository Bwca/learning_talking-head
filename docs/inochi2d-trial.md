# Inochi2D trial (December 2026)

> **Update:** the Inox2D path was built and works: Aka and Midori talked in the page (they were
> removed on 2026-12-23; the renderer stays). See [inochi2d-puppets.md](inochi2d-puppets.md).
> The notes below are the evaluation that came first.

Question: could [Inochi2D](https://github.com/Inochi2D) (BSD-2-Clause) replace or extend the
image-layer avatar? It bends a layered drawing with meshes, so mouths, blinks and head turns
move smoothly instead of switching between pictures.

Two things decide it:

1. Can our speech timings drive a puppet?
2. Can it run in our web page?

Nothing from this trial is in the repo except this note. The downloads are in `~/tools/inochi2d/`
(189 MB) and the probe scripts were in `/tmp/i2d/`.

## Summary

| path | drives a puppet from our server | in the browser | status |
|---|---|---|---|
| Inochi Session 0.8.7 (desktop app) | yes, over VMC (OSC/UDP) | no, it's a desktop window | works, but the wrong shape for us |
| inochi2d-ts (Three.js) | no, parameters are unimplemented | static drawing only | dead end (last change 2023) |
| Inochi2D 0.9 nightly, WebAssembly | yes, `in_parameter_set_value` | would need our own WebGL renderer | **blocked**: its allocator can't load a puppet |
| Inox2D (Rust → WebAssembly) | yes, `param_ctx.set(name, value)` | yes, WebGL example included | **built and in use**: [inochi2d-puppets.md](inochi2d-puppets.md) |

Even if the browser part works, **a character of our own still needs layered art and hand
rigging in Inochi Creator**. Neither the image generator nor avatarkit can do that.

## Project state

- The core library is being rewritten for 0.9 (commits through November 2026). It has a new file
  format (INP2) and a renderer-agnostic "draw list" API. It still reads 0.8 puppets and upgrades them.
- The apps lag behind: the latest releases are Creator 0.8.6 (September 2024) and Session 0.8.7
  (September 2024). The repositories were last changed in June 2025 and November 2025.
  Session's README still says it isn't ready for production.
- Inox2D, the official Rust port, is labelled a prototype. It renders the example puppets, but
  not models that use mesh groups.

## The example puppets

Aka and Midori ([example-models](https://github.com/Inochi2D/example-models)) are licensed
CC-BY-4.0: design and rigging by seagetch, credit required. The files are on Git LFS. Their
SHA-256 sums matched the LFS pointers.

Aka has 34 parameters:

- `Mouth:: Shape`: two axes, form × open, with only 2 bindings
- `Eye:: Left/Right:: Blink`
- `Head:: Yaw-Pitch` and `Head:: Roll`
- `Breath`
- about 20 physics parameters for hair, ears and clothes

A two-axis mouth is the usual VTuber rig: open and form, not 8 shapes. Our viseme timings would
map onto it roughly:

| Rhubarb shape | open | form |
|---|---|---|
| A (closed) | low | — |
| D | high | — |
| B, C, E | somewhere between | — |
| F | — | round (narrow) |

Shapes like G (upper teeth on the lower lip) and H (tongue up) don't exist unless the rigger
adds them.

## Details

### Inochi Session 0.8.7

The prebuilt Linux release (free on GitHub) starts on this VM: VMware SVGA3D OpenGL, X11.

Its window couldn't be captured. An X screenshot of an OpenGL window here returns the desktop
behind it, so there are no screenshots. There's also no virtual X server installed (Xvfb), and
installing one would mean a system package.

Tracking inputs compiled into the release (checked in the binary):

- VMC
- OpenSeeFace
- iFacialMocap
- VTube Studio's phone protocol
- Phiz OSC
- LLF

The source also has a simple HTTP "WebHook" input, but it isn't in this build. VMC is OSC over
UDP: `/VMC/Ext/Blend/Val <name> <value>`, then `/VMC/Ext/Blend/Apply`. Our server could send
it in a few lines. The puppet's parameters are bound to those names in Session's UI.

The output is a desktop window meant for capturing in OBS. A web page would need video
streaming, which is heavy for a CPU-only VM.

### inochi2d-ts

It is about 1,450 lines. It loads and draws a puppet, but `Param.apply`, the deform offsets and
the transform offsets all `throw new Error("Not implemented.")`. So it can show a still Aka,
never a talking one.

### Inochi2D 0.9 nightly WebAssembly build

The release is `inochi2d-wasm-release.tar` (3.3 MB, nightly of 2025-09-18).

It imports 10 WASI functions. A stub is enough: logging plus "no files". It exports a C API:

- `in_puppet_load_from_memory`
- `in_puppet_get_parameters`
- `in_parameter_set_value`
- `in_puppet_update` / `in_puppet_draw`
- `in_puppet_get_drawlist`

The host renders the draw lists. That means writing a WebGL renderer with masks and nested
composites, as described in `tech-docs/building-a-renderer.md`.

It is blocked by its memory allocator. `nu_malloc` hands out memory only from the module's
initial ~1.2 MB and never grows it. A 16 KB allocation fails once that area is used. Growing
the memory by hand didn't help, and the debug build behaves the same. Aka is 17.7 MB, so it
can't be loaded.

This needs a fix upstream, or a build from source with the D WebAssembly toolchain.

### Inox2D

`examples/render-webgl` loads a puppet over HTTP, then sets a parameter by name every frame.
The example nods Aka's head with `set("Head:: Yaw-Pitch", …)`. That is exactly the hook our
mouth timings need.

The README says it reads INX and INP files. The example expects `assets/puppet.inp`.

It wasn't built. Building needs the Rust toolchain, the `wasm32-unknown-unknown` target, and
Trunk or wasm-bindgen. Those weren't among the approved downloads.

## Recommendation

To see a puppet talk in our page, build Inox2D's WebGL example. It needs a Rust toolchain:
a few hundred MB to download, about 1 GB installed. Then drive `Mouth:: Shape` from
`/api/say`'s cues. That's a few hours, and it answers how smooth it looks on this VM.

Whether to adopt Inochi2D depends less on code than on art. Each character must be drawn in
separate layers and rigged by hand in Inochi Creator, which is the opposite of the current
"generate flat images, let the agent assemble them" flow.

Until there's a person to rig characters, the cheaper upgrade is to bend our existing image
layers in code: small head tilt, breathing, and blending between mouth frames.
