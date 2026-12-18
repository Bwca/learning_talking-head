// @ts-check
/** Reading images for providers that send them inline. */

import { readFileSync } from "node:fs";
import { extname } from "node:path";

const MIME = { ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp" };

/**
 * @param {string} path
 * @returns {{ mime: string, base64: string }}
 */
export function readImage(path) {
  const mime = MIME[/** @type {keyof typeof MIME} */ (extname(path).toLowerCase())];
  if (!mime) throw new Error(`unsupported image type: ${path}`);
  return { mime, base64: readFileSync(path).toString("base64") };
}
