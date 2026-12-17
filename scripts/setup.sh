#!/usr/bin/env bash
# Sets up everything the demo needs. All components are FOSS:
#   piper-tts (GPL-3), FastAPI (MIT), uvicorn (BSD-3), onnx (Apache-2.0),
#   voice en_US-ljspeech-high (trained on LJ Speech, public domain).
set -euo pipefail
cd "$(dirname "$0")/.."

VOICE="${VOICE:-en_US-ljspeech-high}"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

mkdir -p voices
[ -f "voices/$VOICE.onnx" ] || .venv/bin/python -m piper.download_voices --download-dir voices "$VOICE"

echo "Setup done. Run: scripts/run.sh"
