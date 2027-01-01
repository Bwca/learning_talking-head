"""Talking-head demo server: text -> Piper TTS audio + timed viseme cues."""

from __future__ import annotations

import base64
import io
import os
import threading
import time
import wave
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from piper_tts import PiperVoice, SynthesisConfig

from .studio import router as studio_router
from .visemes import (MERGE_NEXT, MERGE_PREV, NEUTRAL, PHONEME_TO_VISEME, REST, SOFTER, VOWEL_SHAPES,
                      alignments_to_cues)

ROOT = Path(__file__).resolve().parent.parent
VOICE = os.environ.get("VOICE", "en_US-ljspeech-high")
SENTENCE_PAUSE = 0.3  # seconds of silence between sentences
# Piper's phoneme alignments run behind its audio by a constant ~35 ms (measured by
# correlating mouth openness with the audio envelope over 8 sentences: 25-55 ms,
# median 35, no drift within a sentence). Cues are moved earlier by this much; the
# page then adds its own small lead, as animators do.
CUE_LEAD = 0.035
# per voice where it differs (scripts/check_sync.py --voice NAME measures it): Norman's
# cues lag less (with 35 ms they came 18 ms early, median of 6 sentences: 0-30); the
# medium LJ Speech voice (the page's, without the server) more: 18 ms late with 35.
CUE_LEADS: dict[str, float] = {"en_US-norman-medium": 0.017, "en_US-ljspeech-medium": 0.053}
# The voice the page uses for each voice when it speaks without the server (Piper in
# the browser, web/tts.js): a "high" voice takes twice as long as it speaks there, the
# "medium" one of the same speaker a quarter (one thread, measured on the dev VM).
BROWSER_VOICES: dict[str, str] = {"en_US-ljspeech-high": "en_US-ljspeech-medium"}

VOICES_DIR = ROOT / "voices"
_voices: dict[str, PiperVoice] = {}
voice_lock = threading.Lock()  # onnxruntime sessions are shared; serialise requests


def installed_voices() -> list[str]:
    """The Piper voices in voices/ (an avatar can offer several, "voices" in avatar.json)."""
    return sorted(p.name[:-5] for p in VOICES_DIR.glob("*.onnx"))


def get_voice(name: str | None) -> tuple[str, PiperVoice]:
    """A voice by name (None: VOICE), loaded on first use."""
    name = name or VOICE
    if name not in installed_voices():
        raise HTTPException(400, f"no such voice: {name} (installed: {', '.join(installed_voices())})")
    if name not in _voices:
        _voices[name] = PiperVoice.load(str(VOICES_DIR / f"{name}.onnx"), include_alignments=True)
    return name, _voices[name]


get_voice(VOICE)  # the default, loaded at start

app = FastAPI(title="just-a-talking-head")


class SayRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    voice: str | None = Field(default=None, max_length=100)   # a Piper voice in voices/; None: VOICE


@app.get("/api/visemes")
def visemes():
    """The phoneme -> mouth shape mapping speech uses: for the page's mouth test, and
    for turning alignments into cues in the page (web/cues.js, the same rules as
    visemes.alignments_to_cues)."""
    return {"map": PHONEME_TO_VISEME, "neutral": sorted(NEUTRAL), "softer": SOFTER,
            "vowel_shapes": sorted(VOWEL_SHAPES), "rest": sorted(REST),
            "merge_next": sorted(MERGE_NEXT), "merge_prev": sorted(MERGE_PREV)}


@app.get("/api/voices")
def voices():
    """The installed voices, and the default one."""
    return {"voices": installed_voices(), "default": VOICE}


@app.post("/api/say")
def say(req: SayRequest):
    t0 = time.perf_counter()
    with voice_lock:
        name, voice = get_voice(req.voice)
    lead = CUE_LEADS.get(name, CUE_LEAD)
    cfg = SynthesisConfig(length_scale=1.0 / req.speed)
    rate = voice.config.sample_rate
    pause = np.zeros(int(SENTENCE_PAUSE * rate), dtype=np.float32)

    pieces: list[np.ndarray] = []
    cues: list[dict] = []
    offset = 0.0
    with voice_lock:
        for chunk in voice.synthesize(req.text, syn_config=cfg, include_alignments=True):
            if pieces:
                pieces.append(pause)
                offset += SENTENCE_PAUSE
            audio = chunk.audio_float_array.astype(np.float32)
            if chunk.phoneme_alignments:
                cues += alignments_to_cues(chunk.phoneme_alignments, rate, offset - lead)
            pieces.append(audio)
            offset += len(audio) / rate

    if not pieces:
        raise HTTPException(400, "Nothing to say")
    cues = [c for c in cues if c["end"] > 0]  # the lead can push the first one before 0
    if cues:
        cues[0]["start"] = max(0.0, cues[0]["start"])

    pcm = (np.clip(np.concatenate(pieces), -1, 1) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())

    return {
        "text": req.text,
        "voice": name,
        "duration": round(len(pcm) / rate, 3),
        "cues": cues,
        "audio": base64.b64encode(buf.getvalue()).decode("ascii"),
        "synth_ms": round((time.perf_counter() - t0) * 1000),
    }


app.include_router(studio_router)


@app.middleware("http")
async def revalidate(request, call_next):
    # Sprites and scripts change whenever an avatar is rebuilt; without this, Chrome
    # kept showing old layers from its cache. Unchanged files still cost only a 304.
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    # how the page tells it has the server behind it (a static copy has no such header),
    # without asking for an API that would answer 404 there
    response.headers["X-Talking-Head"] = "server"
    return response

app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
