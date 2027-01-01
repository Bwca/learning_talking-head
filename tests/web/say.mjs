// Says each line with Piper in the page's code (web/tts.js), from a local voice, with
// the sampling noise off; prints {phonemes, cues, duration} per line as JSON. Used by
// tests/test_browser_tts.py to compare with the server.
//   node tests/web/say.mjs VOICE_DIR VOICE TABLES_JSON LEAD "line" ...
import fs from 'node:fs';
import { voiceFromBytes } from '../../web/tts.js';

const [dir, name, tablesJson, lead, ...lines] = process.argv.slice(2);
const config = JSON.parse(fs.readFileSync(`${dir}/${name}.onnx.json`, 'utf8'));
const voice = await voiceFromBytes(name, config, new Uint8Array(fs.readFileSync(`${dir}/${name}.onnx`)));
const tables = JSON.parse(tablesJson);
const out = [];
for (const text of lines) {
  const phonemes = (await voice.sentences(text)).map((s) => s.join(''));
  const r = await voice.say(text, { tables, lead: Number(lead), noise: { noise_scale: 0, noise_w: 0 } });
  out.push({ phonemes, cues: r.cues, duration: r.duration });
}
console.log(JSON.stringify(out));
