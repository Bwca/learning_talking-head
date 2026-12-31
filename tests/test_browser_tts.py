"""The page's own Piper (web/tts.js, web/cues.js) against the server's: the same
phonemes and, with the sampling noise off, the same cues.

Needs Node.js and a voice in voices/ (en_US-ljspeech-medium, the one the page uses
for the default voice); skipped without them."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
VOICE = "en_US-ljspeech-medium"
LINES = [
    "Hello. This is a short test of the talking head.",
    "The quick brown fox jumps over the lazy dog, while five or six big jet planes zoom quietly by.",
    "Wow, it moves its lips all by itself? Amazing!",
    "Mr. Smith paid $5.50 for three apples.",
]


@unittest.skipUnless(shutil.which("node") and (ROOT / "voices" / f"{VOICE}.onnx").exists(),
                     f"needs node and voices/{VOICE}.onnx")
class BrowserTTS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from server import app
        cls.app = app
        tables = app.visemes()
        lead = app.CUE_LEADS.get(VOICE, app.CUE_LEAD)
        out = subprocess.run(["node", str(ROOT / "tests/web/say.mjs"), str(ROOT / "voices"), VOICE,
                              json.dumps(tables), str(lead), *LINES],
                             capture_output=True, text=True, check=True, timeout=300)
        cls.js = json.loads(out.stdout)

    def server_say(self, text):
        real = self.app.SynthesisConfig
        quiet = lambda **kw: real(**kw, noise_scale=0.0, noise_w_scale=0.0)  # noqa: E731
        with mock.patch.object(self.app, "SynthesisConfig", quiet):
            return self.app.say(self.app.SayRequest(text=text, voice=VOICE))

    def test_same_phonemes(self):
        _, voice = self.app.get_voice(VOICE)
        for text, js in zip(LINES, self.js):
            py = ["".join(s) for s in voice.phonemize(text)]
            # espeak-ng in the page is an older build: it doesn't add Piper's palatal
            # glide (ʲ) after some vowels
            self.assertEqual([s.replace("ʲ", "") for s in py], [s.replace("ʲ", "") for s in js["phonemes"]], text)

    def test_same_cues(self):
        for text, js in zip(LINES, self.js):
            py = self.server_say(text)
            if any("ʲ" in "".join(s) for s in self.app.get_voice(VOICE)[1].phonemize(text)):
                continue  # one phoneme more on the server: timings shift, compared above
            self.assertAlmostEqual(py["duration"], js["duration"], delta=0.02, msg=text)
            self.assertEqual([c["viseme"] for c in py["cues"]], [c["viseme"] for c in js["cues"]], text)
            for a, b in zip(py["cues"], js["cues"]):
                self.assertAlmostEqual(a["start"], b["start"], delta=0.012, msg=f"{text}: {a} {b}")


if __name__ == "__main__":
    unittest.main()
