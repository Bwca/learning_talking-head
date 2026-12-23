// Renders the avatar from image sprites (base + feathered eye/mouth layers),
// driven by the same animation state as the vector face.

// Which mouth layer to show for each viseme, in order of preference.
// X/A (rest, closed lips) show the base image's closed mouth.
const MOUTH_FOR = {
  B: ['mouth_B', 'mouth_G', 'mouth_C'],
  C: ['mouth_C', 'mouth_E', 'mouth_D', 'mouth_B'],
  D: ['mouth_D', 'mouth_C'],
  E: ['mouth_E', 'mouth_C', 'mouth_F', 'mouth_D'],
  F: ['mouth_F', 'mouth_E', 'mouth_C'],
  G: ['mouth_G', 'mouth_B', 'mouth_C'],
  H: ['mouth_H', 'mouth_C', 'mouth_B', 'mouth_D'],
};
const MOUTH_ORDER = ['mouth_B', 'mouth_G', 'mouth_C', 'mouth_H', 'mouth_E', 'mouth_F', 'mouth_D'];

export class SpriteRenderer {
  static async load(container, name) {
    const base = `sprites/${name}/`;
    const res = await fetch(base + 'manifest.json');
    if (!res.ok) throw new Error(`sprite set "${name}" not found`);
    return new SpriteRenderer(container, await res.json(), base);
  }

  constructor(container, manifest, baseUrl) {
    this.m = manifest;
    this.container = container;
    container.replaceChildren();

    this.rig = document.createElement('div');
    this.rig.className = 'sprite-rig';
    this.rig.style.aspectRatio = `${manifest.width} / ${manifest.height}`;
    container.append(this.rig);

    const img = (file, box) => {
      const el = document.createElement('img');
      el.src = baseUrl + file;
      el.alt = '';
      el.draggable = false;
      if (box) {
        Object.assign(el.style, {
          left: `${(box.x / manifest.width) * 100}%`,
          top: `${(box.y / manifest.height) * 100}%`,
          width: `${(box.w / manifest.width) * 100}%`,
          opacity: 0,
        });
      } else {
        Object.assign(el.style, { left: 0, top: 0, width: '100%' });
      }
      this.rig.append(el);
      return el;
    };

    img(manifest.base);
    this.layers = {};
    // Expressions: expr_<n> is the upper face, exprm_<n> its mouth.
    this.expressions = Object.keys(manifest.layers)
      .filter((k) => k.startsWith('expr_')).map((k) => k.slice(5)).sort();
    const exprKeys = [
      ...this.expressions.map((n) => `exprm_${n}`),
      ...this.expressions.map((n) => `expr_${n}`),
    ];
    // Stack order: expressions, speech mouths, eyes (half under closed), brows.
    for (const key of [...exprKeys, ...MOUTH_ORDER, 'eyes_half', 'eyes_closed', 'brows_up']) {
      const box = manifest.layers[key];
      if (box) this.layers[key] = img(box.file, box);
    }
    // Resolve the viseme -> layer mapping against what this set actually has.
    this.mouthFor = {};
    for (const [vis, prefs] of Object.entries(MOUTH_FOR)) {
      this.mouthFor[vis] = prefs.find((k) => this.layers[k]) || null;
    }
  }

  // Show exactly one layer of a group (or none, meaning the base shows through).
  // Hand-drawn 2D swaps whole frames; crossfading two different mouths or eyes
  // makes both visible at once, which reads as a doubled mouth.
  show(keys, chosen) {
    for (const key of keys) {
      const el = this.layers[key];
      if (el) el.style.opacity = key === chosen ? 1 : 0;
    }
  }

  render(st) {
    const now = performance.now();

    // Expression: the dominant one wins outright.
    const ew = st.expr || {};
    let expr = null, best = 0.5;
    for (const n of this.expressions) if ((ew[n] || 0) > best) { best = ew[n]; expr = n; }
    this.show(this.expressions.map((n) => `expr_${n}`), expr && `expr_${expr}`);

    // Mouth: sum the smoothed viseme weights per layer and show the strongest,
    // holding each frame at least a few ms so fast cues don't flicker.
    const w = { base: 0 };
    for (const [vis, weight] of Object.entries(st.visW)) {
      const key = this.mouthFor[vis] || 'base';
      w[key] = (w[key] || 0) + weight;
    }
    let mouth = 'base';
    for (const key in w) if (w[key] > w[mouth]) mouth = key;
    if (mouth !== this.mouth && (now - (this.mouthSince || 0) > 45 || !this.mouth)) {
      this.mouth = mouth;
      this.mouthSince = now;
    }
    // At rest (not talking), an expression shows its own mouth, e.g. the grin.
    const restMouth = expr && !st.speaking && this.layers[`exprm_${expr}`] ? `exprm_${expr}` : null;
    const shown = this.mouth === 'base' ? restMouth : this.mouth;
    this.show([...this.expressions.map((n) => `exprm_${n}`), ...MOUTH_ORDER], shown);

    // Eyes: open -> half -> closed as discrete frames.
    const { eyes_half: half, eyes_closed: closed } = this.layers;
    // Blink frames are cut from the neutral face; expressions listed in noBlink
    // (brows pulled into the eye area) would be chopped by them, so don't blink then.
    let eyes = null;
    if (expr && (this.m.noBlink || []).includes(expr)) eyes = null;
    else if (st.blink > 0.7 && closed) eyes = 'eyes_closed';
    else if (st.blink > 0.25) eyes = half ? 'eyes_half' : st.blink > 0.45 && closed ? 'eyes_closed' : null;
    this.show(['eyes_half', 'eyes_closed'], eyes);
    // Brows: a whole frame too. Faded in part-way, both pairs showed (the talking
    // level kept it at 10-30 %). An expression brings its own brows.
    this.show(['brows_up'], !expr && st.brow > 0.5 ? 'brows_up' : null);

    // Whole-image motion: one picture, so keep it subtle (sway and breathing).
    // No bob on loud syllables: on a flat image it reads as the mouth jumping.
    const tx = st.hx * 0.25, ty = (st.hy - st.level * 3 * st.speakAmt) * 0.2;
    const sy = 1 + st.breath * 0.004;
    this.rig.style.transform =
      `translate(${tx.toFixed(2)}%, ${ty.toFixed(2)}%) rotate(${(st.roll * 0.45).toFixed(2)}deg) scale(1, ${sy.toFixed(4)})`;
  }
}
