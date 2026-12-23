// Renders an Inochi2D puppet (rigged, mesh-deformed 2D art) with Inox2D compiled to
// WebAssembly (puppet-wasm/), driven by the same animation state as the other faces:
// the smoothed mouth parameters from the speech cues, blinks, gaze, breathing, head motion.

import init, { PuppetView } from './puppet/pkg/talking_head_puppet.js';

let wasmReady = null;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
// Inox2D skips a parameter whose value is exactly (0, 0), so the puppet would fall
// back to its drawn pose (for Aka's mouth that's open). Keep values off zero.
const off0 = (v) => (Math.abs(v) < 1e-3 ? 1e-3 : v);

// Parameter names of the official example puppets (and the usual Inochi2D rig).
const P = {
  mouth: 'Mouth:: Shape',          // x: form (0 frown, 0.5 neutral, 1 smile), y: open
  blinkL: 'Eye:: Left:: Blink',
  blinkR: 'Eye:: Right:: Blink',
  eyeL: 'Eye:: Left:: Move',
  eyeR: 'Eye:: Right:: Move',
  head: 'Head:: Yaw-Pitch',
  roll: 'Head:: Roll',
  body: 'Body:: Yaw-Pitch',
  breath: 'Breath',
};

export class PuppetRenderer {
  static async list() {
    try {
      const res = await fetch('puppets/index.json');
      return res.ok ? await res.json() : [];
    } catch { return []; }
  }

  static async load(container, name) {
    const entry = (await PuppetRenderer.list()).find((p) => p.name === name);
    if (!entry) throw new Error(`puppet "${name}" not found in puppets/index.json`);
    wasmReady ??= init();
    const [res] = await Promise.all([fetch('puppets/' + entry.file), wasmReady]);
    if (!res.ok) throw new Error(`puppets/${entry.file} is missing; put it in web/puppets/ (see docs/inochi2d-puppets.md)`);
    const bytes = new Uint8Array(await res.arrayBuffer());
    return new PuppetRenderer(container, entry, bytes);
  }

  constructor(container, entry, bytes) {
    this.m = entry;                 // main.js reads .m.persona, like a sprite manifest
    this.expressions = ['smile'];   // a smile is the mouth's form axis; the rig has no others
    container.replaceChildren();
    const rig = document.createElement('div');
    rig.className = 'sprite-rig puppet-rig';
    this.canvas = document.createElement('canvas');
    rig.append(this.canvas);
    if (entry.credit) {
      const credit = document.createElement('a');
      credit.className = 'puppet-credit';
      credit.textContent = entry.credit;
      credit.href = entry.licenseURL || '#';
      credit.target = '_blank';
      credit.rel = 'noopener';
      rig.append(credit);
    }
    container.append(rig);
    this.size();
    this.view = new PuppetView(this.canvas, bytes);
    this.camera();
    this.resizer = new ResizeObserver(() => { this.size(); this.view.resize(this.canvas.width, this.canvas.height); this.camera(); });
    this.resizer.observe(rig);
    this.last = performance.now();
  }

  // For the mouth test's "Shown:" note.
  describeMouth(v) {
    return v === 'A' || v === 'X' ? 'puppet mouth, closed' : `puppet mouth (open and form from viseme ${v})`;
  }

  size() {
    const r = this.canvas.parentElement.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.max(1, Math.round(r.width * dpr));
    this.canvas.height = Math.max(1, Math.round(r.height * dpr));
  }

  camera() {
    const c = this.m.camera || {};
    this.view.set_camera(c.x || 0, c.y || 0, this.canvas.height / (c.height || 1000));
  }

  render(st) {
    const now = performance.now();
    const dt = (now - this.last) / 1000;
    this.last = now;
    const m = st.mouth || {};
    const smile = st.expr?.smile || 0;

    // Mouth. The rig has two axes, open and form, so the viseme parameters are folded in:
    // wide shapes lean to the smile side, rounded ones (oo, oh) to the narrow, frowning side,
    // and a smile expression lifts the corners. Lips pressed (m, b, p) close it fully.
    const open = clamp((m.open || 0) * 0.95 * (1 - (m.press || 0)), 0.01, 1);
    const form = clamp(0.5 + ((m.width ?? 0.5) - 0.5) * 0.5 - (m.round || 0) * 0.3 + 0.35 * smile, 0.02, 1);
    this.view.set_param(P.mouth, form, open);

    const blink = clamp(st.blink || 0, 0, 1);
    this.view.set_param(P.blinkL, off0(blink), 0);
    this.view.set_param(P.blinkR, off0(blink), 0);
    this.view.set_param(P.eyeL, off0(clamp(st.gazeX || 0, -1, 1)), 0);
    this.view.set_param(P.eyeR, off0(clamp(st.gazeX || 0, -1, 1)), 0);

    // Head and body. The vector face moves in SVG units; here the same signals become
    // small turns of the rig (it is drawn for about +-30 degrees at 1).
    const yaw = clamp((st.hx || 0) / 6 + (st.gazeX || 0) * 0.15, -1, 1);
    const pitch = clamp(-(st.hy || 0) / 8 - (st.gazeY || 0) * 0.1, -1, 1);
    this.view.set_param(P.head, off0(yaw), pitch);
    this.view.set_param(P.roll, off0(clamp((st.roll || 0) / 8, -1, 1)), 0);
    this.view.set_param(P.body, off0(yaw * 0.3), pitch * 0.2);
    this.view.set_param(P.breath, off0(((st.breath || 0) + 1) / 2), 0);

    this.view.frame(dt);
  }
}
