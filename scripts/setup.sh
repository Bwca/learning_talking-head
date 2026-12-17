#!/usr/bin/env bash
# Sets up everything the demo needs. All components are FOSS:
#   piper-tts (GPL-3), FastAPI (MIT), uvicorn (BSD-3), Rhubarb Lip Sync (MIT),
#   voice en_US-ljspeech-high (trained on LJ Speech, public domain).
set -euo pipefail
cd "$(dirname "$0")/.."

VOICE="${VOICE:-en_US-ljspeech-high}"
RHUBARB_VER="1.14.0"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

mkdir -p voices
[ -f "voices/$VOICE.onnx" ] || .venv/bin/python -m piper.download_voices --download-dir voices "$VOICE"

if [ ! -x "tools/Rhubarb-Lip-Sync-$RHUBARB_VER-Linux/rhubarb" ]; then
  mkdir -p tools/dl
  curl -fsSL -o tools/dl/rhubarb.zip \
    "https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v$RHUBARB_VER/Rhubarb-Lip-Sync-$RHUBARB_VER-Linux.zip"
  unzip -q -o tools/dl/rhubarb.zip -d tools
fi
echo "Setup done. Run: scripts/run.sh"
