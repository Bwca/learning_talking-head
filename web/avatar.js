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
      { g: $('#eye-l', svg), clip: $('#eye-l-clip-path', svg), cx: 165, cy: 240, tilt: 1 },
      { g: $('#eye-r', svg), clip: $('#eye-r-clip-path', svg), cx: 235, cy: 240, tilt: -1 },
    ];

    this.mouth = { ...VISEMES.X };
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
    let browTarget = 0;
    let dbg = '';
    if (this.pose) {
      target = VISEMES[this.pose] || VISEMES.X; // static pose for tuning (?pose=D)
      dbg = this.pose;
    } else if (this.speech) {
      const st = this.speechTime() + 0.03; // slight anticipation, mouths lead sound
      const { cues } = this.speech;
      while (this.speech.idx < cues.length - 1 && cues[this.speech.idx].end <= st) this.speech.idx++;
      const cue = cues[this.speech.idx];
      if (cue && st >= cue.start && st < cue.end) {
        target = VISEMES[cue.viseme] || VISEMES.B;
        dbg = `${cue.viseme}  ${cue.ph}`;
      }
      for (const q of this.speech.questions) {
        if (st > q.start + (q.end - q.start) * 0.45 && st < q.end + 0.4) browTarget = 1;
      }
    }
    for (const p of PARAMS) this.mouth[p] = approach(this.mouth[p], target[p], 28, dt);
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
    this.el.body.setAttribute('transform', `translate(0 ${(breath * 1.2).toFixed(2)})`);
    this.el.head.setAttribute('transform',
      `translate(${hx.toFixed(2)} ${hy.toFixed(2)}) rotate(${roll.toFixed(2)} 200 380)`);

    this.renderEyes(blink, s);
    this.renderBrows(s.brow);
    this.renderMouth(s);

    requestAnimationFrame(this.frame);
  };

  renderEyes(blink, s) {
    const open = (1 - blink) * (1 - 0.18 * s.smile) * (1 + 0.12 * s.brow);
    const w = 19, h = 12.5;
    for (const e of this.eyes) {
      const { cx, cy, tilt } = e;
      const lx = cx - w, ly = cy + tilt;      // outer corners slightly tilted
      const rx = cx + w, ry = cy - tilt;
      const mid = cy + 2 * (1 - open);
      const top = mid - h * open;
      const bot = mid + h * 0.7 * open;
      const cTop = 2 * top - cy, cBot = 2 * bot - cy; // quadratic control for given peak
      const outline = `M${lx} ${ly} Q${cx} ${cTop.toFixed(2)} ${rx} ${ry} Q${cx} ${cBot.toFixed(2)} ${lx} ${ly}Z`;
      e.clip.setAttribute('d', outline);
      e.g.querySelector('.eye-white').setAttribute('d', outline);
      e.g.querySelector('.lid').setAttribute('d', `M${lx - 2} ${ly + 1} Q${cx} ${cTop.toFixed(2)} ${rx + 2} ${ry + 1}`);
      e.g.querySelector('.iris').setAttribute('transform',
        `translate(${(cx + s.gazeX * 6).toFixed(2)} ${(cy + 1 + s.gazeY * 4).toFixed(2)})`);
    }
  }

  renderBrows(brow) {
    const dy = -brow * 7;
    this.el.browL.setAttribute('transform', `translate(0 ${dy.toFixed(2)}) rotate(${(-brow * 4).toFixed(2)} 165 208)`);
    this.el.browR.setAttribute('transform', `translate(0 ${dy.toFixed(2)}) rotate(${(brow * 4).toFixed(2)} 235 208)`);
  }

  renderMouth(s) {
    const m = this.mouth;
    const cx = 200, cy = 323;
    const levelBoost = this.speech ? 0.75 + 0.5 * s.level : 1;
    const H = m.open * 36 * levelBoost;
    const W = 21 + 16 * m.width - 8 * m.round - 2 * m.press;
    const corner = cy - s.smile * 4.5 * (1 - m.round);
    const yTop = cy - H * 0.42;
    const yBot = cy + H * 0.58;
    const k = 0.55 + 0.3 * m.round;
    const ctl = (y) => ((y - 0.25 * corner) / 0.75).toFixed(2); // cubic control for mid-point y
    const d = `M${cx - W} ${corner} C${cx - W * k} ${ctl(yTop)} ${cx + W * k} ${ctl(yTop)} ${cx + W} ${corner}` +
              ` C${cx + W * k} ${ctl(yBot)} ${cx - W * k} ${ctl(yBot)} ${cx - W} ${corner}Z`;

    this.el.mouthInside.setAttribute('d', d);
    this.el.mouthClip.setAttribute('d', d);
    this.el.lips.setAttribute('d', d);
    this.el.lips.setAttribute('stroke-width', (3.4 + 1.4 * m.round + 1.8 * m.press).toFixed(2));

    this.el.teethTop.setAttribute('y', (yTop - 4).toFixed(2));
    this.el.teethTop.setAttribute('height', (4 + 6 * m.teethTop).toFixed(2));
    this.el.teethBot.setAttribute('y', (yBot - 6 * m.teethBot).toFixed(2));
    this.el.teethBot.setAttribute('height', '12');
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
