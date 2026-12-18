"""Map espeak-ng IPA phonemes (as emitted by Piper) to mouth shapes.

Mouth shapes follow the Rhubarb Lip Sync set (after Preston Blair), see
docs/mouth-shapes.md and https://github.com/DanielSWolf/rhubarb-lip-sync#mouth-shapes:
  A  closed lips (m, b, p)
  B  slightly open, teeth together (s, z, sh, th, "ee")
  C  open (eh, ae, uh)
  D  wide open (ah)
  E  slightly rounded, no wider open than C (aw, er, r)
  F  puckered (oo, oh as in "show", w)
  G  upper teeth on lower lip (f, v)
  H  tongue up (l)
  X  rest / silence
"""

from __future__ import annotations

_GROUPS = {
    "A": "pbm",
    "B": "szʃʒθðji",
    "C": "eɛæəʌɐɪ",  # ɪ (sit) is relaxed, not the spread "ee"
    "D": "aɑ",
    "E": "ɔɒɜɚɝɹr",
    "F": "uʊwʍo",  # o: "oh" (go, show) is puckered in the reference, not E
    "G": "fv",
    "H": "lɫ",
}
PHONEME_TO_VISEME = {ph: vis for vis, chars in _GROUPS.items() for ph in chars}

# Consonants made with the tongue or throat (t, d, n, k, g, h...) barely shape the
# lips: the mouth keeps the shape of the vowel next to them (coarticulation).
# Mapping them all to B made B half of all speech, and B shows the teeth, so the
# avatar looked like it was grinning. They borrow a neighbouring vowel's shape.
NEUTRAL = set("tdkgɡnŋhçxʔɾ")  # g and ɡ: espeak writes the IPA one
VOWEL_SHAPES = set("BCDEF")
# A consonant doesn't open the jaw all the way: borrowing "ah" gives "eh".
SOFTER = {"D": "C"}

# Silence / boundary markers.
REST = set("^$_.,;:!?—…\"'()")
# Prosody marks that carry duration but no shape of their own.
MERGE_NEXT = set("ˈˌ")  # stress: belongs to the following vowel
MERGE_PREV = set("ːˑ ‿-")  # length marks, word gaps: extend the previous shape


def alignments_to_cues(alignments, sample_rate: int, offset: float = 0.0) -> list[dict]:
    """Turn Piper phoneme alignments into a list of timed viseme cues."""
    cues: list[dict] = []
    t = offset
    carry = 0.0  # duration waiting to be given to the next real phoneme

    for al in alignments:
        ph = al.phoneme
        dur = int(al.num_samples) / sample_rate

        if ph in MERGE_NEXT:
            carry += dur
            t += dur
            continue
        if ph in MERGE_PREV and cues:
            cues[-1]["end"] += dur + carry
            carry = 0.0
            t += dur
            continue

        vis = "X" if ph in REST or ph in MERGE_PREV else "~" if ph in NEUTRAL else PHONEME_TO_VISEME.get(ph, "~")
        start = t - carry
        t += dur
        carry = 0.0

        if cues and cues[-1]["viseme"] == vis:
            cues[-1]["end"] = t
            cues[-1]["ph"] += ph
        else:
            cues.append({"start": round(start, 4), "end": t, "viseme": vis, "ph": ph})

    cues = _resolve_neutral(cues)
    for c in cues:
        c["end"] = round(c["end"], 4)
    return cues


def _resolve_neutral(cues: list[dict]) -> list[dict]:
    """Give each neutral consonant ("~") the shape of the next vowel, else the
    previous one, else C; then merge neighbours that ended up the same."""
    for i, c in enumerate(cues):
        if c["viseme"] != "~":
            continue
        shape = None
        for j in (i + 1, i - 1):
            if 0 <= j < len(cues) and cues[j]["viseme"] in VOWEL_SHAPES:
                shape = cues[j]["viseme"]
                break
        c["viseme"] = SOFTER.get(shape, shape) if shape else "C"
    merged: list[dict] = []
    for c in cues:
        if merged and merged[-1]["viseme"] == c["viseme"]:
            merged[-1]["end"] = c["end"]
            merged[-1]["ph"] += c["ph"]
        else:
            merged.append(dict(c))
    return merged
