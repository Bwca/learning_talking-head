// Mouth test: check lip sync by eye without inventing test sentences.
//
// - Each mouth shape has a card: click it to freeze the face on that shape (and see
//   which sprite layer is used for it), click again to let go.
// - ▶ on a card says words dominated by that shape, slowly, with the current shape
//   and phoneme shown on the stage.
// - "Walk through" shows every shape in turn.
// - After anything is said, its cues appear as a timeline; the playing one lights
//   up, and clicking one freezes the face on it.

export const SHAPES = [
  { v: 'X', sounds: 'rest, silence', words: null },
  { v: 'A', sounds: 'm b p: lips closed', words: 'mama, bob, papa' },
  { v: 'B', sounds: 's z sh th ee: teeth together', words: 'see, cheese, these' },
  { v: 'C', sounds: 'eh, a (cat), i (sit): open', words: 'bed, cat, sit' },
  { v: 'D', sounds: 'ah: wide open', words: 'father, spa, calm' },
  { v: 'E', sounds: 'aw, er, r, o: rounded', words: 'law, bird, more' },
  { v: 'F', sounds: 'oo, w: puckered', words: 'food, who, woo' },
  { v: 'G', sounds: 'f v: teeth on lip', words: 'five, fifty, vivid' },
  { v: 'H', sounds: 'l: tongue up', words: 'la la, little lily' },
];
// The rendered images have no closed-lips layer: A and X show the base's own mouth.
const BASE_SHAPES = new Set(['A', 'X']);
const SLOW = 0.6;

/**
 * @param {object} o
 * @param {import('./avatar.js').Avatar} o.avatar
 * @param {(text: string, opts: {speed?: number, auto?: boolean}) => Promise<void>} o.say
 * @param {HTMLElement} o.root     the panel
 * @param {HTMLElement} o.caption  big label on the stage
 */
export function setupMouthTest({ avatar, say, root, caption }) {
  const grid = root.querySelector('.shape-grid');
  const timeline = root.querySelector('.timeline');
  const note = root.querySelector('.mt-note');
  let walking = null;

  const layerFor = (v) => {
    const r = avatar.renderer;
    if (!r) return 'vector face';
    if (BASE_SHAPES.has(v)) return 'base (closed)';
    const l = r.mouthFor?.[v];
    return l ? (l === `mouth_${v}` ? l : `${l} (no ${v} image)`) : 'none: base shows';
  };

  function freeze(v, why = '') {
    stopWalk();
    avatar.pose = v;
    for (const c of grid.children) c.classList.toggle('on', c.dataset.v === v);
    const s = SHAPES.find((x) => x.v === v);
    note.textContent = v ? `Frozen on ${v} (${s?.sounds ?? ''})${why}; shown: ${layerFor(v)}. Click again to let go.` : '';
  }
  const release = () => freeze(null);

  function stopWalk() {
    if (walking) { clearInterval(walking); walking = null; }
  }

  // ---- cards ----
  function renderCards() {
    grid.replaceChildren(...SHAPES.map((s) => {
      const card = document.createElement('div');
      card.className = 'shape';
      card.dataset.v = s.v;
      card.innerHTML = `<b>${s.v}</b><span>${s.sounds}</span><small>${layerFor(s.v)}</small>`;
      card.title = 'Click to freeze the face on this shape';
      card.onclick = () => (avatar.pose === s.v ? release() : freeze(s.v));
      if (s.words) {
        const play = document.createElement('button');
        play.textContent = '▶';
        play.title = `Say "${s.words}" slowly`;
        play.onclick = (e) => {
          e.stopPropagation();
          release();
          note.textContent = `Saying "${s.words}" at ${SLOW}×. Expect ${s.v} on the highlighted cues.`;
          say(s.words, { speed: SLOW, auto: false, expect: s.v });
        };
        card.append(play);
      }
      return card;
    }));
  }

  root.querySelector('.mt-walk').onclick = () => {
    release();
    let i = 0;
    const step = () => {
      const s = SHAPES[i++ % SHAPES.length];
      avatar.pose = s.v;
      for (const c of grid.children) c.classList.toggle('on', c.dataset.v === s.v);
      note.textContent = `Walking through: ${s.v} (${s.sounds}); shown: ${layerFor(s.v)}`;
    };
    step();
    walking = setInterval(step, 1200);
  };
  root.querySelector('.mt-release').onclick = release;

  // ---- timeline of the last utterance ----
  let chips = [];
  let expect = null;
  function showCues(cues, expected = null) {
    expect = expected;
    chips = cues.map((c, i) => {
      const chip = document.createElement('span');
      chip.className = 'cue' + (c.viseme === 'X' ? ' rest' : '') + (expect && c.viseme === expect ? ' expected' : '');
      chip.textContent = `${c.viseme} ${c.ph}`;
      chip.title = `${c.start.toFixed(2)}–${c.end.toFixed(2)} s · click to freeze`;
      chip.onclick = () => freeze(c.viseme, ` from cue ${i + 1} "${c.ph}"`);
      return chip;
    });
    timeline.replaceChildren(...chips);
  }

  // follow the playing cue, and show it big on the stage while the panel is open
  let lastIdx = -1;
  (function tick() {
    const sp = avatar.speech;
    const idx = sp ? sp.idx : -1;
    if (idx !== lastIdx) {
      chips[lastIdx]?.classList.remove('now');
      chips[idx]?.classList.add('now');
      chips[idx]?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      lastIdx = idx;
    }
    if (root.open) {
      const cue = sp?.cues[sp.idx];
      caption.hidden = false;
      caption.textContent = avatar.pose ? `${avatar.pose} (frozen)` : cue ? `${cue.viseme}  ${cue.ph}` : '';
    } else {
      caption.hidden = true;
    }
    requestAnimationFrame(tick);
  })();

  root.addEventListener('toggle', () => { if (!root.open) release(); });

  renderCards();
  return { showCues, refresh: renderCards };
}
