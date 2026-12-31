# Third-party files the page runs (unchanged copies)

Used by `web/tts.js`, which runs Piper voices in the page when there's no server.

| folder | what | version | licence | source |
|---|---|---|---|---|
| `ort/` | ONNX Runtime Web, the WebAssembly build (`ort.wasm.min.mjs`, `ort-wasm-simd-threaded.mjs`, `.wasm`) | 1.31.1 (npm `onnxruntime-web`) | MIT (`ort/LICENSE`) | https://github.com/microsoft/onnxruntime |
| `phonemizer/` | phonemizer.js: eSpeak NG compiled to WebAssembly, with its English data, and a small wrapper | 1.2.1 (npm `phonemizer`) | the wrapper Apache-2.0 (`LICENSE-phonemizer.js`); eSpeak NG inside it GPL-3.0-or-later (`COPYING-espeak-ng`) | https://github.com/xenova/phonemizer.js, eSpeak NG: https://github.com/espeak-ng/espeak-ng |

The voices themselves aren't here: `tts.js` downloads them from Piper's voice repository
(https://huggingface.co/rhasspy/piper-voices) on first use, and the browser caches them.

To update: `npm pack onnxruntime-web@<version> phonemizer@<version>` in an empty folder,
unpack, and copy the same files over.
