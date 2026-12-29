// Renders the avatar from image sprites (base + feathered eye/mouth layers),
// driven by the animation state from avatar.js.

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
    // Stack order: expressions, speech mouths, the empty eye and its irises, blink
    // frames (half under closed), then the face without brows, the brows and the hair
    // in front of them.
    const g = manifest.gaze;
    const br = manifest.brows;
    const browKeys = br ? [br.bare, ...br.brows.map((b) => b.layer), br.hair].filter(Boolean) : [];
    for (const key of [...exprKeys, ...MOUTH_ORDER, 'eyes_empty', 'eyes_half', 'eyes_closed', ...browKeys]) {
      const box = manifest.layers[key];
      if (box) this.layers[key] = img(box.file, box);
      if (key === 'eyes_empty' && box && g) this.gaze = this.irises(g, baseUrl);
    }
    this.brows = br && browKeys.every((k) => this.layers[k]) ? this.browRig(br) : null;
    // Resolve the viseme -> layer mapping against what this set actually has.
    this.mouthFor = {};
    for (const [vis, prefs] of Object.entries(MOUTH_FOR)) {
      this.mouthFor[vis] = prefs.find((k) => this.layers[k]) || null;
    }
  }

  // Moving eyes: the irises, cut from the base, drawn through the empty eye's whites
  // (a CSS mask), so they slide under the lids. Shifted per frame by the gaze.
  irises(g, baseUrl) {
    const { width: W, height: H, layers: L } = this.m;
    const mb = L[g.mask];
    if (!mb || !g.irises.every((k) => L[k])) return null;
    const wrap = document.createElement('div');
    wrap.className = 'sprite-irises';
    const url = `url("${baseUrl}${mb.file}")`;
    Object.assign(wrap.style, {
      left: `${(mb.x / W) * 100}%`, top: `${(mb.y / H) * 100}%`,
      width: `${(mb.w / W) * 100}%`, height: `${(mb.h / H) * 100}%`,
      maskImage: url, webkitMaskImage: url, opacity: 0,
    });
    const els = g.irises.map((k) => {
      const b = L[k];
      const el = document.createElement('img');
      el.src = baseUrl + b.file;
      el.alt = '';
      el.draggable = false;
      Object.assign(el.style, {
        left: `${((b.x - mb.x) / mb.w) * 100}%`, top: `${((b.y - mb.y) / mb.h) * 100}%`,
        width: `${(b.w / mb.w) * 100}%`,
      });
      wrap.append(el);
      return { el, w: b.w, h: b.h };
    });
    this.rig.append(wrap);
    return { wrap, els, range: g.range };
  }

  // Moving brows: each turns about its outer end, so the inner end rises (sad,
  // worried) or drops (a frown), and moves up or down.
  browRig(br) {
    const L = this.m.layers;
    const brows = br.brows.map((b) => {
      const box = L[b.layer];
      const el = this.layers[b.layer];
      el.style.transformOrigin =
        `${(((b.outer[0] - box.x) / box.w) * 100).toFixed(2)}% ${(((b.outer[1] - box.y) / box.h) * 100).toFixed(2)}%`;
      // which way the inner end turns for a positive angle (CSS: clockwise)
      const inward = b.inner[0] > b.outer[0] ? -1 : 1;
      const right = b.outer[0] > b.inner[0];   // the brow on the right of the picture
      return { el, h: box.h, inward, right };
    });
    return { keys: [br.bare, br.hair].filter(Boolean), brows, range: br.range };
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
    // The moving eyes replace the base's while no image expression (it brings its own
    // eyes) and no blink frame (cut from the base, with the iris in the middle) shows.
    if (this.gaze) {
      const on = !expr && !eyes;
      this.layers.eyes_empty.style.opacity = on ? 1 : 0;
      this.gaze.wrap.style.opacity = on ? 1 : 0;
      if (on) {
        const r = this.gaze.range;
        const gx = st.gazeX || 0, gy = st.gazeY || 0;
        const dx = gx * (gx < 0 ? r.left : r.right), dy = gy * (gy < 0 ? r.up : r.down);
        for (const { el, w, h } of this.gaze.els) {
          el.style.transform = `translate(${((dx / w) * 100).toFixed(2)}%, ${((dy / h) * 100).toFixed(2)}%)`;
        }
      }
    }
    // Brows: the base's own, moved, over the face without them. An image expression
    // brings its own brows, so they're hidden then.
    if (this.brows) {
      const on = !expr;
      for (const k of this.brows.keys) this.layers[k].style.opacity = on ? 1 : 0;
      const r = this.brows.range;
      for (const { el, h, inward, right } of this.brows.brows) {
        el.style.opacity = on ? 1 : 0;
        if (!on) continue;
        const side = st.browSide || 0;
        const raise = (st.brow || 0) * (1 + (right ? side : -side));
        const dy = raise > 0 ? -raise * r.up : -raise * r.down;
        const deg = (st.browTilt || 0) * r.tilt * inward;
        el.style.transform = `translate(0, ${((dy / h) * 100).toFixed(2)}%) rotate(${deg.toFixed(2)}deg)`;
      }
    }

    // Whole-image motion: one picture, so keep it subtle (sway and breathing).
    // No bob on loud syllables: on a flat image it reads as the mouth jumping.
    const tx = st.hx * 0.25, ty = (st.hy - st.level * 3 * st.speakAmt) * 0.2;
    const sy = 1 + st.breath * 0.004;
    this.rig.style.transform =
      `translate(${tx.toFixed(2)}%, ${ty.toFixed(2)}%) rotate(${(st.roll * 0.45).toFixed(2)}deg) scale(1, ${sy.toFixed(4)})`;
  }
}
