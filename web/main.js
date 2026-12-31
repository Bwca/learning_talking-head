import { Avatar } from './avatar.js';
import { SpriteRenderer } from './sprite-renderer.js';
import { setupMouthTest } from './mouth-test.js';

const avatar = new Avatar();
const $ = (id) => document.getElementById(id);

// ?pose=D freezes the mouth on one viseme, handy for tuning shapes.
avatar.pose = new URLSearchParams(location.search).get('pose');
// ?gaze=x,y holds the eyes looking one way (-1..1 each; x right, y down), for tuning.
const gazeParam = new URLSearchParams(location.search).get('gaze');
if (gazeParam) avatar.gazeHold = gazeParam.split(',').map(Number).map((v) => Math.max(-1, Math.min(1, v || 0)));
// ?brows=raise,tilt,side holds the brows (-1..1 each: raise up, inner ends up, the right
// brow higher than the left), for tuning.
const browParam = new URLSearchParams(location.search).get('brows');
if (browParam) {
  const v = browParam.split(',').map(Number).map((x) => Math.max(-1, Math.min(1, x || 0)));
  avatar.browHold = [v[0] || 0, v[1] || 0, v[2] || 0];
}
// ?browhair=over|under puts the brows over or under a layered set's hair, to compare
// (by default, as the set's avatar.json says: under unless "browsOverHair": true).
const browHair = new URLSearchParams(location.search).get('browhair');
if (browHair === 'over' || browHair === 'under') SpriteRenderer.browHair = browHair;

// Live: the server synthesises any text. Without it (a static copy, e.g. GitHub Pages)
// the page plays speech pre-rendered by scripts/build_demo.py (web/demo/) for the lines
// it offers, and runs Piper itself for anything else (tts.js: the voice is downloaded
// the first time). demo/voices.json says which voice to run for each of the server's
// and its cue lead; demo/visemes.json holds the server's cue tables. The server marks
// every response (X-Talking-Head); asking for the page itself works on any host, where
// asking for an API answered 404 on a static one.
const live = await fetch(location.pathname, { method: 'HEAD', cache: 'no-store' })
  .then((r) => r.headers.get('x-talking-head') === 'server').catch(() => false);
const getJson = (url) => fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null);
const demo = live ? null : await getJson('demo/lines.json');
const browserVoices = live ? null : await getJson('demo/voices.json');
const tables = browserVoices ? await getJson('demo/visemes.json') : null;
const tts = browserVoices && tables ? await import('./tts.js').catch(() => null) : null;
const inPage = !!tts?.supported();
// (a clip names its voice; `default` marks the server's default voice, used for avatars
// that name none)
const clipFor = (text, speed, voice) =>
  demo?.find((l) => l.text === text && l.speed === speed && (voice ? l.voice === voice : l.default));

// What the page offers to say (web/default-lines.json): neutral lines, and lines that set
// off an automatic expression, offered when the avatar has expressions. An avatar can
// bring its own lines instead ("persona" in its avatar.json, copied into manifest.json).
const DEFAULT_LINES = await fetch('default-lines.json').then((r) => r.json()).catch(() => ({ lines: [] }));

function showPersona(persona) {
  const lines = persona?.lines?.length ? persona.lines : DEFAULT_LINES.lines;
  const expressive = avatar.renderer?.expressions?.length ? DEFAULT_LINES.expressive || [] : [];
  const button = (p, cls) => {
    const b = document.createElement('button');
    b.textContent = p.length > 34 ? p.slice(0, 32) + '…' : p;
    b.title = cls ? `${p} (sets off an expression in auto mode)` : p;
    if (cls) b.className = cls;
    b.onclick = () => { $('text').value = p; speak(p); };
    return b;
  };
  $('presets').replaceChildren(...lines.map((p) => button(p)), ...expressive.map((p) => button(p, 'expressive')));
  $('text').value = lines[0] || '';
}

// Without the server, a choice: the pre-rendered clips where there's one (instant), or
// every line made in the page (?speech=page).
const speechParam = new URLSearchParams(location.search).get('speech');
if (!live && inPage && demo) {
  $('speech-select').parentElement.hidden = false;
  if (speechParam === 'page' || speechParam === 'clips') $('speech-select').value = speechParam;
  $('speech-select').onchange = () => {
    const url = new URL(location);
    url.searchParams.set('speech', $('speech-select').value);
    history.replaceState(null, '', url);
  };
}
const useClips = () => !inPage || $('speech-select').value !== 'page';

if (!live) {
  $('demo-note').hidden = false;
  if (!inPage) {
    // only the pre-rendered lines
    $('demo-note-any').hidden = true;
    $('demo-note-fixed').hidden = false;
    $('text').readOnly = true;
    $('speed').disabled = true;
  }
  if (!demo && !inPage) $('demo-note').textContent = 'No speech server and no pre-rendered speech (web/demo/) found: run scripts/run.sh.';
}

// Speech made in the page: the voice the page runs for the chosen one (a smaller one of
// the same speaker where the server's is too slow there), downloaded once.
async function sayInPage(text, speed) {
  const want = currentVoice() || browserVoices.default;
  const v = browserVoices.voices[want] || { browser: want, lead: browserVoices.lead };
  const t0 = performance.now();
  const first = !(await tts.isCached(v.browser));
  if (first) $('status').textContent = 'Downloading the voice (once; the browser keeps it)…';
  const voice = await tts.loadVoice(v.browser, (done, total) => {
    $('status').textContent = `Downloading the voice (once; the browser keeps it): ${(done / 1e6).toFixed(0)}` +
      (total ? ` / ${(total / 1e6).toFixed(0)} MB` : ' MB');
  });
  $('status').textContent = 'Synthesising in the page…';
  const tSynth = performance.now();
  const r = await voice.say(text, { speed, tables, lead: v.lead });
  return { data: { duration: r.duration, cues: r.cues, synth_ms: Math.round(performance.now() - tSynth),
    load_ms: first ? Math.round(tSynth - t0) : 0 }, wav: r.wav };
}

$('show-debug').onchange = (e) => {
  $('debug').hidden = !e.target.checked;
  avatar.debug = e.target.checked ? $('debug') : null;
};

function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

let current = null; // what is being said: {text, opts}, to re-say it when the speed changes

async function speak(text = $('text').value.trim(), opts = {}) {
  if (!text) return;
  const speed = opts.speed ?? Number($('speed').value);
  const auto = (opts.auto ?? true) && $('expr-select').value === 'auto';
  avatar.ensureAudio(); // must happen inside the click handler (autoplay policy)
  $('speak').disabled = true;
  $('status').textContent = live ? 'Synthesising…' : 'Loading…';
  try {
    let data, wav;
    if (live) {
      const res = await fetch('/api/say', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ text, speed, voice: currentVoice() }),
      });
      if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
      data = await res.json();
      wav = b64ToBytes(data.audio);
      $('status').textContent = `Speaking at ${speed.toFixed(2)}× (${data.duration.toFixed(1)}s audio, synthesised in ${data.synth_ms} ms)`;
    } else if (useClips() && (data = clipFor(text, speed, currentVoice()))) {
      const res = await fetch('demo/' + data.file);
      if (!res.ok) throw new Error(`${res.status} demo/${data.file}`);
      wav = await res.arrayBuffer();
      $('status').textContent = `Speaking (${data.duration.toFixed(1)}s, pre-rendered)`;
    } else if (inPage) {
      ({ data, wav } = await sayInPage(text, speed));
      $('status').textContent = `Speaking at ${speed.toFixed(2)}× (${data.duration.toFixed(1)}s audio, synthesised ` +
        `in the page in ${data.synth_ms} ms${data.load_ms ? `, the voice loaded in ${(data.load_ms / 1000).toFixed(1)} s` : ''})`;
    } else {
      throw new Error('this demo can only say its pre-rendered lines');
    }
    $('speak').disabled = false;
    mouthTest.showCues(data.cues, opts.expect);
    if (auto) avatar.expression = guessExpression(text);
    const me = (current = { text, opts });
    await avatar.speak(wav, data.cues);
    if (current !== me) return; // replaced by a newer utterance
    current = null;
    if (auto) setTimeout(() => { if ($('expr-select').value === 'auto') avatar.expression = null; }, 1200);
    $('status').textContent = 'Ready.';
  } catch (err) {
    $('status').textContent = `Error: ${err.message}`;
    $('speak').disabled = false;
  }
}

// Speed: Piper's length scale. It applies when speech is synthesised, so moving the
// slider mid-sentence says the sentence again at the new speed.
const showSpeed = () => { $('speed-value').textContent = `${Number($('speed').value).toFixed(2)}×`; };
$('speed').oninput = showSpeed;
$('speed').onchange = () => {
  showSpeed();
  if (current && avatar.speech) speak(current.text, { ...current.opts, speed: undefined });
};
showSpeed();

const mouthTest = setupMouthTest({ avatar, say: speak, root: $('mouth-test'), caption: $('caption'),
  visemesUrl: live ? '/api/visemes' : 'demo/visemes.json' });

$('speak').onclick = () => speak();

// ---- expressions ----
// Until an LLM picks expressions, "auto" guesses one from keywords in the text.
const EXPR_RULES = [
  ['laugh', /\b(ha(ha)+|lol|hilarious|so funny)\b/i],
  ['embarrassed', /\b(oops|embarrass\w*|you flatter me|blush\w*)\b/i],
  ['smile', /\b(thanks?|thank you|brilliant|great|glad|welcome|wonderful|nice|excellent|pleasure|congrat\w*)\b/i],
  ['sad', /\b(sorry|unfortunately|regret|sadly)\b/i],
  // (no \b after ! or ?: there is no word boundary between "!" and a space)
  ['surprised', /\b(wow|impressive|amazing)\b|\b(really\?|oh!)/i],
  ['angry', /\b(how dare|outrageous|furious|unacceptable|not acceptable)\b|\benough!/i],
  // the eye expressions, after the others (a sentence with both reads as the other)
  ['eyeroll', /\b(ugh|seriously|whatever|yeah,? right)\b/i],
  ['shifty', /\b(act natural|nobody saw|nothing to see|i didn'?t do it)\b/i],
  ['sideeye', /\b(suspicious|uh-huh|sure you did|if you say so)\b/i],
  ['stare', /\b(oh no|i can'?t even|speechless)\b/i],
  ['crosseyed', /\b(derp|cross-eyed|my brain hurts)\b/i],
  ['dazed', /\b(dizzy|dazed|my head is spinning)\b/i],
];
function guessExpression(text) {
  const have = avatar.renderer?.expressions || [];
  for (const [name, re] of EXPR_RULES) if (have.includes(name) && re.test(text)) return name;
  return null;
}

function fillExpressions() {
  const sel = $('expr-select');
  const have = avatar.renderer?.expressions || [];
  const keep = sel.value;
  sel.replaceChildren(new Option('auto', 'auto'), new Option('neutral', ''));
  for (const n of have) sel.append(new Option(n, n));
  sel.value = [...sel.options].some((o) => o.value === keep) ? keep : 'auto';
  sel.parentElement.hidden = have.length === 0;
  sel.onchange();
}
$('expr-select').onchange = () => {
  const v = $('expr-select').value;
  avatar.expression = v === 'auto' ? null : v || null;
};

// ---- avatar selection: one of the sprite sets in web/sprites/ ----
// The avatar's voices ("voices" in its avatar.json: {label: Piper voice}); a choice is
// offered when it has more than one. None: the server's default voice.
function fillVoices() {
  const voices = avatar.renderer?.m.voices || {};
  const sel = $('voice-select');
  const keep = sel.selectedOptions[0]?.text;
  sel.replaceChildren(...Object.entries(voices).map(([label, v]) => new Option(label, v)));
  const again = [...sel.options].find((o) => o.text === keep);
  if (again) sel.value = again.value;
  sel.parentElement.hidden = sel.options.length < 2;
}
const currentVoice = () => $('voice-select').value || null;

async function useAvatar(name) {
  try {
    avatar.renderer = await SpriteRenderer.load($('sprite-stage'), name);
    // ?faces=images: show expression images even where moving parts could make them
    avatar.renderer.imagesOnly = new URLSearchParams(location.search).get('faces') === 'images';
  } catch (err) {
    $('status').textContent = `Error: ${err.message}`;
    return;
  }
  $('avatar-select').value = name;
  fillExpressions();
  fillVoices();
  showPersona(avatar.renderer.m.persona);
  mouthTest.refresh();
  const url = new URL(location);
  url.searchParams.set('avatar', name);
  history.replaceState(null, '', url);
}

(async () => {
  let names = [];
  try {
    names = await (await fetch('sprites/index.json')).json();
  } catch { /* handled below */ }
  if (!names.length) {
    $('status').textContent = 'No avatars built yet: see docs/workflow.md.';
    $('speak').disabled = true;
    return;
  }
  for (const n of names) $('avatar-select').append(new Option(n, n));
  const wanted = new URLSearchParams(location.search).get('avatar');
  await useAvatar(names.includes(wanted) ? wanted : names[0]);
  const wantedExpr = new URLSearchParams(location.search).get('expr');
  if (wantedExpr) { $('expr-select').value = wantedExpr; $('expr-select').onchange(); }
  $('avatar-select').onchange = (e) => useAvatar(e.target.value);
})();
