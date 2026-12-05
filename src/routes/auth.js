import { Router } from 'express';
import { sql } from '../db.js';
import { verifyPassword, requireLogin } from '../auth.js';
import * as epusluh from '../epusluh.js';
import { upload } from '../upload.js';

const r = Router();

// Logged out → public landing page; logged in → dashboard.
r.get('/', (req, res) => (req.session.user ? res.redirect('/dashboard') : res.render('landing.html')));

r.get('/login', (req, res) => res.render('login.html'));

// login.html posts FormData (multipart).
r.post('/login', upload.none(), async (req, res) => {
  const { username = '', password = '' } = req.body;
  const [user] = await sql`
    SELECT id, nama, instansi, desa, kecamatan, kabupaten, provinsi, role, nip, epusluh_username, epusluh_password, password
    FROM users WHERE username = ${username}`;
  if (!user || !verifyPassword(user.password, password)) return res.status(401).send('Login gagal');

  const { id, nama, instansi, desa, kecamatan, kabupaten, provinsi, role, nip } = user;
  req.session.user = { id, nama, instansi, desa, kecamatan, kabupaten, provinsi, role, nip };

  // Refresh pending LCS on login; not critical, so failures are ignored (as before).
  if (user.epusluh_username && user.epusluh_password) {
    try {
      const token = await epusluh.login(user.epusluh_username, user.epusluh_password);
      if (token) {
        const items = (await epusluh.listLcs(token)).filter((i) => i.reports_count === 0);
        await epusluh.upsertPending(id, items, { stripTitleNumber: true });
      }
    } catch (e) {
      console.error('Login LCS fetch failed:', e.message);
    }
  }
  return res.redirect('/dashboard');
});

r.get('/logout', (req, res) => {
  req.session = null;
  res.redirect('/');
});

r.get('/dashboard', requireLogin, (req, res) => {
  const { nama, role = 'user' } = req.session.user;
  res.render('dashboard.html', { nama, role });
});

export default r;
