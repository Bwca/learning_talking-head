// Piper in the page: speech without the server. The same voices, the same steps as
// server/app.py (Piper's own, ported): espeak-ng (WebAssembly, vendor/phonemizer)
// turns the text into phonemes clause by clause, Piper's phoneme id map turns them
// into ids, and the voice model runs in ONNX Runtime Web (vendor/ort). The model is
// patched in memory, as Piper's include_alignments does, so it also returns how many
// samples each phoneme id got: the alignments the lip sync is built on (cues.js).
//
// Voices are downloaded from Piper's voice repository on Hugging Face the first time
// and kept in the browser's cache (they're 60+ MB, too big for the repository).

import * as ort from './vendor/ort/ort.wasm.min.mjs';
import { phonemize } from './vendor/phonemizer/phonemizer.js';
import { alignmentsToCues } from './cues.js';

const VOICE_REPO = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/';
const CACHE = 'piper-voices-v1';
// The tensor Piper's patch_voice_with_alignment marks as an output: per phoneme id, its
// length in frames (Ceil of the predicted durations). The same in every Piper voice.
const DURATIONS = '/Ceil_output_0';
const SENTENCE_PAUSE = 0.3; // seconds between sentences, as on the server
// a clause ends at punctuation followed by a space (not "5.50"); a sentence at . ! ? …
// (also after "Mr.": Piper's espeak-ng makes it a sentence too)
const TERMINATORS = /([.,;:!?…]+)(?=\s|$)/g;

ort.env.wasm.wasmPaths = new URL('./vendor/ort/', import.meta.url).href;
// Threads need a cross-origin isolated page (SharedArrayBuffer); GitHub Pages isn't.
ort.env.wasm.numThreads = globalThis.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1;
// the model runs in a worker, so the face keeps moving while a sentence is made
ort.env.wasm.proxy = typeof Worker !== 'undefined';

/** Piper's voice repository path for a voice name: en_US-norman-medium -> en/en_US/norman/medium/... */
export function voiceUrl(name) {
  const [region, speaker, quality] = name.split('-');
  return `${VOICE_REPO}${region.split('_')[0]}/${region}/${speaker}/${quality}/${name}`;
}

/** Whether this browser can run it. */
export const supported = () => typeof WebAssembly === 'object' && typeof fetch === 'function';

const loaded = new Map(); // name -> Promise<Voice>

/** A voice, downloaded (or taken from the cache) and ready. `onProgress(done, total)` in bytes. */
export function loadVoice(name, onProgress = () => {}) {
  if (!loaded.has(name)) {
    const p = Voice.create(name, onProgress);
    p.catch(() => loaded.delete(name)); // let a failed download be tried again
    loaded.set(name, p);
  }
  return loaded.get(name);
}

/** Whether a voice is in the browser's cache already (no download needed). */
export async function isCached(name) {
  if (!('caches' in globalThis)) return false;
  return !!(await (await caches.open(CACHE)).match(voiceUrl(name) + '.onnx'));
}

/** A voice from its files' contents (a model served from elsewhere, and the tests). */
export const voiceFromBytes = (name, config, model) => Voice.fromBytes(name, config, model);

class Voice {
  static async create(name, onProgress) {
    const config = JSON.parse(new TextDecoder().decode(await fetchCached(voiceUrl(name) + '.onnx.json')));
    return Voice.fromBytes(name, config, await fetchCached(voiceUrl(name) + '.onnx', onProgress));
  }

  static async fromBytes(name, config, model) {
    const session = await ort.InferenceSession.create(withOutput(model, DURATIONS), { executionProviders: ['wasm'] });
    if (!session.outputNames.includes(DURATIONS)) throw new Error(`${name} gives no phoneme durations`);
    return new Voice(name, config, session);
  }

  constructor(name, config, session) {
    this.name = name;
    this.config = config;
    this.session = session;
    this.queue = Promise.resolve(); // one sentence at a time through the model
  }

  /**
   * Speech for `text`, as /api/say returns it: {duration, cues, wav (ArrayBuffer)}.
   * @param {object} tables the cue tables (GET /api/visemes)
   * @param {number} lead seconds the cues are moved earlier (the server's CUE_LEAD for this voice)
   * @param {object} noise {noise_scale, noise_w} instead of the voice's (0 and 0: the same
   *   speech every time, for comparing with the server)
   */
  async say(text, { speed = 1, tables, lead = 0.035, noise = null }) {
    const rate = this.config.audio.sample_rate;
    const pieces = [];
    let cues = [];
    let offset = 0;
    for (const phonemes of await this.sentences(text)) {
      const { audio, alignments } = await this.run(phonemes, speed, noise);
      if (pieces.length) {
        pieces.push(new Float32Array(Math.round(SENTENCE_PAUSE * rate)));
        offset += SENTENCE_PAUSE;
      }
      cues = cues.concat(alignmentsToCues(alignments, rate, offset - lead, tables));
      pieces.push(audio);
      offset += audio.length / rate;
    }
    if (!pieces.length) throw new Error('Nothing to say');
    cues = cues.filter((c) => c.end > 0); // the lead can push the first one before 0
    if (cues.length) cues[0].start = Math.max(0, cues[0].start);
    const samples = concat(pieces);
    return { duration: Math.round((samples.length / rate) * 1000) / 1000, cues, wav: wav(samples, rate) };
  }

  // Text -> one phoneme list per sentence, as Piper's EspeakPhonemizer makes them: each
  // clause's phonemes, its terminator (kept: the voice was trained with it), a space
  // after a clause that doesn't end the sentence, split into Unicode code points (NFD).
  async sentences(text) {
    const voice = this.config.espeak?.voice || 'en-us';
    const out = [];
    let sentence = '';
    for (const { words, mark, end } of clauses(text)) {
      const phonemes = words.trim() ? (await phonemize(words, voice)).join(' ').replace(/\([^)]+\)/g, '') : '';
      sentence += phonemes + mark + (end ? '' : ' ');
      if (end) { out.push([...sentence.normalize('NFD')]); sentence = ''; }
    }
    if (sentence.trim()) out.push([...sentence.trimEnd().normalize('NFD')]);
    return out.filter((s) => s.length);
  }

  // One sentence through the model: its audio (normalised, as Piper does) and per
  // phoneme the number of samples it got (Piper's alignment step).
  run(phonemes, speed, noise) {
    const job = this.queue.then(async () => {
      const map = this.config.phoneme_id_map;
      const pad = map._ || [0];
      const ids = [...map['^'], ...pad];
      const groups = [{ phoneme: '^', n: map['^'].length + pad.length }];
      for (const p of phonemes) {
        if (!map[p]) { groups.push({ phoneme: p, n: 0 }); continue; } // skipped, as Piper does
        ids.push(...map[p], ...pad);
        groups.push({ phoneme: p, n: map[p].length + pad.length });
      }
      ids.push(...map.$);
      groups.push({ phoneme: '$', n: map.$.length });
      const inf = { ...this.config.inference, ...noise };
      const result = await this.session.run({
        input: new ort.Tensor('int64', BigInt64Array.from(ids, BigInt), [1, ids.length]),
        input_lengths: new ort.Tensor('int64', BigInt64Array.from([BigInt(ids.length)]), [1]),
        scales: new ort.Tensor('float32', Float32Array.from([
          inf.noise_scale ?? 0.667, (inf.length_scale ?? 1) / speed, inf.noise_w ?? 0.8]), [3]),
      });
      const audio = normalise(result.output.data);
      const hop = this.config.hop_length || 256;
      const frames = result[DURATIONS].data;
      const alignments = [];
      let i = 0;
      for (const g of groups) {
        let samples = 0;
        for (let k = 0; k < g.n; k++) samples += Math.trunc(frames[i++] * hop);
        alignments.push({ phoneme: g.phoneme, samples });
      }
      return { audio, alignments };
    });
    this.queue = job.catch(() => {});
    return job;
  }
}

/** Text -> clauses: {words, mark (the terminator kept for the voice), end (of a sentence)}. */
export function clauses(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(TERMINATORS)) {
    const words = text.slice(last, m.index);
    const run = m[1];
    const mark = run.includes('?') ? '?' : run.includes('!') ? '!' : run[0] === '…' ? '.' : run[0];
    const end = /[.!?…]/.test(run);
    out.push({ words, mark, end });
    last = m.index + run.length;
  }
  const tail = text.slice(last);
  if (tail.trim()) out.push({ words: tail, mark: '', end: true });
  return out;
}

/**
 * The model with one more graph output, as Piper's patch_voice_with_alignment does, by
 * editing the protobuf bytes: ModelProto.graph (field 7) gets one more GraphProto.output
 * (field 12), a ValueInfoProto holding only the tensor's name (field 1).
 */
export function withOutput(model, name) {
  let i = 0;
  while (i < model.length) {
    const start = i;
    let tag;
    [tag, i] = varint(model, i);
    const field = Math.floor(tag / 8), wire = tag % 8;
    if (wire === 0) { [, i] = varint(model, i); continue; }
    if (wire === 1) { i += 8; continue; }
    if (wire === 5) { i += 4; continue; }
    if (wire !== 2) throw new Error(`not an ONNX model (wire type ${wire})`);
    let len;
    [len, i] = varint(model, i);
    if (field !== 7) { i += len; continue; }
    const bytes = new TextEncoder().encode(name);
    const info = [0x0a, ...encode(bytes.length), ...bytes];
    const extra = [0x62, ...encode(info.length), ...info];
    const graphLen = encode(len + extra.length);
    const out = new Uint8Array(start + 1 + graphLen.length + len + extra.length + (model.length - i - len));
    let o = 0;
    out.set(model.subarray(0, start), o); o += start;
    out[o++] = 0x3a; // field 7, length-delimited
    out.set(graphLen, o); o += graphLen.length;
    out.set(model.subarray(i, i + len), o); o += len;
    out.set(extra, o); o += extra.length;
    out.set(model.subarray(i + len), o);
    return out;
  }
  throw new Error('not an ONNX model (no graph)');
}

function varint(buf, i) {
  let v = 0, scale = 1, b;
  do { b = buf[i++]; v += (b & 0x7f) * scale; scale *= 128; } while (b & 0x80);
  return [v, i];
}

function encode(n) {
  const out = [];
  do { let b = n % 128; n = Math.floor(n / 128); if (n) b |= 0x80; out.push(b); } while (n);
  return out;
}

async function fetchCached(url, onProgress = () => {}) {
  const cache = 'caches' in globalThis ? await caches.open(CACHE) : null;
  const hit = cache && (await cache.match(url));
  if (hit) return new Uint8Array(await hit.arrayBuffer());
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status} ${url}`);
  const total = Number(res.headers.get('content-length')) || 0;
  const reader = res.body.getReader();
  const chunks = [];
  let done = 0;
  for (;;) {
    const { value, done: end } = await reader.read();
    if (end) break;
    chunks.push(value);
    done += value.length;
    onProgress(done, total);
  }
  const bytes = concat(chunks, Uint8Array);
  if (cache) await cache.put(url, new Response(bytes, { headers: { 'content-type': 'application/octet-stream' } }));
  return bytes;
}

function normalise(audio) {
  let max = 0;
  for (const v of audio) max = Math.max(max, Math.abs(v));
  const out = new Float32Array(audio.length);
  if (max < 1e-8) return out;
  for (let i = 0; i < audio.length; i++) out[i] = Math.max(-1, Math.min(1, audio[i] / max));
  return out;
}

function concat(parts, Type = Float32Array) {
  const out = new Type(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

// 16-bit mono WAV, as the server sends
function wav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); str(8, 'WAVE');
  str(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, 'data'); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) v.setInt16(44 + i * 2, Math.round(samples[i] * 32767), true);
  return buf;
}
