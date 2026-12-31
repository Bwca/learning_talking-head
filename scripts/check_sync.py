"""Measure how far the mouth cues are from the audio, for the running server.

Correlates mouth openness (from the cues) with the audio's loudness envelope, for
shifts of -150..+150 ms, and prints the best shift per sentence. Negative means
the cues would match better if they came earlier. After a voice change, run this
and adjust CUE_LEAD in server/app.py if the median is far from 0 (for one of several
voices: its entry in CUE_LEADS).

  .venv/bin/python scripts/check_sync.py [--url http://127.0.0.1:8000] [--voice NAME] ["sentence" ...]
"""

import argparse
import base64
import io
import json
import urllib.request
import wave

import numpy as np

SENTENCES = [
    "Well met, traveller. I am Sylwen, warden of the Silverwood.",
    "Sadly, the river spirits have gone quiet this season.",
    "How dare the hunters set fire to the eastern grove!",
    "Mama made a map of the palm path by the bay.",
    "Pass the paper, please, Bob.",
    "Can you walk me through a project you're especially proud of?",
]
# rough mouth opening per shape: closed lips are quiet, wide open is loud
OPEN = {"X": 0, "A": 0, "B": 0.3, "C": 0.6, "D": 1, "E": 0.7, "F": 0.4, "G": 0.3, "H": 0.5}
STEP = 0.005


def best_shift(url: str, text: str, voice: str | None = None) -> tuple[int, float, float]:
    req = urllib.request.Request(f"{url}/api/say", json.dumps({"text": text, "voice": voice}).encode(),
                                 {"content-type": "application/json"})
    d = json.load(urllib.request.urlopen(req))
    w = wave.open(io.BytesIO(base64.b64decode(d["audio"])))
    rate = w.getframerate()
    a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    t = np.arange(0, len(a) / rate - 0.02, STEP)
    env = np.array([np.sqrt((a[int(x * rate):int((x + 0.02) * rate)] ** 2).mean()) for x in t])
    mouth = np.zeros_like(t)
    for c in d["cues"]:
        mouth[(t >= c["start"]) & (t < c["end"])] = OPEN.get(c["viseme"], 0.5)
    shifts = range(-30, 31)
    cor = [np.corrcoef(np.roll(mouth, k), env)[0, 1] for k in shifts]
    i = int(np.argmax(cor))
    return round(shifts[i] * STEP * 1000), cor[30], cor[i]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--voice", help="a Piper voice in voices/ (default: the server's)")
    ap.add_argument("sentences", nargs="*")
    a = ap.parse_args()
    shifts = []
    for text in a.sentences or SENTENCES:
        ms, now, best = best_shift(a.url, text, a.voice)
        shifts.append(ms)
        print(f"{ms:+4d} ms  (correlation {now:.2f} as is, {best:.2f} shifted)  {text}")
    print(f"median {np.median(shifts):+.0f} ms")


if __name__ == "__main__":
    main()
