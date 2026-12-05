import path from 'node:path';
import { createCanvas, loadImage, GlobalFonts } from '@napi-rs/canvas';
import { ROOT } from './paths.js';

// Liberation Sans is metric-compatible with Arial (the font the Flask app used).
GlobalFonts.registerFromPath(path.join(ROOT, 'assets/fonts/LiberationSans-Regular.ttf'), 'Watermark');

const FONT_SIZE = 35, MARGIN = 30, LINE_SPACING = 6;
const PHOTO_W = 972, PHOTO_H = 1296;

/** Bottom-right, right-aligned text block with a +2px black shadow (port of add_watermark). */
function drawWatermark(ctx, w, h, text) {
  ctx.font = `${FONT_SIZE}px Watermark`;
  ctx.textBaseline = 'top';
  const lines = text.split('\n').map((line) => {
    const m = ctx.measureText(line);
    return { line, w: m.width, h: m.actualBoundingBoxAscent + m.actualBoundingBoxDescent || FONT_SIZE };
  });
  const total = lines.reduce((s, l) => s + l.h, 0) + LINE_SPACING * (lines.length - 1);
  let y = h - total - MARGIN;
  for (const l of lines) {
    const x = w - l.w - MARGIN;
    ctx.fillStyle = '#000';
    ctx.fillText(l.line, x + 2, y + 2);
    ctx.fillStyle = '#fff';
    ctx.fillText(l.line, x, y);
    y += l.h + LINE_SPACING;
  }
}

/** Absen/kegiatan photo: stretch to 972x1296 (as before), watermark, JPEG. */
export async function watermarkPhoto(buffer, text, quality = 95) {
  const img = await loadImage(buffer);
  const canvas = createCanvas(PHOTO_W, PHOTO_H);
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, PHOTO_W, PHOTO_H);
  drawWatermark(ctx, PHOTO_W, PHOTO_H, text);
  return canvas.encode('jpeg', quality);
}

/** Re-encode as JPEG without resizing (manual absen). White background replaces alpha. */
export async function toJpeg(buffer, quality = 95) {
  const img = await loadImage(buffer);
  const canvas = createCanvas(img.width, img.height);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, img.width, img.height);
  ctx.drawImage(img, 0, 0);
  return canvas.encode('jpeg', quality);
}

/** PIL thumbnail(): fit inside max×max, never upscale. format 'jpeg' | 'png'. */
export async function thumb(buffer, max, format = 'jpeg', quality = 60) {
  const img = await loadImage(buffer);
  const s = Math.min(1, max / img.width, max / img.height);
  const w = Math.max(1, Math.round(img.width * s)), h = Math.max(1, Math.round(img.height * s));
  const canvas = createCanvas(w, h);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, w, h);
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, w, h);
  return format === 'png' ? canvas.encode('png') : canvas.encode('jpeg', quality);
}
