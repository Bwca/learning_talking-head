// Mouth test: hold the mouth on one sound at a time and look at it.
//
// Each sound has an example word ("EE as in cheese"). Clicking it holds the face on
// the mouth shape speech uses for that sound, until clicked again. 🔊 says the word
// slowly, then holds the sound again. The sound -> shape mapping comes from the
// server (/api/visemes), so this shows exactly what speech does.
//
// The timeline lists the cues of whatever was said last; the playing one lights up
// and clicking one holds the face on it.

// [label, IPA phoneme as Piper/espeak writes it, word, the letters to highlight]
export const SOUNDS = [
  ['EE', 'i', 'cheese', 'ee'],
  ['I', 'ɪ', 'sit', 'i'],
  ['EH', 'ɛ', 'bed', 'e'],
  ['A', 'æ', 'cat', 'a'],
  ['UH', 'ʌ', 'cup', 'u'],
  ['AH', 'ɑ', 'father', 'a'],
  ['AW', 'ɔ', 'law', 'aw'],
  ['O', 'o', 'go', 'o'],
  ['ER', 'ɜ', 'bird', 'ir'],
  ['OO', 'u', 'food', 'oo'],
  ['OO (short)', 'ʊ', 'book', 'oo'],
  ['M B P', 'm', 'mum', 'm'],
  ['F V', 'f', 'five', 'f'],
  ['TH', 'θ', 'think', 'th'],
  ['S Z', 's', 'see', 's'],
  ['SH', 'ʃ', 'shoe', 'sh'],
  ['L', 'l', 'love', 'l'],
  ['R', 'ɹ', 'red', 'r'],
  ['W', 'w', 'we', 'w'],
  ['T D N K', 't', 'ten', 't'],
  ['rest', null, '(silence)', ''],
];
const SLOW = 0.6;

// What each shape should look like, after Rhubarb Lip Sync's mouth-shape reference
// (https://github.com/DanielSWolf/rhubarb-lip-sync#mouth-shapes, illustrated there).
// Shown while a sound is held, to compare the avatar against.
export const REFERENCE = {
  A: 'Closed mouth, lips pressed together slightly (P, B, M).',
  B: 'Slightly open mouth, teeth clenched together: not a smile (K, S, T, "ee").',
  C: 'Open mouth (EH as in men, AE as in bat).',
  D: 'Wide open mouth (AA as in father).',
  E: 'Slightly rounded mouth, no wider open than C (AO as in off, ER as in bird).',
  F: 'Puckered lips, small round opening (OO as in you, OW as in show, W).',
  G: 'Upper teeth resting on the lower lip (F, V).',
  H: 'Tongue raised behind the upper teeth; open at least as much as C, less than D (long L).',
  X: 'Idle: lips closed and relaxed.',
};

/**
 * @param {object} o
 * @param {import('./avatar.js').Avatar} o.avatar
 * @param {(text: string, opts: object) => Promise<void>} o.say
 * @param {HTMLDetailsElement} o.root   the panel
 * @param {HTMLElement} o.caption       label on the stage
 * @param {string} o.visemesUrl          where the sound -> shape map comes from (server or demo file)
 */
export function setupMouthTest({ avatar, say, root, caption, visemesUrl }) {
  const list = root.querySelector('.sound-list');
  const timeline = root.querySelector('.timeline');
  const ref = root.querySelector('.mt-ref');
  let mapping = { map: {}, neutral: [] };
  let held = null; // {label, word, shape}
  let hearing = null; // the 🔊 click in progress; a newer click or hold cancels its hold

  const shapeOf = (ph) => {
    if (ph === null) return { shape: 'X', why: '' };
    if (mapping.neutral.includes(ph)) return { shape: 'C', why: 'borrows the next vowel; C when there is none' };
    return { shape: mapping.map[ph] || 'C', why: '' };
  };
  const layerFor = (v) => {
    const r = avatar.renderer;
    if (!r) return 'no avatar loaded';
    if (v === 'A' || v === 'X') return 'base image, closed';
    const l = r.mouthFor?.[v];
    return l ? (l === `mouth_${v}` ? l : `${l}, no ${v} image`) : 'base image';
  };

  function hold(h) {
    hearing = null;
    held = h;
    avatar.pose = h ? h.shape : null;
    ref.innerHTML = h ? `<b>Reference for ${h.shape}:</b> ${REFERENCE[h.shape] ?? ''} <i>Shown: ${layerFor(h.shape)}.</i>` : '';
    for (const row of list.children) row.classList.toggle('on', !!h && row.dataset.label === h.label);
  }

  function render() {
    list.replaceChildren(...SOUNDS.map(([label, ph, word, hl]) => {
      const { shape, why } = shapeOf(ph);
      const row = document.createElement('div');
      row.className = 'sound';
      row.dataset.label = label;
      row.title = `Hold the mouth on ${label}${why ? ` (${why})` : ''}; click again to let go`;
      const i = hl ? word.indexOf(hl) : -1;
      const w = i < 0 ? word : `${word.slice(0, i)}<u>${hl}</u>${word.slice(i + hl.length)}`;
      row.innerHTML = `<b></b><span class="w">${w}</span><span class="shape">${shape}</span>`;
      row.querySelector('b').textContent = label;
      row.onclick = () => (held?.label === label ? hold(null) : hold({ label, word, shape }));
      if (ph !== null) {
        const hear = document.createElement('button');
        hear.className = 'hear';
        hear.textContent = '🔊';
        hear.title = `Say "${word}" at ${SLOW}×, then hold ${label}`;
        hear.onclick = async (e) => {
          e.stopPropagation();
          hold(null);
          const me = (hearing = {});
          await say(word, { speed: SLOW, auto: false, expect: shape });
          if (hearing === me) hold({ label, word, shape });
        };
        row.append(hear);
      }
      return row;
    }));
  }

  root.querySelector('.mt-release').onclick = () => hold(null);

  // ---- timeline of the last utterance ----
  let chips = [];
  function showCues(cues, expect = null) {
    chips = cues.map((c, i) => {
      const chip = document.createElement('span');
      chip.className = 'cue' + (c.viseme === 'X' ? ' rest' : '') + (expect && c.viseme === expect ? ' expected' : '');
      chip.textContent = `${c.viseme} ${c.ph}`;
      chip.title = `${c.start.toFixed(2)}–${c.end.toFixed(2)} s; click to hold`;
      chip.onclick = () => hold({ label: `cue ${i + 1}`, word: c.ph, shape: c.viseme });
      return chip;
    });
    timeline.replaceChildren(...chips);
  }

  // follow the playing cue; while the panel is open, say on the stage what is shown
  let lastIdx = -1;
  (function tick() {
    const sp = avatar.speech;
    const idx = sp ? sp.idx : -1;
    if (idx !== lastIdx) {
      chips[lastIdx]?.classList.remove('now');
      chips[idx]?.classList.add('now');
      lastIdx = idx;
    }
    let text = '';
    if (root.open) {
      if (held) text = `${held.label} · ${held.word} → ${held.shape} (${layerFor(held.shape)})`;
      else if (sp?.cues[sp.idx]) text = `${sp.cues[sp.idx].viseme} · ${sp.cues[sp.idx].ph}`;
    }
    if (caption.textContent !== text) caption.textContent = text;
    caption.hidden = !text;
    requestAnimationFrame(tick);
  })();

  root.addEventListener('toggle', () => { if (!root.open) hold(null); });

  fetch(visemesUrl).then((r) => r.json()).then((m) => { mapping = m; render(); }).catch(() => render());
  render();
  return { showCues, refresh: render };
}
