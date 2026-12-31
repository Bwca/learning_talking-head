#!/usr/bin/env bash
# Sets up everything the demo needs. All components are FOSS:
#   piper-tts (GPL-3), FastAPI (MIT), uvicorn (BSD-3), onnx (Apache-2.0),
#   voice en_US-ljspeech-high (trained on LJ Speech, public domain), and the voices
#   the avatars offer ("voices" in avatar.json): en_US-norman-medium (LibriVox,
#   public domain).
set -euo pipefail
cd "$(dirname "$0")/.."

VOICE="${VOICE:-en_US-ljspeech-high}"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

mkdir -p voices
# the default voice, and every voice an avatar names
for v in "$VOICE" $(.venv/bin/python -c 'import glob, json
print(" ".join(sorted({v for f in glob.glob("avatars/*/avatar.json") for v in json.load(open(f)).get("voices", {}).values()})))'); do
  [ -f "voices/$v.onnx" ] || .venv/bin/python -m piper.download_voices --download-dir voices "$v"
done

echo "Setup done. Run: scripts/run.sh"
