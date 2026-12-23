import { Avatar } from './avatar.js';
import { SpriteRenderer } from './sprite-renderer.js';
import { PuppetRenderer } from './puppet-renderer.js';
import { setupMouthTest } from './mouth-test.js';

const avatar = new Avatar(document.getElementById('avatar'));
const $ = (id) => document.getElementById(id);

// ?pose=D freezes the mouth on one viseme, handy for tuning shapes.
avatar.pose = new URLSearchParams(location.search).get('pose');

// What the page offers to say. A sprite avatar can bring its own persona
// ("persona" in its avatar.json, copied into manifest.json); the vector face
// and avatars without one get these neutral lines. None of them sets off an
// automatic expression; pick one in the Expression list to see it.
const DEFAULT_PERSONA = {
  name: '',
  lines: [
    "Hello. This is a short test of the talking head. Whatever you type here is turned into speech, and the mouth follows along.",
    "The quick brown fox jumps over the lazy dog, while five or six big jet planes zoom quietly by.",
    "Rain is expected later this afternoon, with clear skies returning by the weekend.",
    "Water boils at one hundred degrees Celsius at sea level, and freezes at zero.",
    "Please read the instructions carefully, then choose one of the options below.",
    "That is all for now.",
  ],
};

function showPersona(persona) {
  const lines = persona?.lines?.length ? persona.lines : DEFAULT_PERSONA.lines;
  $('presets').replaceChildren(...lines.map((p) => {
    const b = document.createElement('button');
    b.textContent = p.length > 34 ? p.slice(0, 32) + '…' : p;
    b.title = p;
    b.onclick = () => { $('text').value = p; speak(p); };
    return b;
  }));
  $('text').value = lines[0];
}
showPersona(null);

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
  $('status').textContent = 'Synthesising…';
  try {
    const res = await fetch('/api/say', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ text, speed }),
    });
    if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
    const data = await res.json();
    $('status').textContent = `Speaking at ${speed.toFixed(2)}× (${data.duration.toFixed(1)}s audio, synthesised in ${data.synth_ms} ms)`;
    $('speak').disabled = false;
    mouthTest.showCues(data.cues, opts.expect);
    if (auto) avatar.expression = guessExpression(text);
    const me = (current = { text, opts });
    await avatar.speak(b64ToBytes(data.audio), data.cues);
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

const mouthTest = setupMouthTest({ avatar, say: speak, root: $('mouth-test'), caption: $('caption') });

$('speak').onclick = () => speak();

// ---- expressions (sprite sets only) ----
// Until an LLM picks expressions, "auto" guesses one from keywords in the text.
const EXPR_RULES = [
  ['smile', /\b(thanks?|thank you|brilliant|great|glad|welcome|wonderful|nice|excellent|pleasure|congrat\w*)\b/i],
  ['sad', /\b(sorry|unfortunately|regret|sadly)\b/i],
  // (no \b after ! or ?: there is no word boundary between "!" and a space)
  ['surprised', /\b(wow|impressive|amazing)\b|\b(really\?|oh!)/i],
  ['angry', /\b(how dare|outrageous|furious|unacceptable|not acceptable)\b|\benough!/i],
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

// ---- avatar selection: built-in vector face or an image sprite set ----
async function useAvatar(name) {
  const svg = $('avatar'), stage = $('sprite-stage');
  if (!name) {
    avatar.renderer = null;
    svg.style.display = '';
    stage.hidden = true;
  } else {
    try {
      $('status').textContent = name.startsWith('puppet:') ? 'Loading puppet…' : $('status').textContent;
      avatar.renderer = name.startsWith('puppet:')
        ? await PuppetRenderer.load(stage, name.slice(7))
        : await SpriteRenderer.load(stage, name);
      if (name.startsWith('puppet:')) $('status').textContent = 'Ready.';
      svg.style.display = 'none';
      stage.hidden = false;
    } catch (err) {
      $('status').textContent = `Error: ${err.message}`;
      return;
    }
  }
  fillExpressions();
  showPersona(avatar.renderer?.m?.persona);
  mouthTest.refresh();
  const url = new URL(location);
  if (name) url.searchParams.set('avatar', name); else url.searchParams.delete('avatar');
  history.replaceState(null, '', url);
}

(async () => {
  try {
    const names = await (await fetch('sprites/index.json')).json();
    for (const n of names) $('avatar-select').append(new Option(n, n));
  } catch { /* no sprite sets yet */ }
  for (const p of await PuppetRenderer.list()) $('avatar-select').append(new Option(`${p.name} (Inochi2D)`, `puppet:${p.name}`));
  const wanted = new URLSearchParams(location.search).get('avatar');
  if (wanted) { $('avatar-select').value = wanted; await useAvatar(wanted); }
  const wantedExpr = new URLSearchParams(location.search).get('expr');
  if (wantedExpr) { $('expr-select').value = wantedExpr; $('expr-select').onchange(); }
  $('avatar-select').onchange = (e) => useAvatar(e.target.value);
})();
