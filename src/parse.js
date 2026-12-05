// Ports of the app.py text helpers. Behaviour kept identical; tests in tests/parse.test.js.

/** Hour → 'datang' (06–11) / 'pulang' (13–19); anything else defaults to 'datang'. */
export function waktuAbsen(hour) {
  if (hour >= 6 && hour < 12) return 'datang';
  if (hour >= 13 && hour <= 19) return 'pulang';
  return 'datang';
}

export function extractStatusAbsen(text) {
  if (!text) return '-';
  for (const line of text.split('\n')) {
    const l = line.toLowerCase().trim();
    if (l.startsWith('status:')) return l.replace('status:', '').trim();
  }
  return '-';
}

// Python float repr: integers keep a trailing '.0'.
const pyFloat = (n) => (Number.isInteger(n) ? `${n}.0` : String(n));

export function extractKoordinat(text) {
  if (!text) return '-';
  for (const raw of text.split(/\r\n|\r|\n/)) {
    const line = raw.trim();
    let m = /(-?\d+\.\d+)\s*°?\s*,\s*(-?\d+\.\d+)\s*°?/.exec(line);
    if (m) return `${m[1]}, ${m[2]}`;
    m = /([+-]?\d+(?:[,.]\d+)?)\s*([NS])\s*,\s*([+-]?\d+(?:[,.]\d+)?)\s*([EW])/i.exec(line);
    if (m) {
      let lat = parseFloat(m[1].replace(',', '.').replace('+', ''));
      let lon = parseFloat(m[3].replace(',', '.').replace('+', ''));
      if (m[2].toUpperCase() === 'S') lat = -Math.abs(lat);
      if (m[4].toUpperCase() === 'W') lon = -Math.abs(lon);
      return `${pyFloat(lat)}, ${pyFloat(lon)}`;
    }
  }
  return '-';
}

/** DD-MM-YYYY → YYYY-MM-DD; anything else is returned unchanged ('' for null). */
export function normLcsDate(s) {
  const m = /^(\d{1,2})-(\d{1,2})-(\d{4})$/.exec(s ?? '');
  if (!m) return s || '';
  const [d, mo, y] = [Number(m[1]), Number(m[2]), m[3]];
  const date = new Date(Date.UTC(Number(y), mo - 1, d));
  if (date.getUTCMonth() !== mo - 1 || date.getUTCDate() !== d) return s;
  return `${y}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

/** Random point ±2 m around the default BPP coordinate, formatted like the Python version. */
export function randomDefaultCoord() {
  const delta = 0.000018;
  const lat = -3.4001 + (Math.random() * 2 - 1) * delta;
  const lon = 119.1969 + (Math.random() * 2 - 1) * delta;
  return [lat < 0 ? `${lat.toFixed(6)}S` : `${lat.toFixed(6)}N`, lon > 0 ? `${lon.toFixed(6)}E` : `${lon.toFixed(6)}W`];
}

export const extractTanggal = (ts) => String(ts).split(' ')[0];
export const extractWaktu = (ts) => (String(ts).split(' ')[1] ?? '').slice(0, 5);
