import { Avatar } from './avatar.js';

const avatar = new Avatar(document.getElementById('avatar'));
const $ = (id) => document.getElementById(id);

// ?pose=D freezes the mouth on one viseme, handy for tuning shapes.
avatar.pose = new URLSearchParams(location.search).get('pose');

const PRESETS = [
  "Hi there, and thanks for joining us today. My name is Ada, and I'll be running your interview. Before we start, could you tell me a little about yourself?",
  "Can you walk me through a project you're especially proud of?",
  "Tell me about a time you disagreed with a colleague. How did you handle it?",
  "Where do you see yourself in five years?",
  "Brilliant. That's all from me for now. Do you have any questions for us?",
];

for (const p of PRESETS) {
  const b = document.createElement('button');
  b.textContent = p.length > 34 ? p.slice(0, 32) + '…' : p;
  b.title = p;
  b.onclick = () => { $('text').value = p; speak(); };
  $('presets').append(b);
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

async function speak() {
  const text = $('text').value.trim();
  if (!text) return;
  avatar.ensureAudio(); // must happen inside the click handler (autoplay policy)
  $('speak').disabled = true;
  $('status').textContent = 'Synthesising…';
  try {
    const res = await fetch('/api/say', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ text, speed: Number($('speed').value) }),
    });
    if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
    const data = await res.json();
    $('status').textContent = `Speaking (${data.duration.toFixed(1)}s audio, synthesised in ${data.synth_ms} ms)`;
    $('speak').disabled = false;
    await avatar.speak(b64ToBytes(data.audio), data.cues);
    $('status').textContent = 'Ready.';
  } catch (err) {
    $('status').textContent = `Error: ${err.message}`;
    $('speak').disabled = false;
  }
}

$('speak').onclick = speak;
