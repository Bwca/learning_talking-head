// Renders the avatar from image sprites (base + feathered eye/mouth layers),
// driven by the same animation state as the vector face.

// Which mouth layer to show for each viseme, in order of preference.
// X/A (rest, closed lips) show the base image's closed mouth.
const MOUTH_FOR = {
  B: ['mouth_B', 'mouth_C'],
  C: ['mouth_C', 'mouth_D', 'mouth_B'],
  D: ['mouth_D', 'mouth_C'],
  E: ['mouth_C', 'mouth_F', 'mouth_D'],
  F: ['mouth_F', 'mouth_C'],
  G: ['mouth_B', 'mouth_C'],
  H: ['mouth_C', 'mouth_B', 'mouth_D'],
};
const MOUTH_ORDER = ['mouth_B', 'mouth_C', 'mouth_D', 'mouth_F'];
const clamp01 = (v) => Math.min(1, Math.max(0, v));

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
    // Stack order: mouths, then eyes (half under closed), then brows.
    for (const key of [...MOUTH_ORDER, 'eyes_half', 'eyes_closed', 'brows_up']) {
      const box = manifest.layers[key];
      if (box) this.layers[key] = img(box.file, box);
    }
    // Resolve the viseme -> layer mapping against what this set actually has.
    this.mouthFor = {};
    for (const [vis, prefs] of Object.entries(MOUTH_FOR)) {
      this.mouthFor[vis] = prefs.find((k) => this.layers[k]) || null;
    }
  }

  render(st) {
    // Mouth: turn smoothed viseme weights into per-layer weights, then into
    // stacked opacities so the composite equals the weighted blend.
    const w = Object.fromEntries(MOUTH_ORDER.map((k) => [k, 0]));
    let wBase = 0;
    for (const [vis, weight] of Object.entries(st.visW)) {
      const key = this.mouthFor[vis];
      if (key) w[key] += weight; else wBase += weight;
    }
    let acc = wBase;
    for (const key of MOUTH_ORDER) {
      const el = this.layers[key];
      if (!el) continue;
      acc += w[key];
      el.style.opacity = acc > 1e-4 ? (w[key] / acc).toFixed(3) : 0;
    }

    // Eyes: half-closed first, then fully closed on top.
    const { eyes_half: half, eyes_closed: closed } = this.layers;
    if (half) {
      half.style.opacity = clamp01(st.blink * 2).toFixed(3);
      if (closed) closed.style.opacity = clamp01(st.blink * 2 - 1).toFixed(3);
    } else if (closed) {
      closed.style.opacity = clamp01((st.blink - 0.25) / 0.5).toFixed(3);
    }
    if (this.layers.brows_up) this.layers.brows_up.style.opacity = clamp01(st.brow).toFixed(3);

    // Whole-image motion: one picture, so keep it subtle (sway, breathing, a
    // small bob on loud syllables).
    const tx = st.hx * 0.25, ty = st.hy * 0.2;
    const sy = 1 + st.breath * 0.004 + st.level * st.speakAmt * 0.008;
    this.rig.style.transform =
      `translate(${tx.toFixed(2)}%, ${ty.toFixed(2)}%) rotate(${(st.roll * 0.45).toFixed(2)}deg) scale(1, ${sy.toFixed(4)})`;
  }
}
