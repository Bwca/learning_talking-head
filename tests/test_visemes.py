"""Phoneme -> mouth shape mapping. Run: .venv/bin/python -m unittest discover tests"""

import unittest
from types import SimpleNamespace

from server.visemes import alignments_to_cues

RATE = 1000  # samples per second, so num_samples are milliseconds


def cues(*pairs):
    """pairs of (phoneme, ms) -> list of (viseme, phonemes)."""
    als = [SimpleNamespace(phoneme=p, num_samples=ms) for p, ms in pairs]
    return [(c["viseme"], c["ph"]) for c in alignments_to_cues(als, RATE)]


class Visemes(unittest.TestCase):
    def test_teeth_only_for_sibilants_and_ee(self):
        self.assertEqual(cues(("s", 80), ("i", 80)), [("B", "si")])
        self.assertEqual(cues(("ʃ", 80)), [("B", "ʃ")])

    def test_neutral_consonants_take_the_next_vowel(self):
        # "to" -> t borrows the rounded vowel
        self.assertEqual(cues(("t", 60), ("u", 120)), [("F", "tu")])
        # "it" at the end of a phrase: t borrows the vowel before it
        self.assertEqual(cues(("ɪ", 80), ("t", 60), (".", 50)), [("C", "ɪt"), ("X", ".")])

    def test_borrowed_wide_open_is_softened(self):
        # "dah": the d doesn't open the jaw all the way
        self.assertEqual(cues(("d", 60), ("a", 150)), [("C", "d"), ("D", "a")])

    def test_neutral_between_consonants_falls_back_to_c(self):
        self.assertEqual(cues(("m", 60), ("n", 60), ("p", 60)), [("A", "m"), ("C", "n"), ("A", "p")])

    def test_short_i_is_relaxed_not_a_grin(self):
        self.assertEqual(cues(("ɪ", 80)), [("C", "ɪ")])

    def test_oh_is_puckered_like_the_reference(self):
        # "go": g borrows the vowel; oʊ is F (Rhubarb: OW as in "show" -> F)
        self.assertEqual(cues(("ɡ", 50), ("o", 120), ("ʊ", 80)), [("F", "ɡoʊ")])
        self.assertEqual(cues(("ɔ", 120)), [("E", "ɔ")])

    def test_timing_is_kept(self):
        als = [SimpleNamespace(phoneme=p, num_samples=ms) for p, ms in (("h", 50), ("ɛ", 100), ("l", 60), ("o", 120))]
        out = alignments_to_cues(als, RATE)
        self.assertEqual(out[0]["start"], 0)
        self.assertAlmostEqual(out[-1]["end"], 0.33)
        self.assertEqual([c["viseme"] for c in out], ["C", "H", "F"])


if __name__ == "__main__":
    unittest.main()
