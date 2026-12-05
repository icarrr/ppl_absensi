// WITA (Asia/Makassar) is a fixed UTC+8 with no DST, so plain offset math is exact.
const OFFSET_MS = 8 * 3600 * 1000;
const pad = (n, w = 2) => String(n).padStart(w, '0');
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTH_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
export const NAMA_BULAN_ID = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
export const NAMA_HARI_ID = ['Minggu', 'Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu'];

/** Wall-clock parts in WITA. */
export function wita(date = new Date()) {
  const t = new Date(date.getTime() + OFFSET_MS);
  return {
    year: t.getUTCFullYear(), month: t.getUTCMonth() + 1, day: t.getUTCDate(),
    hour: t.getUTCHours(), minute: t.getUTCMinutes(), second: t.getUTCSeconds(),
    ms: t.getUTCMilliseconds(), weekday: t.getUTCDay(),
  };
}

/** Parse 'YYYY-MM-DD[ T]HH:MM[:SS]' (already WITA wall time) into parts. */
export function parseWall(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(s);
  if (!m) return null;
  const [y, mo, d, h = 0, mi = 0, se = 0] = m.slice(1).map((x) => Number(x ?? 0));
  const weekday = new Date(Date.UTC(y, mo - 1, d)).getUTCDay();
  return { year: y, month: mo, day: d, hour: h, minute: mi, second: se, ms: 0, weekday };
}

export const ymd = (p) => `${p.year}-${pad(p.month)}-${pad(p.day)}`;
/** DB timestamp: '%Y-%m-%d %H:%M:%S' */
export const dbTs = (p) => `${ymd(p)} ${pad(p.hour)}:${pad(p.minute)}:${pad(p.second)}`;
/** HTML datetime-local: '%Y-%m-%dT%H:%M' */
export const inputTs = (p) => `${ymd(p)}T${pad(p.hour)}:${pad(p.minute)}`;
/** Watermark: '%d %b %Y %H:%M:%S' (English month abbr, as Python's default locale) */
export const watermarkTs = (p) => `${pad(p.day)} ${MON[p.month - 1]} ${p.year} ${pad(p.hour)}:${pad(p.minute)}:${pad(p.second)}`;
/** File stamp: '%Y%m%d%H%M%S%f' (microseconds; ms * 1000 + random tail keeps same-ms uploads distinct) */
export const fileStamp = (p) => `${p.year}${pad(p.month)}${pad(p.day)}${pad(p.hour)}${pad(p.minute)}${pad(p.second)}${pad(p.ms, 3)}${pad(Math.floor(Math.random() * 1000), 3)}`;
/** '%d %B %Y' with English month (LCS report footer quirk kept from the Python version) */
export const longDateEn = (p) => `${pad(p.day)} ${MONTH_EN[p.month - 1]} ${p.year}`;
