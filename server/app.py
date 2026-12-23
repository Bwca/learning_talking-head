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
from .visemes import NEUTRAL, PHONEME_TO_VISEME, SOFTER, alignments_to_cues

ROOT = Path(__file__).resolve().parent.parent
VOICE = os.environ.get("VOICE", "en_US-ljspeech-high")
SENTENCE_PAUSE = 0.3  # seconds of silence between sentences
# Piper's phoneme alignments run behind its audio by a constant ~35 ms (measured by
# correlating mouth openness with the audio envelope over 8 sentences: 25-55 ms,
# median 35, no drift within a sentence). Cues are moved earlier by this much; the
# page then adds its own small lead, as animators do.
CUE_LEAD = 0.035

voice = PiperVoice.load(str(ROOT / "voices" / f"{VOICE}.onnx"), include_alignments=True)
voice_lock = threading.Lock()  # onnxruntime session is shared; serialise requests

app = FastAPI(title="just-a-talking-head")


class SayRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


@app.get("/api/visemes")
def visemes():
    """The phoneme -> mouth shape mapping speech uses, for the page's mouth test."""
    return {"map": PHONEME_TO_VISEME, "neutral": sorted(NEUTRAL), "softer": SOFTER}


@app.post("/api/say")
def say(req: SayRequest):
    t0 = time.perf_counter()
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
                cues += alignments_to_cues(chunk.phoneme_alignments, rate, offset - CUE_LEAD)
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
    return response

app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
