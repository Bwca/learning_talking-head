// The animation driver: plays the speech audio and turns its timed viseme cues, plus
// procedural idle behaviour (blinks, gaze, breathing, head sway), into a state that a
// renderer draws every frame. The renderer is a sprite set (sprite-renderer.js).

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const rand = (a, b) => a + Math.random() * (b - a);
// Frame-rate independent exponential approach.
const approach = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));

// The mouth shapes (Preston Blair / Rhubarb set, see server/visemes.py).
const VISEMES = ['X', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];

// Sum of incommensurate sines: cheap smooth pseudo-noise in [-1, 1].
function noise(t, seed) {
  return (Math.sin(t * 0.63 + seed) + Math.sin(t * 1.37 + seed * 2.1) * 0.6 + Math.sin(t * 2.71 + seed * 3.7) * 0.3) / 1.9;
}

export class Avatar {
  constructor() {
    this.visW = Object.fromEntries(VISEMES.map((k) => [k, k === 'X' ? 1 : 0]));
    this.expression = null; // name of the target expression (sprite sets), or null
    this.exprStrength = 1;
    this.exprW = {};
    this.renderer = null; // the SpriteRenderer that draws the state; nothing is drawn without one
    this.state = {
      brow: 0, browTilt: 0, browSide: 0, browSideT: 0, level: 0,
      gazeX: 0, gazeY: 0, gazeTX: 0, gazeTY: 0, nextGaze: 0,
      gesture: null, nextGesture: 6,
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
    let targetVis = 'X';
    let browTarget = 0;
    let dbg = '';
    if (this.pose) {
      targetVis = VISEMES.includes(this.pose) ? this.pose : 'X'; // static pose for tuning (?pose=D)
      dbg = this.pose;
    } else if (this.speech) {
      const st = this.speechTime() + 0.03; // slight anticipation, mouths lead sound
      const { cues } = this.speech;
      while (this.speech.idx < cues.length - 1 && cues[this.speech.idx].end <= st) this.speech.idx++;
      const cue = cues[this.speech.idx];
      if (cue && st >= cue.start && st < cue.end) {
        targetVis = VISEMES.includes(cue.viseme) ? cue.viseme : 'B';
        dbg = `${cue.viseme}  ${cue.ph}`;
      }
      for (const q of this.speech.questions) {
        if (st > q.start + (q.end - q.start) * 0.45 && st < q.end + 0.4) {
          browTarget = 1;
          // each question picks how lopsided its raise is: mostly even, now and then one brow
          if (q.side === undefined) q.side = Math.random() < 0.35 ? rand(-0.5, 0.5) : 0;
          s.browSideT = q.side;
        }
      }
    }
    if (this.expression && !(this.expression in this.exprW)) this.exprW[this.expression] = 0;
    for (const k in this.exprW) {
      this.exprW[k] = approach(this.exprW[k], k === this.expression ? this.exprStrength : 0, 3, dt);
    }
    for (const k in this.visW) this.visW[k] = approach(this.visW[k], k === targetVis ? 1 : 0, 32, dt);
    if (this.debug) this.debug.textContent = dbg || '·';

    // ---- brows: up on questions, a little with loudness ----
    // (the sprite set moves its brows by code: raise, tilt of the inner ends, one side more)
    if (!browTarget) s.browSideT = 0;
    let tiltT = 0;
    if (this.browHold) [browTarget, tiltT, s.browSideT] = this.browHold; // ?brows=raise,tilt,side
    s.brow = approach(s.brow, browTarget + (this.browHold ? 0 : s.level * 0.25 * s.speakAmt), 6, dt);
    s.browTilt = approach(s.browTilt, tiltT, 6, dt);
    s.browSide = approach(s.browSide, s.browSideT, 4, dt);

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

    // ---- gaze (saccades, and now and then an idle eye gesture) ----
    // Idle, the eyes now and then do something on purpose rather than drift: a glance
    // aside, a look around the room, a look up as if thinking, a glance down. Each is a
    // list of [x, y, seconds] holds; the saccades wait while one plays.
    const idle = !this.speech && !this.expression && !this.gazeHold;
    if (!idle) s.gesture = null;
    else if (!s.gesture && t >= s.nextGesture) {
      const side = Math.random() < 0.5 ? -1 : 1;
      const gestures = [
        [[0.85 * side, 0.05, 0.55], [0, 0, 0.3]],                          // glance aside
        [[-0.75, -0.1, 0.8], [0.75, -0.1, 0.9], [0, 0, 0.3]],              // look around
        [[0.5 * side, -0.75, 1.4], [0.15 * side, -0.2, 0.4]],              // look up, thinking
        [[0.2 * side, 0.65, 0.9], [0, 0, 0.3]],                            // glance down
      ];
      s.gesture = { steps: gestures[Math.floor(Math.random() * gestures.length)], i: 0, until: t };
      s.gesture.until = t + s.gesture.steps[0][2];
    }
    if (s.gesture) {
      const g = s.gesture;
      [s.gazeTX, s.gazeTY] = g.steps[g.i];
      if (t >= g.until) {
        if (++g.i < g.steps.length) g.until = t + g.steps[g.i][2];
        else { s.gesture = null; s.nextGesture = t + rand(7, 16); s.nextGaze = t + rand(0.8, 2); }
      }
    } else if (t >= s.nextGaze) {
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
    if (this.gazeHold) [s.gazeTX, s.gazeTY] = this.gazeHold; // ?gaze=x,y holds it, for tuning
    s.gazeX = approach(s.gazeX, s.gazeTX, 35, dt);
    s.gazeY = approach(s.gazeY, s.gazeTY, 35, dt);

    // ---- body and head motion ----
    const breath = Math.sin(t * (2 * Math.PI / 4.2));
    const amp = 1 + s.speakAmt * 1.6;
    const roll = noise(t * 0.8, 1) * 1.6 * amp + s.gazeX * 1.2;
    const hx = noise(t * 0.7, 5) * 2 * amp + s.gazeX * 2;
    const hy = breath * 1.2 + noise(t, 9) * 1.2 * amp + s.level * 3 * s.speakAmt - s.brow * 1.2;
    this.renderer?.render({ visW: this.visW, expr: this.exprW, speaking: !!this.speech, blink, brow: s.brow,
      browTilt: s.browTilt, browSide: s.browSide,
      level: s.level, speakAmt: s.speakAmt, breath, roll, hx, hy, gazeX: s.gazeX, gazeY: s.gazeY });
    requestAnimationFrame(this.frame);
  };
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
