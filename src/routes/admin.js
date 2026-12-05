import { Router } from 'express';
import { sql } from '../db.js';
import { requireAdmin, hashPassword } from '../auth.js';
import { upload } from '../upload.js';
import { deletePhoto } from '../storage.js';
import * as epusluh from '../epusluh.js';

const r = Router();

r.get('/admin/absensi', requireAdmin, async (req, res) => {
  const rows = await sql`
    SELECT a.id, u.nama, a.timestamp, a.foto_path, a.watermark_text
    FROM absensi a JOIN users u ON a.user_id = u.id ORDER BY a.timestamp DESC`;
  res.render('admin_absensi.html', { rows });
});

r.get('/admin/kegiatan', requireAdmin, async (req, res) => {
  const rows = await sql`
    SELECT k.id, u.nama, k.timestamp, k.foto_path, k.uraian, k.hasil
    FROM kegiatan k JOIN users u ON k.user_id = u.id ORDER BY k.timestamp DESC`;
  res.render('admin_kegiatan.html', { rows });
});

// Row + photo delete for absensi / kegiatan.
for (const [table, param, back] of [['absensi', 'absen_id', '/admin/absensi'], ['kegiatan', 'kegiatan_id', '/admin/kegiatan']]) {
  r.post(`${back}/delete/:${param}`, requireAdmin, async (req, res) => {
    const id = Number(req.params[param]);
    if (!Number.isInteger(id)) return res.status(404).send('Data tidak ditemukan');
    const rows = table === 'absensi'
      ? await sql`DELETE FROM absensi WHERE id = ${id} RETURNING foto_path`
      : await sql`DELETE FROM kegiatan WHERE id = ${id} RETURNING foto_path`;
    if (!rows.length) return res.status(404).send('Data tidak ditemukan');
    await deletePhoto(rows[0].foto_path);
    res.redirect(back);
  });
}

r.get('/absensi-log', requireAdmin, async (req, res) => {
  const rows = await sql.query('SELECT timestamp, foto_path, watermark_text FROM absensi ORDER BY timestamp DESC', [], { arrayMode: true });
  res.render('absensi_log.html', { rows });
});

r.get('/admin/users', requireAdmin, async (req, res) => {
  const rows = await sql.query(
    `SELECT id, username, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password
     FROM users ORDER BY id ASC`, [], { arrayMode: true });
  res.render('admin_users.html', { rows });
});

const profile = (b) => ({
  nama: b.nama ?? null, nip: b.nip ?? '', instansi: b.instansi ?? '', desa: b.desa ?? '', kecamatan: b.kecamatan ?? '',
  kabupaten: b.kabupaten ?? '', provinsi: b.provinsi ?? '', role: b.role === 'admin' ? 'admin' : 'user',
  epusluh_username: b.epusluh_username ?? '', epusluh_password: b.epusluh_password ?? '',
});

r.post('/admin/users/add', requireAdmin, async (req, res) => {
  const { username, password } = req.body;
  const p = profile(req.body);
  if (username && password) {
    try {
      await sql`
        INSERT INTO users (username, password, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password)
        VALUES (${username}, ${hashPassword(password)}, ${p.nama}, ${p.nip}, ${p.instansi}, ${p.desa}, ${p.kecamatan}, ${p.kabupaten}, ${p.provinsi}, ${p.role}, ${p.epusluh_username}, ${p.epusluh_password})`;
    } catch (e) {
      console.error('Add user failed:', e.message); // e.g. duplicate username; silently ignored as before
    }
  }
  res.redirect('/admin/users');
});

r.post('/admin/users/edit/:user_id', requireAdmin, async (req, res) => {
  const id = Number(req.params.user_id);
  const p = profile(req.body);
  const pw = req.body.password ? hashPassword(req.body.password) : null;
  await sql`
    UPDATE users SET nama = ${p.nama}, nip = ${p.nip}, instansi = ${p.instansi}, desa = ${p.desa}, kecamatan = ${p.kecamatan},
      kabupaten = ${p.kabupaten}, provinsi = ${p.provinsi}, role = ${p.role},
      epusluh_username = ${p.epusluh_username}, epusluh_password = ${p.epusluh_password},
      password = COALESCE(${pw}, password)
    WHERE id = ${id}`;
  res.redirect('/admin/users');
});

r.post('/admin/users/delete/:user_id', requireAdmin, async (req, res) => {
  await sql`DELETE FROM users WHERE id = ${Number(req.params.user_id)}`;
  res.redirect('/admin/users');
});

// admin_users.html posts FormData (multipart) here.
r.post('/admin/users/test-epusluh', requireAdmin, upload.none(), async (req, res) => {
  const [creds] = await sql`SELECT epusluh_username, epusluh_password FROM users WHERE id = ${Number(req.body.user_id)}`;
  if (!creds?.epusluh_username || !creds?.epusluh_password) {
    return res.json({ success: false, message: 'Username atau password Epusluh belum diisi' });
  }
  try {
    const { status, json } = await epusluh.loginRaw(creds.epusluh_username, creds.epusluh_password);
    res.json({ success: status === 200 || status === 201, status_code: status, response: json });
  } catch (e) {
    res.json({ success: false, message: e.message });
  }
});

export default r;
