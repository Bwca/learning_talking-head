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
// Mood mouths: shown while silent by the recipes (speech mouths take over while talking).
const MOOD_MOUTHS = ['mouth_smile', 'mouth_laugh', 'mouth_frown', 'mouth_o'];
// Lid frames with no white to move irises in (closed in a smile): shown as they are.
const LID_FRAMES = ['eyes_smile'];
// The empty-eye frames the irises move in: at rest, wide open, squinting.
const EYE_FRAMES = ['eyes_empty', 'eyes_wide', 'eyes_squint'];

// Expressions made from the moving parts: an eye frame, the brows (raise, inner ends
// up, the right one higher; -1..1 like ?brows=) and a gaze. Used when the set has the
// parts. One with an eye frame replaces an expression image's eyes and brows (which
// would freeze the eyes; its mouth still shows while silent). Brows alone are weaker
// than a drawn expression, so those recipes are used only where there's no image.
//
// `mouth` is the mood mouth shown while silent and `blush` the blush's strength, each
// used when the set has it. `need` lists layers without which the recipe isn't used
// (a smile from the brows alone isn't one).
const RECIPES = {
  surprised: { lids: 'eyes_wide', brow: 1, mouth: 'mouth_o' },
  sad: { brow: 0.35, tilt: 1, mouth: 'mouth_frown' },
  angry: { lids: 'eyes_squint', brow: -1, tilt: -1, mouth: 'mouth_frown' },
  thinking: { brow: 0.45, side: 0.6, gaze: [0.55, -0.6] },
  smile: { brow: 0.2, mouth: 'mouth_smile', need: ['mouth_smile'] },
  laugh: { lids: 'eyes_smile', brow: 0.5, mouth: 'mouth_laugh', blush: 0.7, need: ['mouth_laugh'] },
  embarrassed: { brow: 0.3, tilt: 0.6, gaze: [0, 0.7], mouth: 'mouth_smile', blush: 1, need: ['blush'] },
  // Eye expressions: the irises alone. `eyes` moves them, which needs moving eyes:
  // `path` a timed gaze path (EYE_PATHS) that owns the gaze while it plays; `cross`
  // each iris toward the nose (negative: apart); `scale` the irises' size (small irises
  // read as shock, and sell crossed eyes); `noBlink` holds the eyes open (a number:
// for that many seconds, so a blink doesn't cut a roll short). Paths may go
// past the usual range (1) to 1.6, into the corners and up (the iris slides under
// the lids; not down, which would show the made-up top of an iris cut from the base).
  eyeroll: { brow: 0.3, side: 0.4, eyes: { path: 'roll', noBlink: 1.5 } },
  crosseyed: { brow: 0.6, tilt: 0.5, eyes: { cross: 1, scale: 0.75 } },
  dazed: { brow: 0.2, tilt: 0.7, eyes: { cross: -0.8, scale: 0.8, path: 'wobble' } },
  shifty: { brow: -0.5, tilt: -0.4, eyes: { path: 'shifty' } },
  sideeye: { brow: 0.1, side: 0.9, tilt: -0.4, eyes: { path: 'side' } },
  stare: { brow: 0.5, eyes: { scale: 0.72, gaze: [0, 0], noBlink: true } },
};

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const ease = (u) => u * u * (3 - 2 * u);
// Gaze paths, [x, y] (-1..1, x right, y down) at t seconds since the expression began.
const EYE_PATHS = {
  // up to one side, over the top, down the other, then left looking a little up
  roll(t) {
    const u = clamp((t - 0.15) / 1.1, 0, 1);
    if (u < 0.2) { const v = ease(u / 0.2); return [-1.4 * v, -0.6 * v]; }
    if (u < 0.8) { const a = Math.PI * (u - 0.2) / 0.6; return [-1.4 * Math.cos(a), -0.6 - Math.sin(a)]; }
    const v = ease((u - 0.8) / 0.2);
    return [1.4 - 1.4 * v, -0.6 + 0.45 * v];
  },
  // quick looks to one side and the other, held a moment each
  shifty(t) { return [1.4 * clamp(Math.sin((2 * Math.PI * t) / 2.4) * 5, -1, 1), 0.05]; },
  // a slow drift, as if unfocused
  wobble(t) { return [0.25 * Math.sin(t * 1.9), 0.25 * Math.sin(t * 1.3 + 1)]; },
  // a look to the side, kept there
  side(t) { return [1.5 * ease(clamp(t / 0.25, 0, 1)), 0.1]; },
};

export class SpriteRenderer {
  // 'over' | 'under': where the brows go against a layered set's hair, for every set
  // loaded from now on (?browhair=); null: as each set's manifest says
  static browHair = null;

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
    this.imagesOnly = false; // ?faces=images: expression images even where a recipe works
    // Expressions: expr_<n> is the upper face, exprm_<n> its mouth.
    this.images = Object.keys(manifest.layers)
      .filter((k) => k.startsWith('expr_')).map((k) => k.slice(5)).sort();
    const exprKeys = [
      ...this.images.map((n) => `exprm_${n}`),
      ...this.images.map((n) => `expr_${n}`),
    ];
    // Stack order: expressions, the blush (under the mouths, whose corners cross it),
    // speech and mood mouths, the eye frames each with its irises, blink frames (half
    // under closed), then the face without brows, and the brows and the layers over the
    // face (a layered set's hair in front). Brows go over that hair where the set asks
    // (browsOverHair, as anime draws them, so they show through a fringe), else under it.
    const g = manifest.gaze;
    const br = manifest.brows;
    const over = manifest.over || [];
    const browsOver = SpriteRenderer.browHair ? SpriteRenderer.browHair === 'over' : !!manifest.browsOverHair;
    this.browsOverHair = browsOver;
    const brows = br ? br.brows.map((b) => b.layer) : [];
    const browKeys = br ? (browsOver ? [br.bare, ...over, ...brows] : [br.bare, ...brows, ...over]) : over;
    this.gaze = null;
    const stack = [...exprKeys, 'blush', ...MOUTH_ORDER, ...MOOD_MOUTHS, ...EYE_FRAMES, ...LID_FRAMES,
      'eyes_half', 'eyes_closed', ...browKeys];
    for (const key of stack) {
      const box = manifest.layers[key];
      if (box) this.layers[key] = img(box.file, box);
      const frame = g?.frames?.[key];
      if (box && frame) {
        const rig = this.irises(frame, g.irises, baseUrl);
        if (rig) (this.gaze ??= {})[key] = rig;
      }
    }
    this.brows = br && browKeys.every((k) => this.layers[k]) ? this.browRig(br) : null;
    for (const k of over) if (this.layers[k]) this.layers[k].style.opacity = 1;
    // Resolve the viseme -> layer mapping against what this set actually has.
    this.mouthFor = {};
    for (const [vis, prefs] of Object.entries(MOUTH_FOR)) {
      this.mouthFor[vis] = prefs.find((k) => this.layers[k]) || null;
    }
  }

  // Moving eyes: the irises, cut from the base, drawn through an eye frame's whites
  // (a CSS mask), so they slide under the lids. Shifted per frame by the gaze.
  irises(frame, irises, baseUrl) {
    const { width: W, height: H, layers: L } = this.m;
    const mb = L[frame.mask];
    if (!mb || !irises.every((k) => L[k])) return null;
    const wrap = document.createElement('div');
    wrap.className = 'sprite-irises';
    const url = `url("${baseUrl}${mb.file}")`;
    Object.assign(wrap.style, {
      left: `${(mb.x / W) * 100}%`, top: `${(mb.y / H) * 100}%`,
      width: `${(mb.w / W) * 100}%`, height: `${(mb.h / H) * 100}%`,
      maskImage: url, webkitMaskImage: url, opacity: 0,
    });
    const mid = irises.reduce((a, k) => a + L[k].x + L[k].w / 2, 0) / irises.length;
    const els = irises.map((k) => {
      const b = L[k];
      const inward = b.x + b.w / 2 < mid ? 1 : -1;   // the way to the nose
      const el = document.createElement('img');
      el.src = baseUrl + b.file;
      el.alt = '';
      el.draggable = false;
      Object.assign(el.style, {
        left: `${((b.x - mb.x) / mb.w) * 100}%`, top: `${((b.y - mb.y) / mb.h) * 100}%`,
        width: `${(b.w / mb.w) * 100}%`,
      });
      wrap.append(el);
      return { el, w: b.w, h: b.h, inward };
    });
    this.rig.append(wrap);
    return { wrap, els, range: frame.range, rest: frame.rest || 0 };
  }

  // The recipe used for expression `n`, or null: one whose parts the set has, and
  // (when there's an image for it) only one with an eye frame.
  recipe(n) {
    const r = RECIPES[n];
    if (!r) return null;
    const fits = (!r.lids || this.gaze?.[r.lids] || (LID_FRAMES.includes(r.lids) && this.layers[r.lids])) &&
      (!r.gaze || this.gaze) && (!r.eyes || this.gaze?.eyes_empty) && (!(r.brow || r.tilt || r.side) || this.brows) &&
      (r.need || []).every((k) => this.layers[k]);
    if (!fits) return null;
    if (this.images.includes(n) && (this.imagesOnly || !r.lids || !this.gaze?.eyes_empty)) return null;
    return r;
  }

  /** Every expression this set can show: its images and the recipes it has parts for. */
  get expressions() {
    return [...new Set([...this.images, ...Object.keys(RECIPES).filter((n) => this.recipe(n))])].sort();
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
    return { keys: [br.bare], brows, range: br.range };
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
    const recipe = expr && this.recipe(expr);
    const image = expr && !recipe && this.images.includes(expr) ? expr : null;
    this.show(this.images.map((n) => `expr_${n}`), image && `expr_${image}`);
    // the recipes' brows and gaze, blended by the expressions' weights (smooth moves)
    const mix = { brow: 0, tilt: 0, side: 0, gx: 0, gy: 0, blush: 0, cross: 0, scale: 0, own: 0 };
    this.since ??= {};
    for (const [n, w] of Object.entries(ew)) {
      const r = w > 0.01 && this.recipe(n);
      if (!r) { delete this.since[n]; continue; }
      const e = r.eyes;
      if (e) {
        // the eye expressions own the gaze (idle glances fade out under them), at full
        // strength from half the expression's weight; a path's clock starts there
        const we = Math.min(1, 2 * w);
        if (w >= 0.5) this.since[n] ??= now;
        const t = this.since[n] ? (now - this.since[n]) / 1000 : 0;
        const [px, py] = e.path ? EYE_PATHS[e.path](t) : e.gaze || [0, 0];
        mix.gx += px * we; mix.gy += py * we; mix.own += we;
        mix.cross += (e.cross || 0) * we; mix.scale += ((e.scale || 1) - 1) * we;
      }
      mix.brow += (r.brow || 0) * w; mix.tilt += (r.tilt || 0) * w; mix.side += (r.side || 0) * w;
      mix.blush += (r.blush || 0) * w;
      if (r.gaze) { mix.gx += r.gaze[0] * w; mix.gy += r.gaze[1] * w; }
    }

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
    // At rest (not talking), an expression shows its own mouth: the recipe's mood mouth,
    // else the expression image's (e.g. the grin).
    let restMouth = null;
    if (expr && !st.speaking) {
      if (recipe?.mouth && this.layers[recipe.mouth]) restMouth = recipe.mouth;
      else if (this.layers[`exprm_${expr}`]) restMouth = `exprm_${expr}`;
    }
    const shown = this.mouth === 'base' ? restMouth : this.mouth;
    this.show([...this.images.map((n) => `exprm_${n}`), ...MOUTH_ORDER, ...MOOD_MOUTHS], shown);
    if (this.layers.blush) this.layers.blush.style.opacity = Math.min(1, mix.blush).toFixed(3);

    // Eyes: open -> half -> closed as discrete frames.
    const { eyes_half: half, eyes_closed: closed } = this.layers;
    // Blink frames are cut from the neutral face; expressions listed in noBlink
    // (brows pulled into the eye area) would be chopped by them, so don't blink then.
    let eyes = null;
    // a recipe's lids with no white (closed in a smile) show as they are, without blinks
    const nb = recipe?.eyes?.noBlink;
    const holdOpen = nb === true || (nb > 0 && (!this.since[expr] || now - this.since[expr] < nb * 1000));
    const lidFrame = recipe?.lids && LID_FRAMES.includes(recipe.lids) && this.layers[recipe.lids] ? recipe.lids : null;
    this.show(LID_FRAMES, lidFrame);
    if (lidFrame) eyes = null;
    else if (holdOpen || (image && (this.m.noBlink || []).includes(image))) eyes = null;
    else if (st.blink > 0.7 && closed) eyes = 'eyes_closed';
    else if (st.blink > 0.25) eyes = half ? 'eyes_half' : st.blink > 0.45 && closed ? 'eyes_closed' : null;
    this.show(['eyes_half', 'eyes_closed'], eyes);
    // The moving eyes replace the base's while no expression image (it brings its own
    // eyes) and no blink frame (cut from the base, with the iris in the middle) shows:
    // the recipe's eye frame if it has one, else the empty eye.
    if (this.gaze) {
      const on = !image && !eyes && !lidFrame;
      const want = recipe?.lids || 'eyes_empty';
      const frame = on && this.gaze[want] ? want : null;
      for (const [name, rig] of Object.entries(this.gaze)) {
        const vis = name === frame ? 1 : 0;
        this.layers[name].style.opacity = vis;
        rig.wrap.style.opacity = vis;
      }
      if (frame) {
        const r = this.gaze[frame].range;
        const idle = 1 - Math.min(1, mix.own);
        const far = 1 + 0.6 * Math.min(1, mix.own);   // the eye expressions reach the corners
        const gx = clamp((st.gazeX || 0) * idle + mix.gx, -far, far), gy = clamp((st.gazeY || 0) * idle + mix.gy, -far, 1);
        const scale = 1 + mix.scale;
        // whole source pixels: a sharp-edged iris moved by fractions of one blurs its
        // rim in and out, and reads as the iris changing size
        // (a squint's irises rest lower, their pupils in its slit)
        const dy = this.gaze[frame].rest + Math.round(gy * (gy < 0 ? r.up : r.down));
        for (const { el, w, h, inward } of this.gaze[frame].els) {
          // each eye on its own: crossed (toward the nose) or apart, by up to a fifth
          // of the iris's width (the usual range is too small for it to read); past
          // the white the iris slides under the lids
          const dx = Math.round(gx * (gx < 0 ? r.left : r.right) + mix.cross * inward * 0.2 * w);
          el.style.transform = `translate(${((dx / w) * 100).toFixed(2)}%, ${((dy / h) * 100).toFixed(2)}%)` +
            (scale !== 1 ? ` scale(${scale.toFixed(3)})` : '');
        }
      }
    }
    // Brows: the base's own, moved, over the face without them. An image expression
    // brings its own brows, so they're hidden then.
    if (this.brows) {
      const on = !image;
      for (const k of this.brows.keys) this.layers[k].style.opacity = on ? 1 : 0;
      const r = this.brows.range;
      for (const { el, h, inward, right } of this.brows.brows) {
        el.style.opacity = on ? 1 : 0;
        if (!on) continue;
        const side = (st.browSide || 0) + mix.side;
        const raise = Math.max(-1, Math.min(1.3, (st.brow || 0) + mix.brow)) * (1 + (right ? side : -side));
        const dy = raise > 0 ? -raise * r.up : -raise * r.down;
        const deg = Math.max(-1, Math.min(1, (st.browTilt || 0) + mix.tilt)) * r.tilt * inward;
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
