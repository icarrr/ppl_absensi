import crypto from 'node:crypto';
import { Router } from 'express';
import { sql } from '../db.js';
import { requireLogin, requireAdmin } from '../auth.js';
import { wita, fileStamp } from '../time.js';
import { absensiPdf } from '../reports/absensi-pdf.js';
import { lcsPdf, lcsExcel } from '../reports/lcs.js';

const r = Router();
const uid12 = () => crypto.randomBytes(6).toString('hex');
const pad2 = (n) => String(n).padStart(2, '0');

function monthYear(body) {
  const bulan = Number(body.bulan), tahun = Number(body.tahun);
  return Number.isInteger(bulan) && bulan >= 1 && bulan <= 12 && Number.isInteger(tahun) ? { bulan, tahun } : null;
}

const attach = (res, filename, type, buf) =>
  res.type(type).set('Content-Disposition', `attachment; filename*=UTF-8''${encodeURIComponent(filename)}`).send(buf);

r.get('/export-absensi-bulanan', requireLogin, (req, res) => res.render('export_absensi_bulanan.html', { now: wita() }));

r.post('/export-absensi-bulanan', requireLogin, async (req, res) => {
  const my = monthYear(req.body);
  if (!my) return res.status(400).send('Bulan/tahun tidak valid');
  const user = req.session.user;
  const rows = await sql`
    SELECT timestamp, foto_path, watermark_text FROM absensi
    WHERE user_id = ${user.id} AND extract(month FROM timestamp) = ${my.bulan} AND extract(year FROM timestamp) = ${my.tahun}
    ORDER BY timestamp ASC`;
  if (!rows.length) return res.status(400).send('Belum ada data absensi untuk bulan ini');
  const now = wita();
  const pdf = await absensiPdf({ user, rows, ...my, now });
  attach(res, `absensi_${user.nama}_${my.tahun}_${pad2(my.bulan)}_${fileStamp(now).slice(0, 14)}_${uid12()}.pdf`, 'application/pdf', pdf);
});

async function lcsData(req) {
  const my = monthYear(req.body);
  if (!my) return null;
  const user = req.session.user;
  const [rows, [u]] = await Promise.all([
    sql`SELECT lcs_id, content_title, timestamp, evidence_like_path, evidence_comment_path, evidence_share_path
        FROM lcs_reports
        WHERE user_id = ${user.id} AND extract(month FROM timestamp) = ${my.bulan} AND extract(year FROM timestamp) = ${my.tahun}
        ORDER BY timestamp ASC`,
    sql`SELECT nip FROM users WHERE id = ${user.id}`,
  ]);
  return { user, nip: u?.nip || '-', rows, ...my, now: wita() };
}

const lcsPage = (req, res) => res.render('lcs_download.html', { now: wita() });
r.get('/lcs/download-report', requireLogin, lcsPage);
r.get('/lcs/download-excel', requireLogin, lcsPage);

for (const [path, ext, type, build] of [
  ['/lcs/download-report', 'pdf', 'application/pdf', lcsPdf],
  ['/lcs/download-excel', 'xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', lcsExcel],
]) {
  r.post(path, requireLogin, async (req, res) => {
    const data = await lcsData(req);
    if (!data) return res.status(400).send('Bulan/tahun tidak valid');
    if (!data.rows.length) return res.status(400).send('Belum ada data LCS untuk bulan ini');
    const buf = await build(data);
    attach(res, `lcs_report_${data.user.nama}_${data.tahun}_${pad2(data.bulan)}_${uid12()}.${ext}`, type, buf);
  });
}

// Was public in the Flask app; it exports every user's records, so admin only now.
r.get('/export-csv', requireAdmin, async (req, res) => {
  const rows = await sql.query(
    `SELECT u.nama, u.instansi, u.desa, u.kecamatan, u.kabupaten, u.provinsi, a.timestamp, a.foto_path
     FROM absensi a JOIN users u ON a.user_id = u.id ORDER BY a.timestamp`, [], { arrayMode: true });
  const q = (v) => {
    const s = String(v ?? '');
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = ['nama,instansi,desa,kecamatan,kabupaten,provinsi,timestamp,foto', ...rows.map((r) => r.map(q).join(','))].join('\n') + '\n';
  attach(res, 'absensi.csv', 'text/csv', csv);
});

export default r;
