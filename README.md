# just a talking head

A 2D talking avatar (think "virtual HR interviewer") built only from FOSS.
Type text → the avatar says it with lip sync, blinks, gaze, breathing and head motion.
No LLM yet, that's the next step.

## Run

```bash
scripts/setup.sh          # venv, deps, voice model, Rhubarb (optional fallback)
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

## Components and licences (all FOSS)

| Part | Licence |
|---|---|
| [piper-tts](https://github.com/OHF-voice/piper1-gpl) | GPL-3.0 |
| Voice `en_US-ljspeech-high` (LJ Speech dataset) | public domain data |
| onnx / onnxruntime | Apache-2.0 / MIT |
| FastAPI / uvicorn | MIT / BSD-3 |
| [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) (downloaded by setup, not used yet; fallback for audio without alignments) | MIT |
| Avatar art and code in this repo | yours |
