import crypto from 'node:crypto';

// Werkzeug-compatible hashes: 'scrypt:N:r:p$salt$hex' (Werkzeug 3 default) and legacy 'pbkdf2:sha256:iter$salt$hex'.
const SALT_CHARS = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';

function genSalt(len = 16) {
  const bytes = crypto.randomBytes(len);
  return Array.from(bytes, (b) => SALT_CHARS[b % SALT_CHARS.length]).join('');
}

function scryptHex(password, salt, n, r, p) {
  return crypto.scryptSync(password, salt, 64, { N: n, r, p, maxmem: 132 * n * r * p }).toString('hex');
}

export function hashPassword(password) {
  const salt = genSalt();
  return `scrypt:32768:8:1$${salt}$${scryptHex(password, salt, 32768, 8, 1)}`;
}

export function verifyPassword(stored, password) {
  if (!stored || typeof password !== 'string') return false;
  const [method, salt, hash] = stored.split('$');
  if (!salt || !hash) return false;
  const parts = method.split(':');
  let actual;
  if (parts[0] === 'scrypt') {
    const [n, r, p] = parts.slice(1).map(Number);
    actual = scryptHex(password, salt, n || 32768, r || 8, p || 1);
  } else if (parts[0] === 'pbkdf2') {
    const digest = parts[1] || 'sha256';
    const iter = Number(parts[2]) || 600000;
    const len = crypto.createHash(digest).digest().length;
    actual = crypto.pbkdf2Sync(password, salt, iter, len, digest).toString('hex');
  } else {
    return false;
  }
  const a = Buffer.from(actual), b = Buffer.from(hash);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

export const isHashed = (pw) => pw.startsWith('pbkdf2:') || pw.startsWith('scrypt:');

export function requireLogin(req, res, next) {
  if (req.session?.user) return next();
  return res.redirect('/login');
}

/** For fetch() endpoints: 401 JSON instead of a redirect. */
export function requireLoginJson(req, res, next) {
  if (req.session?.user) return next();
  return res.status(401).json({ error: 'Unauthorized' });
}

export function requireAdmin(req, res, next) {
  if (!req.session?.user) return res.redirect('/login');
  if (req.session.user.role !== 'admin') return res.status(403).send('Forbidden');
  return next();
}
