// 2D talking-head renderer: parametric SVG face driven by timed viseme cues
// plus procedural idle behaviour (blinks, gaze, breathing, head motion).

const $ = (sel, root = document) => root.querySelector(sel);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const rand = (a, b) => a + Math.random() * (b - a);
// Frame-rate independent exponential approach.
const approach = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));

// Mouth parameters per viseme (Preston Blair / Rhubarb set, see server/visemes.py).
const VISEMES = {
  X: { open: 0.0,  width: 0.5,  round: 0.0, press: 0, teethTop: 0,   teethBot: 0,   tongue: 0 },
  A: { open: 0.0,  width: 0.42, round: 0.1, press: 1, teethTop: 0,   teethBot: 0,   tongue: 0 },
  B: { open: 0.2,  width: 0.72, round: 0.0, press: 0, teethTop: 1,   teethBot: 1,   tongue: 0.1 },
  C: { open: 0.5,  width: 0.66, round: 0.0, press: 0, teethTop: 0.8, teethBot: 0.3, tongue: 0.3 },
  D: { open: 0.9,  width: 0.6,  round: 0.1, press: 0, teethTop: 0.7, teethBot: 0.2, tongue: 0.4 },
  E: { open: 0.45, width: 0.4,  round: 0.55, press: 0, teethTop: 0.5, teethBot: 0,  tongue: 0.2 },
  F: { open: 0.34, width: 0.12, round: 1.0, press: 0, teethTop: 0,   teethBot: 0,   tongue: 0 },
  G: { open: 0.12, width: 0.58, round: 0.0, press: 0, teethTop: 1.4, teethBot: 0,   tongue: 0 },
  H: { open: 0.45, width: 0.62, round: 0.0, press: 0, teethTop: 0.7, teethBot: 0.2, tongue: 1.0 },
};
const PARAMS = Object.keys(VISEMES.X);

// Sum of incommensurate sines: cheap smooth pseudo-noise in [-1, 1].
function noise(t, seed) {
  return (Math.sin(t * 0.63 + seed) + Math.sin(t * 1.37 + seed * 2.1) * 0.6 + Math.sin(t * 2.71 + seed * 3.7) * 0.3) / 1.9;
}

export class Avatar {
  constructor(svg) {
    this.svg = svg;
    this.el = {
      head: $('#head', svg),
      body: $('#body', svg),
      mouthInside: $('#mouth-inside', svg),
      mouthClip: $('#mouth-clip-path', svg),
      lips: $('#lips', svg),
      teethTop: $('#teeth-top', svg),
      teethBot: $('#teeth-bottom', svg),
      tongue: $('#tongue', svg),
      browL: $('#brow-l', svg),
      browR: $('#brow-r', svg),
    };
    this.eyes = [
      { g: $('#eye-l', svg), clip: $('#eye-l-clip-path', svg), cx: 162, cy: 252, outer: -1 },
      { g: $('#eye-r', svg), clip: $('#eye-r-clip-path', svg), cx: 238, cy: 252, outer: 1 },
    ];

    this.mouth = { ...VISEMES.X };
    this.visW = Object.fromEntries(Object.keys(VISEMES).map((k) => [k, k === 'X' ? 1 : 0]));
    this.expression = null; // name of the target expression (sprite sets), or null
    this.exprStrength = 1;
    this.exprW = {};
    this.renderer = null; // optional alternative renderer (e.g. SpriteRenderer)
    this.state = {
      smile: 0.7, brow: 0, level: 0,
      gazeX: 0, gazeY: 0, gazeTX: 0, gazeTY: 0, nextGaze: 0,
      blinkStart: -1, nextBlink: 1.5, doubleBlink: false,
      speakAmt: 0,
    };
    this.speech = null; // { cues, questions, startAt, idx }
    this.debug = null;

    this.ctx = null;
    this.analyser = null;
    this.buf = null;

    this.t0 = performance.now();
    this.last = this.t0;
    requestAnimationFrame(this.frame);
  }

  ensureAudio() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 1024;
      this.analyser.connect(this.ctx.destination);
      this.buf = new Float32Array(this.analyser.fftSize);
    }
    return this.ctx;
  }

  /** Play audio (ArrayBuffer of WAV) while lip-syncing to cues. Resolves when done. */
  async speak(wavBytes, cues) {
    const ctx = this.ensureAudio();
    if (ctx.state === 'suspended') await ctx.resume();
    this.stop();
    const audio = await ctx.decodeAudioData(wavBytes);

    const src = ctx.createBufferSource();
    src.buffer = audio;
    src.connect(this.analyser);

    const startAt = ctx.currentTime + 0.05;
    this.speech = { cues, questions: findQuestions(cues), startAt, idx: 0, src };
    // A fresh blink and a look at the listener as speech starts reads as natural.
    this.state.nextBlink = this.now() + rand(0.1, 0.4);
    this.state.gazeTX = 0; this.state.gazeTY = 0;

    return new Promise((resolve) => {
      src.onended = () => { if (this.speech?.src === src) this.speech = null; resolve(); };
      src.start(startAt);
    });
  }

  stop() {
    if (this.speech) {
      const { src } = this.speech;
      this.speech = null;
      try { src.stop(); } catch { /* not started */ }
    }
  }

  now() { return (performance.now() - this.t0) / 1000; }

  /** Current position in the speech audio, compensating for output latency. */
  speechTime() {
    const ctx = this.ctx;
    return ctx.currentTime - this.speech.startAt - (ctx.outputLatency || ctx.baseLatency || 0);
  }

  frame = (ms) => {
    const dt = Math.min(0.05, (ms - this.last) / 1000);
    this.last = ms;
    const t = this.now();
    const s = this.state;

    // ---- audio level (drives emphasis) ----
    let level = 0;
    if (this.speech && this.analyser) {
      this.analyser.getFloatTimeDomainData(this.buf);
      let sum = 0;
      for (const v of this.buf) sum += v * v;
      level = clamp(Math.sqrt(sum / this.buf.length) * 5, 0, 1);
    }
    s.level = approach(s.level, level, level > s.level ? 30 : 8, dt);
    s.speakAmt = approach(s.speakAmt, this.speech ? 1 : 0, 4, dt);

    // ---- mouth target from cues ----
    let target = VISEMES.X;
    let targetVis = 'X';
    let browTarget = 0;
    let dbg = '';
    if (this.pose) {
      target = VISEMES[this.pose] || VISEMES.X; // static pose for tuning (?pose=D)
      targetVis = VISEMES[this.pose] ? this.pose : 'X';
      dbg = this.pose;
    } else if (this.speech) {
      const st = this.speechTime() + 0.03; // slight anticipation, mouths lead sound
      const { cues } = this.speech;
      while (this.speech.idx < cues.length - 1 && cues[this.speech.idx].end <= st) this.speech.idx++;
      const cue = cues[this.speech.idx];
      if (cue && st >= cue.start && st < cue.end) {
        target = VISEMES[cue.viseme] || VISEMES.B;
        targetVis = VISEMES[cue.viseme] ? cue.viseme : 'B';
        dbg = `${cue.viseme}  ${cue.ph}`;
      }
      for (const q of this.speech.questions) {
        if (st > q.start + (q.end - q.start) * 0.45 && st < q.end + 0.4) browTarget = 1;
      }
    }
    for (const p of PARAMS) this.mouth[p] = approach(this.mouth[p], target[p], 28, dt);
    if (this.expression && !(this.expression in this.exprW)) this.exprW[this.expression] = 0;
    for (const k in this.exprW) {
      this.exprW[k] = approach(this.exprW[k], k === this.expression ? this.exprStrength : 0, 3, dt);
    }
    for (const k in this.visW) this.visW[k] = approach(this.visW[k], k === targetVis ? 1 : 0, 32, dt);
    if (this.debug) this.debug.textContent = dbg || '·';

    // ---- expression ----
    s.smile = approach(s.smile, this.speech || this.pose ? 0.3 : 0.7, 3, dt);
    s.brow = approach(s.brow, browTarget + s.level * 0.25 * s.speakAmt, 6, dt);

    // ---- blinking ----
    if (s.blinkStart < 0 && t >= s.nextBlink) {
      s.blinkStart = t;
    }
    let blink = 0;
    if (s.blinkStart >= 0) {
      const b = t - s.blinkStart;
      if (b < 0.07) blink = b / 0.07;
      else if (b < 0.1) blink = 1;
      else if (b < 0.22) blink = 1 - (b - 0.1) / 0.12;
      else {
        s.blinkStart = -1;
        const again = !s.doubleBlink && Math.random() < 0.15;
        s.doubleBlink = again;
        s.nextBlink = t + (again ? 0.12 : rand(2, 5.5));
      }
    }

    // ---- gaze (saccades) ----
    if (t >= s.nextGaze) {
      if (this.speech) {
        // Mostly hold eye contact, occasionally glance away as if thinking.
        const away = Math.random() < 0.2;
        s.gazeTX = away ? rand(-0.8, 0.8) : rand(-0.15, 0.15);
        s.gazeTY = away ? rand(-0.7, -0.2) : rand(-0.1, 0.1);
        s.nextGaze = t + (away ? rand(0.4, 0.9) : rand(1, 2.5));
      } else {
        s.gazeTX = Math.random() < 0.5 ? rand(-0.2, 0.2) : rand(-0.8, 0.8);
        s.gazeTY = rand(-0.4, 0.3);
        s.nextGaze = t + rand(0.8, 3.2);
      }
    }
    s.gazeX = approach(s.gazeX, s.gazeTX, 35, dt);
    s.gazeY = approach(s.gazeY, s.gazeTY, 35, dt);

    // ---- body and head motion ----
    const breath = Math.sin(t * (2 * Math.PI / 4.2));
    const amp = 1 + s.speakAmt * 1.6;
    const roll = noise(t * 0.8, 1) * 1.6 * amp + s.gazeX * 1.2;
    const hx = noise(t * 0.7, 5) * 2 * amp + s.gazeX * 2;
    const hy = breath * 1.2 + noise(t, 9) * 1.2 * amp + s.level * 3 * s.speakAmt - s.brow * 1.2;
    if (this.renderer) {
      this.renderer.render({ visW: this.visW, expr: this.exprW, speaking: !!this.speech, blink, brow: s.brow, level: s.level, speakAmt: s.speakAmt, breath, roll, hx, hy,
        mouth: this.mouth, gazeX: s.gazeX, gazeY: s.gazeY });
      requestAnimationFrame(this.frame);
      return;
    }

    this.el.body.setAttribute('transform', `translate(0 ${(breath * 1.2).toFixed(2)})`);
    this.el.head.setAttribute('transform',
      `translate(${hx.toFixed(2)} ${hy.toFixed(2)}) rotate(${roll.toFixed(2)} 200 380)`);

    this.renderEyes(blink, s);
    this.renderBrows(s.brow);
    this.renderMouth(s);

    requestAnimationFrame(this.frame);
  };

  renderEyes(blink, s) {
    const open = (1 - blink) * (1 - 0.15 * s.smile) * (1 + 0.1 * s.brow);
    const w = 24, h = 24;          // anime eyes: wide and tall
    const f = (n) => n.toFixed(2);
    for (const e of this.eyes) {
      const { cx, cy, outer } = e;
      // corners: outer one sits a little lower, softer look
      const ox = cx + outer * w, oy = cy + 2;
      const ix = cx - outer * w, iy = cy - 1;
      const [lx, ly, rx, ry] = outer < 0 ? [ox, oy, ix, iy] : [ix, iy, ox, oy];
      const mid = cy + 4 * (1 - open);          // lids meet slightly low
      const top = mid - h * open;
      const bot = mid + h * 0.85 * open;
      const cTop = 2 * top - cy, cBot = 2 * bot - cy;
      const outline = `M${lx} ${ly} Q${cx} ${f(cTop)} ${rx} ${ry} Q${cx} ${f(cBot)} ${lx} ${ly}Z`;
      e.clip.setAttribute('d', outline);
      e.g.querySelector('.eye-white').setAttribute('d', outline);

      // thick upper lash line with a small flick at the outer corner
      const flick = `${ox + outer * 2} ${oy}`;
      const upper = (outer < 0
        ? `M${flick} L${lx} ${ly} Q${cx} ${f(cTop)} ${rx + 1} ${ry + 1}`
        : `M${lx - 1} ${ly + 1} Q${cx} ${f(cTop)} ${rx} ${ry} L${flick}`);
      // solid lash wing at the outer corner, anchored on the lid curve
      const wing = (() => {
          const P = (u) => {
            const t = outer < 0 ? u : 1 - u;
            return [(1 - t) ** 2 * lx + 2 * t * (1 - t) * cx + t * t * rx,
                    (1 - t) ** 2 * ly + 2 * t * (1 - t) * cTop + t * t * ry];
          };
          const [x0, y0] = P(0.02), [x1, y1] = P(0.3);
          const tx = x0 + outer * 8, ty = y0 - 6 * open - 3;
          return ` M${f(x0)} ${f(y0)} L${f(tx)} ${f(ty)} Q${f((tx + x1) / 2)} ${f(Math.min(ty, y1) - 2)} ${f(x1)} ${f(y1)} Z`;
        })();
      e.g.querySelector('.lid').setAttribute('d', upper);
      e.g.querySelector('.lash-wing').setAttribute('d', wing);
      e.g.querySelector('.lid-shadow').setAttribute('d', `M${lx} ${ly + 3} Q${cx} ${f(cTop + 4)} ${rx} ${ry + 3}`);

      // short lower lash along the outer part of the bottom curve
      const pt = (t) => { // bottom quadratic from inner corner (t=0) to outer corner (t=1)
        const u = 1 - t;
        return [u * u * ix + 2 * u * t * cx + t * t * ox, u * u * iy + 2 * u * t * cBot + t * t * oy];
      };
      const pts = [0.55, 0.7, 0.85, 0.97].map(pt);
      e.g.querySelector('.lash-low').setAttribute('d',
        'M' + pts.map(([x, y]) => `${f(x)} ${f(y + 1)}`).join(' L'));
      e.g.querySelector('.lash-low').setAttribute('opacity', f(clamp(open * 1.5, 0, 1)));

      e.g.querySelector('.iris').setAttribute('transform',
        `translate(${f(cx + s.gazeX * 6)} ${f(cy + 3 + s.gazeY * 4)})`);
    }
  }

  renderBrows(brow) {
    const dy = -brow * 6;
    this.el.browL.setAttribute('transform', `translate(0 ${dy.toFixed(2)}) rotate(${(-brow * 4).toFixed(2)} 160 213)`);
    this.el.browR.setAttribute('transform', `translate(0 ${dy.toFixed(2)}) rotate(${(brow * 4).toFixed(2)} 240 213)`);
  }

  renderMouth(s) {
    const m = this.mouth;
    const cx = 200, cy = 318;
    const levelBoost = this.speech ? 0.75 + 0.5 * s.level : 1;
    const H = m.open * 26 * levelBoost;
    const W = 10 + 11 * m.width - 4 * m.round - 1.5 * m.press;
    const corner = cy - s.smile * 3 * (1 - m.round);
    const yTop = cy - H * 0.4;
    const yBot = cy + H * 0.6;
    const k = 0.55 + 0.3 * m.round;
    const ctl = (y) => ((y - 0.25 * corner) / 0.75).toFixed(2); // cubic control for mid-point y
    const d = `M${cx - W} ${corner} C${cx - W * k} ${ctl(yTop)} ${cx + W * k} ${ctl(yTop)} ${cx + W} ${corner}` +
              ` C${cx + W * k} ${ctl(yBot)} ${cx - W * k} ${ctl(yBot)} ${cx - W} ${corner}Z`;

    this.el.mouthInside.setAttribute('d', d);
    this.el.mouthClip.setAttribute('d', d);
    this.el.lips.setAttribute('d', d);
    this.el.lips.setAttribute('stroke-width', (1.6 + 0.6 * m.round + 0.6 * m.press).toFixed(2));

    this.el.teethTop.setAttribute('y', (yTop - 3).toFixed(2));
    this.el.teethTop.setAttribute('height', (3 + 4 * m.teethTop).toFixed(2));
    this.el.teethBot.setAttribute('y', (yBot - 4 * m.teethBot).toFixed(2));
    this.el.teethBot.setAttribute('height', '10');
    this.el.tongue.setAttribute('cy', (yBot + 2 - m.tongue * H * 0.4).toFixed(2));
  }

}

/** Sentences ending in '?' as {start, end} time ranges, from boundary cues. */
function findQuestions(cues) {
  const out = [];
  let start = 0;
  for (const c of cues) {
    if (c.ph.includes('$')) {
      if (c.ph.includes('?')) out.push({ start, end: c.end });
      start = c.end;
    }
  }
  return out;
}
