"""Map espeak-ng IPA phonemes (as emitted by Piper) to mouth shapes.

Mouth shapes follow the classic Preston Blair / Rhubarb set:
  A  closed lips (m, b, p)
  B  slightly open, teeth together (most consonants, "ee")
  C  open (eh, ae, uh)
  D  wide open (ah)
  E  slightly rounded (aw, er, r)
  F  puckered (oo, w)
  G  upper teeth on lower lip (f, v)
  H  tongue up (l)
  X  rest / silence
"""

from __future__ import annotations

_GROUPS = {
    "A": "pbm",
    "B": "tdkgnŋszʃʒθðjhçxʔiɪɾ",
    "C": "eɛæəʌɐ",
    "D": "aɑ",
    "E": "ɔɒɜɚɝɹro",
    "F": "uʊwʍ",
    "G": "fv",
    "H": "lɫ",
}
PHONEME_TO_VISEME = {ph: vis for vis, chars in _GROUPS.items() for ph in chars}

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

        vis = "X" if ph in REST or ph in MERGE_PREV else PHONEME_TO_VISEME.get(ph, "B")
        start = t - carry
        t += dur
        carry = 0.0

        if cues and cues[-1]["viseme"] == vis:
            cues[-1]["end"] = t
            cues[-1]["ph"] += ph
        else:
            cues.append({"start": round(start, 4), "end": t, "viseme": vis, "ph": ph})

    for c in cues:
        c["end"] = round(c["end"], 4)
    return cues
