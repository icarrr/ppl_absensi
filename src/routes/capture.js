import { Router } from 'express';
import { sql } from '../db.js';
import { requireLogin, requireLoginJson, requireAdmin } from '../auth.js';
import { upload } from '../upload.js';
import { wita, parseWall, dbTs, inputTs, watermarkTs, fileStamp, ymd } from '../time.js';
import { waktuAbsen, randomDefaultCoord } from '../parse.js';
import { watermarkPhoto, toJpeg } from '../images.js';
import { savePhoto } from '../storage.js';

const r = Router();

async function nextIndex(userId) {
  const [{ count }] = await sql`SELECT count(*)::int AS count FROM absensi WHERE user_id = ${userId}`;
  return count + 1;
}

const coordsOf = (body) => {
  let { lat, lon } = body;
  if (!lat || !lon) [lat, lon] = randomDefaultCoord();
  return `${lat}, ${lon}`;
};

// Form value, falling back to the session profile (as the Flask version did).
const pick = (body, user, k) => body[k] || user[k];

r.post('/set-coordinate', requireLoginJson, (req, res) => {
  const { lat, lon } = req.body ?? {};
  req.session.user = { ...req.session.user, lat, lon };
  res.json({ success: true });
});

r.get('/get-metadata', requireLoginJson, async (req, res) => {
  const u = req.session.user;
  res.json({
    nama: u.nama, instansi: u.instansi, desa: u.desa, kecamatan: u.kecamatan, kabupaten: u.kabupaten, provinsi: u.provinsi,
    lat: u.lat ?? '', lon: u.lon ?? '',
    status_absen: waktuAbsen(wita().hour),
    index_number: await nextIndex(u.id),
  });
});

r.get('/check-today', requireLoginJson, async (req, res) => {
  const uid = req.session.user.id;
  const now = wita();
  const today = ymd(now);
  const [row] = await sql`
    SELECT
      EXISTS (SELECT 1 FROM absensi WHERE user_id = ${uid} AND timestamp::date = ${today} AND extract(hour FROM timestamp) < 12) AS datang,
      EXISTS (SELECT 1 FROM absensi WHERE user_id = ${uid} AND timestamp::date = ${today} AND extract(hour FROM timestamp) >= 13) AS pulang,
      EXISTS (SELECT 1 FROM kegiatan WHERE user_id = ${uid} AND timestamp::date = ${today}) AS kegiatan`;
  res.json({
    ...row,
    absen_datang_expected: !row.datang && now.hour >= 6,
    absen_pulang_expected: !row.pulang && now.hour >= 13,
  });
});

r.get('/absen', requireLogin, (req, res) => res.render('absen.html'));

r.post('/absen', requireLogin, upload.single('photo'), async (req, res) => {
  if (!req.file) return res.status(400).send('Foto wajib diisi');
  const user = req.session.user;
  const b = req.body;
  const now = wita();
  const index = await nextIndex(user.id);
  const watermark = [
    watermarkTs(now),
    coordsOf(b),
    '273° W',
    pick(b, user, 'desa'),
    `Kecamatan ${pick(b, user, 'kecamatan')}`,
    `Kabupaten ${pick(b, user, 'kabupaten')}`,
    pick(b, user, 'provinsi'),
    'Altitude:75.1msnm',
    'Speed:1.8km/h',
    `Status: ${waktuAbsen(now.hour)}`,
    pick(b, user, 'instansi'),
    pick(b, user, 'nama'),
    `Index number: ${index}`,
  ].join('\n');

  const jpeg = await watermarkPhoto(req.file.buffer, watermark, 95);
  const filename = `${fileStamp(now)}_${index}.jpg`;
  const url = await savePhoto(jpeg, filename);
  await sql`INSERT INTO absensi (user_id, timestamp, foto_path, watermark_text) VALUES (${user.id}, ${dbTs(now)}, ${url}, ${watermark})`;
  res.type('image/jpeg').set('Content-Disposition', `inline; filename="${filename}"`).send(jpeg);
});

r.get('/kegiatan', requireLogin, (req, res) => res.render('kegiatan.html', { now: inputTs(wita()) }));

r.post('/kegiatan', requireLogin, upload.single('foto_kegiatan'), async (req, res) => {
  if (!req.file) return res.status(400).send('Foto kegiatan wajib diisi');
  const user = req.session.user;
  const uraian = req.body.uraian_kegiatan ?? '';
  const hasil = req.body.hasil_kegiatan ?? '';
  const now = wita();
  const watermark = [
    watermarkTs(now),
    coordsOf(req.body),
    '273° W',
    user.desa,
    `Kecamatan ${user.kecamatan}`,
    `Kabupaten ${user.kabupaten}`,
    user.provinsi,
    'Altitude:75.1msnm',
    'Speed:1.8km/h',
    `Uraian: ${uraian || '-'}`,
    user.instansi,
    user.nama,
  ].join('\n');

  const jpeg = await watermarkPhoto(req.file.buffer, watermark, 90);
  const url = await savePhoto(jpeg, `${fileStamp(now)}_kegiatan_${user.id}.jpg`);
  await sql`INSERT INTO kegiatan (user_id, timestamp, foto_path, uraian, hasil) VALUES (${user.id}, ${dbTs(now)}, ${url}, ${uraian}, ${hasil})`;
  res.type('image/jpeg').send(jpeg);
});

r.get('/manual-absen', requireAdmin, (req, res) => {
  res.render('manual_absen.html', { user: req.session.user, now: inputTs(wita()) });
});

r.post('/manual-absen', requireAdmin, upload.single('photo'), async (req, res) => {
  if (!req.file) return res.status(400).send('Foto wajib diisi');
  const user = req.session.user;
  const b = req.body;
  // Form value is WITA wall time ('YYYY-MM-DDTHH:MM').
  const ts = (b.timestamp && parseWall(b.timestamp)) || wita();
  const index = await nextIndex(user.id);
  const watermark = [
    'Manual submit:',
    watermarkTs(ts),
    `${b.lat || ''}, ${b.lon || ''}`,
    pick(b, user, 'desa'),
    `Kecamatan ${pick(b, user, 'kecamatan')}`,
    `Kabupaten ${pick(b, user, 'kabupaten')}`,
    pick(b, user, 'provinsi'),
    'Altitude:75.1msnm',
    'Speed:1.8km/h',
    `Status: ${waktuAbsen(ts.hour)}`,
    `Instansi: ${pick(b, user, 'instansi')}`,
    `Nama: ${pick(b, user, 'nama')}`,
    `Index number: ${index}`,
  ].join('\n');

  // Stored without a drawn watermark (as before). File name uses the real clock so same-minute submits don't collide.
  const jpeg = await toJpeg(req.file.buffer, 95);
  const url = await savePhoto(jpeg, `${fileStamp(wita())}_manual_${index}.jpg`);
  await sql`INSERT INTO absensi (user_id, timestamp, foto_path, watermark_text) VALUES (${user.id}, ${dbTs(ts)}, ${url}, ${watermark})`;
  res.redirect('/manual-absen');
});

export default r;
