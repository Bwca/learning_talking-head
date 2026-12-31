// Piper phoneme alignments -> timed mouth-shape cues, in the page: the same rules as
// server/visemes.py (alignments_to_cues), run on the server's own tables (what
// GET /api/visemes returns, or demo/visemes.json without the server). Used when the
// page speaks without the server (tts.js). tests/web/cues.test.mjs checks it against
// the server's output.

/**
 * @param {{phoneme: string, samples: number}[]} alignments
 * @param {number} sampleRate
 * @param {number} offset seconds added to every time (the sentence's start, minus the lead)
 * @param {object} t the tables: {map, neutral, softer, vowel_shapes, rest, merge_next, merge_prev}
 */
export function alignmentsToCues(alignments, sampleRate, offset, t) {
  const rest = new Set(t.rest), neutral = new Set(t.neutral);
  const mergeNext = new Set(t.merge_next), mergePrev = new Set(t.merge_prev);
  let cues = [];
  let time = offset;
  let carry = 0; // duration waiting to be given to the next real phoneme
  for (const { phoneme: ph, samples } of alignments) {
    const dur = samples / sampleRate;
    if (mergeNext.has(ph)) { carry += dur; time += dur; continue; }
    if (mergePrev.has(ph) && cues.length) {
      cues[cues.length - 1].end += dur + carry;
      carry = 0; time += dur;
      continue;
    }
    const vis = rest.has(ph) || mergePrev.has(ph) ? 'X' : neutral.has(ph) ? '~' : t.map[ph] || '~';
    const start = time - carry;
    time += dur;
    carry = 0;
    const last = cues[cues.length - 1];
    if (last && last.viseme === vis) { last.end = time; last.ph += ph; }
    else cues.push({ start: round(start), end: time, viseme: vis, ph });
  }
  cues = resolveNeutral(cues, t);
  for (const c of cues) c.end = round(c.end);
  return cues;
}

// Each neutral consonant ("~") takes the shape of the next vowel, else the previous
// one, else C; then neighbours that ended up the same are merged.
function resolveNeutral(cues, t) {
  const vowels = new Set(t.vowel_shapes);
  for (let i = 0; i < cues.length; i++) {
    const c = cues[i];
    if (c.viseme !== '~') continue;
    let shape = null;
    for (const j of [i + 1, i - 1]) {
      if (j >= 0 && j < cues.length && vowels.has(cues[j].viseme)) { shape = cues[j].viseme; break; }
    }
    c.viseme = shape ? t.softer[shape] || shape : 'C';
  }
  const merged = [];
  for (const c of cues) {
    const last = merged[merged.length - 1];
    if (last && last.viseme === c.viseme) { last.end = c.end; last.ph += c.ph; }
    else merged.push({ ...c });
  }
  return merged;
}

// Python's round(x, 4) for the values seen here (no ties at the 5th decimal that matter)
const round = (x) => Math.round(x * 1e4) / 1e4;
