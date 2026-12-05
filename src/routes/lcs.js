import { Router } from 'express';
import { sql } from '../db.js';
import { requireLogin, requireLoginJson } from '../auth.js';
import { upload } from '../upload.js';
import { wita, parseWall, dbTs, fileStamp } from '../time.js';
import { savePhoto } from '../storage.js';
import * as epusluh from '../epusluh.js';

const r = Router();

async function epusluhToken(userId) {
  const [c] = await sql`SELECT epusluh_username, epusluh_password FROM users WHERE id = ${userId}`;
  return epusluh.login(c?.epusluh_username, c?.epusluh_password);
}

r.get('/lcs', requireLogin, async (req, res) => {
  const uid = req.session.user.id;
  const [rows, pendingRows, submitted] = await Promise.all([
    // Arrays: lcs.html reads history rows by index from the embedded JSON.
    sql.query(
      `SELECT lcs_id, content_title, timestamp, evidence_like_path, evidence_comment_path, evidence_share_path
       FROM lcs_reports WHERE user_id = $1 ORDER BY timestamp DESC`, [uid], { arrayMode: true }),
    sql.query(
      `SELECT lcs_id, content_title, link, date FROM lcs_pending
       WHERE user_id = $1 AND lcs_id NOT IN (SELECT lcs_id FROM lcs_reports WHERE user_id = $1 AND lcs_id IS NOT NULL)
       ORDER BY date ASC`, [uid], { arrayMode: true }),
    sql`SELECT lcs_id FROM lcs_reports WHERE user_id = ${uid}`,
  ]);
  res.render('lcs.html', {
    rows, pending_rows: pendingRows, submitted_lcs_ids: submitted.map((x) => x.lcs_id), available_lcs: pendingRows.length > 0,
  });
});

const evidence = upload.fields([{ name: 'evidence_like', maxCount: 1 }, { name: 'evidence_comment', maxCount: 1 }, { name: 'evidence_share', maxCount: 1 }]);

r.post('/lcs', requireLogin, evidence, async (req, res) => {
  const user = req.session.user;
  const { lcs_id: lcsId, content_title: title, custom_date: customDate } = req.body;
  const f = req.files ?? {};
  if (!f.evidence_like || !f.evidence_comment || !f.evidence_share) {
    return res.status(400).send('Semua evidence (LIKE, COMMENT, SHARE) wajib diisi');
  }
  if (!lcsId) return res.status(400).send('LCS ID wajib diisi');

  const token = await epusluhToken(user.id);
  if (!token) return res.status(500).send('Gagal login ke epusluh');

  const custom = customDate && parseWall(customDate);
  const ts = custom ? { ...custom, hour: 12, minute: 0, second: 0 } : wita();

  // File names from the real clock so several uploads for the same custom date never share files.
  const stamp = fileStamp(wita());
  const files = Object.fromEntries(['like', 'comment', 'share'].map((k) => {
    const file = f[`evidence_${k}`][0];
    return [k, { buffer: file.buffer, type: file.mimetype, name: `${stamp}_lcs_${k}_${user.id}.jpg` }];
  }));
  const [likeUrl, commentUrl, shareUrl] = await Promise.all(
    ['like', 'comment', 'share'].map((k) => savePhoto(files[k].buffer, files[k].name, files[k].type || 'image/jpeg')));

  const [already] = await sql`SELECT 1 FROM lcs_reports WHERE user_id = ${user.id} AND lcs_id = ${lcsId}`;
  const [status, responseText] = already
    // Retry of already-reported content: refresh evidence locally, skip the Epusluh POST.
    ? [200, '{"status":true,"message":"Already reported; evidence refreshed locally"}']
    : await epusluh.upload(token, lcsId, files);

  await sql`
    INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp, evidence_like_path, evidence_comment_path, evidence_share_path, epusluh_response)
    VALUES (${user.id}, ${lcsId}, ${title ?? ''}, ${dbTs(ts)}, ${likeUrl}, ${commentUrl}, ${shareUrl}, ${responseText})
    ON CONFLICT (user_id, lcs_id) DO UPDATE SET
      content_title = EXCLUDED.content_title, timestamp = EXCLUDED.timestamp,
      evidence_like_path = EXCLUDED.evidence_like_path, evidence_comment_path = EXCLUDED.evidence_comment_path,
      evidence_share_path = EXCLUDED.evidence_share_path, epusluh_response = EXCLUDED.epusluh_response`;

  if (status === 200 || status === 201) return res.redirect('/lcs');
  return res.status(500).send(`Gagal upload ke epusluh (HTTP ${status})`);
});

r.post('/lcs/delete', requireLoginJson, async (req, res) => {
  const lcsId = req.body?.lcs_id;
  if (!lcsId) return res.status(400).json({ success: false, error: 'LCS ID wajib diisi' });
  // Evidence files are kept; only the report row goes, so the content returns to pending.
  await sql`DELETE FROM lcs_reports WHERE user_id = ${req.session.user.id} AND lcs_id = ${String(lcsId)}`;
  res.json({ success: true, message: 'LCS dihapus dan kembali ke pending' });
});

r.post('/lcs/import-pending', requireLoginJson, async (req, res) => {
  const token = await epusluhToken(req.session.user.id);
  if (!token) return res.status(500).json({ error: 'Gagal login ke epusluh' });
  try {
    const items = await epusluh.listLcs(token);
    await epusluh.upsertPending(req.session.user.id, items);
    res.json({ success: true, message: `Diimport ${items.length} data` });
  } catch (e) {
    res.status(500).json({ error: e.message });
  }
});

r.post('/lcs/import-manual', requireLoginJson, async (req, res) => {
  const data = req.body?.data;
  if (!Array.isArray(data) || !data.length) return res.status(400).json({ error: 'Data kosong' });
  // Accept both direct items and { data: item } wrappers.
  const items = data.map((i) => i?.data ?? i).filter((i) => i?.id);
  await epusluh.upsertPending(req.session.user.id, items);
  res.json({ success: true, message: `Diimport ${items.length} data` });
});

r.get('/lcs/get-pending', requireLoginJson, async (req, res) => {
  const uid = req.session.user.id;
  const rows = await sql`
    SELECT lcs_id AS id, content_title AS title, link, date, instruction, media_type, viewer_count
    FROM lcs_pending p
    WHERE (p.user_id = ${uid} OR p.user_id IS NULL)
      AND NOT EXISTS (SELECT 1 FROM lcs_reports r WHERE r.user_id = ${uid} AND r.lcs_id = p.lcs_id)
    ORDER BY date ASC`;
  res.json(rows);
});

r.get('/cron/fetch-lcs', async (req, res) => {
  const secret = process.env.CRON_SECRET;
  if (!secret) return res.status(500).json({ success: false, error: 'CRON_SECRET not configured' });
  // Vercel Cron sends "Authorization: Bearer <CRON_SECRET>"; ?secret= kept for manual/external callers.
  const given = req.get('authorization')?.replace(/^Bearer\s+/i, '') || req.query.secret;
  if (given !== secret) return res.status(401).json({ success: false, error: 'Unauthorized' });

  const users = await sql`
    SELECT id, nama, epusluh_username, epusluh_password FROM users
    WHERE coalesce(epusluh_username, '') <> '' AND coalesce(epusluh_password, '') <> ''`;
  const results = await Promise.all(users.map(async (u) => {
    const token = await epusluh.login(u.epusluh_username, u.epusluh_password);
    if (!token) return { user: u.nama, success: false, message: 'Login failed' };
    try {
      const items = (await epusluh.listLcs(token)).filter((i) => i.reports_count === 0);
      return { user: u.nama, success: true, imported: await epusluh.upsertPending(u.id, items) };
    } catch (e) {
      return { user: u.nama, success: false, message: e.message };
    }
  }));
  res.json({ success: true, results });
});

export default r;
