"""Pre-render speech for the static demo (GitHub Pages, no backend).

The page can't synthesise speech without the server, so this renders, ahead of time,
everything the demo lets you play: the sentences in web/default-lines.json, every
avatar's persona lines, and the mouth test's example words (at its slow speed). Each
becomes a WAV plus the cues /api/say would have returned, made by the server's own code,
so the timing is the same as live.

Every line is rendered in each voice an avatar offers ("voices" in its avatar.json),
and in the server's default voice.

Output, in web/demo/ (committed, so the Pages build needs no Python or voice):
  lines.json      [{text, speed, voice, default, duration, file, cues}]
  visemes.json    what GET /api/visemes returns, for the mouth test
  audio/NN.wav

Run after changing the voice, the cue code, a persona, the default lines or the mouth
test's words:  .venv/bin/python scripts/build_demo.py
"""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.app import VOICE, SayRequest, say, visemes  # noqa: E402  (loads the voice)

WEB = ROOT / "web"
OUT = WEB / "demo"


def mouth_test() -> tuple[list[str], float]:
    """The example words and slow speed, read from web/mouth-test.js."""
    src = (WEB / "mouth-test.js").read_text()
    words = re.findall(r"^\s*\['[^']*', '[^']+', '([^']+)', '[^']*'\],$", src, re.M)
    slow = float(re.search(r"^const SLOW = ([\d.]+);", src, re.M).group(1))
    if len(words) < 10:
        sys.exit("couldn't read the mouth test's SOUNDS from web/mouth-test.js")
    return words, slow


def main() -> None:
    default = json.loads((WEB / "default-lines.json").read_text())
    wanted: list[tuple[str, float]] = [(t, 1.0) for t in default["lines"] + default.get("expressive", [])]
    voices = [VOICE]
    for name in json.loads((WEB / "sprites" / "index.json").read_text()):
        manifest = json.loads((WEB / "sprites" / name / "manifest.json").read_text())
        wanted += [(t, 1.0) for t in (manifest.get("persona") or {}).get("lines", [])]
        voices += [v for v in (manifest.get("voices") or {}).values() if v not in voices]
    words, slow = mouth_test()
    wanted += [(w, slow) for w in words]

    (OUT / "audio").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "audio").glob("*.wav"):
        old.unlink()
    lines, seen = [], set()
    for voice in voices:
        for text, speed in wanted:
            if (text, speed, voice) in seen:
                continue
            seen.add((text, speed, voice))
            r = say(SayRequest(text=text, speed=speed, voice=voice))
            file = f"audio/{len(lines):02d}.wav"
            (OUT / file).write_bytes(base64.b64decode(r["audio"]))
            lines.append({"text": text, "speed": speed, "voice": voice, "default": voice == VOICE,
                          "duration": r["duration"], "file": file, "cues": r["cues"]})
            print(f"{file}  {r['duration']:5.2f}s  {speed}x  {voice}  {text[:50]}")
    (OUT / "lines.json").write_text(json.dumps(lines, ensure_ascii=False, separators=(",", ":")) + "\n")
    (OUT / "visemes.json").write_text(json.dumps(visemes(), ensure_ascii=False, indent=1) + "\n")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"{len(lines)} clips, {size / 1e6:.1f} MB in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
