// One-off import: absensi.db + photos/ → Neon + Vercel Blob.
// Usage: npm run db:import -- [path/to/absensi.db] [path/to/photos]
// Idempotent: rows insert with their original ids (ON CONFLICT DO NOTHING); a photo already stored as a URL is not re-uploaded.
import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { sql } from '../src/db.js';
import { savePhoto } from '../src/storage.js';
import { normLcsDate } from '../src/parse.js';

const dbPath = process.argv[2] ?? 'absensi.db';
const photosDir = process.argv[3] ?? 'photos';
if (!process.env.DATABASE_URL || !process.env.BLOB_READ_WRITE_TOKEN) throw new Error('DATABASE_URL and BLOB_READ_WRITE_TOKEN are required');

const src = new DatabaseSync(dbPath, { readOnly: true });
const all = (q) => src.prepare(q).all();
const missing = [];

/** Stored path (relative 'photos/x.jpg' or absolute) → blob URL. Missing files keep the old value. */
async function migratePhoto(stored) {
  if (!stored || /^https?:\/\//.test(stored)) return stored;
  const name = path.basename(stored);
  const file = path.join(photosDir, name);
  if (!fs.existsSync(file)) {
    missing.push(stored);
    return stored;
  }
  return savePhoto(fs.readFileSync(file), name);
}

// Already imported rows are skipped before uploading, so a re-run does not duplicate blobs.
async function existingIds(table) {
  const rows = await sql.query(`SELECT id FROM ${table}`);
  return new Set(rows.map((r) => r.id));
}

// SQLite TEXT timestamps → Postgres timestamp; empty/invalid becomes NULL.
const ts = (v) => (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?/.test(v ?? '') ? v : null);

async function importUsers() {
  const have = await existingIds('users');
  for (const u of all('SELECT * FROM users')) {
    if (have.has(u.id)) continue;
    await sql`INSERT INTO users (id, username, password, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password)
      VALUES (${u.id}, ${u.username}, ${u.password}, ${u.nama}, ${u.nip}, ${u.instansi}, ${u.desa}, ${u.kecamatan}, ${u.kabupaten}, ${u.provinsi},
              ${u.role ?? 'user'}, ${u.epusluh_username ?? null}, ${u.epusluh_password ?? null})
      ON CONFLICT DO NOTHING`;
  }
}

async function importAbsensi() {
  const have = await existingIds('absensi');
  for (const r of all('SELECT * FROM absensi')) {
    if (have.has(r.id)) continue;
    await sql`INSERT INTO absensi (id, user_id, timestamp, foto_path, watermark_text)
      VALUES (${r.id}, ${r.user_id}, ${ts(r.timestamp)}, ${await migratePhoto(r.foto_path)}, ${r.watermark_text})
      ON CONFLICT DO NOTHING`;
  }
}

async function importKegiatan() {
  const have = await existingIds('kegiatan');
  for (const r of all('SELECT * FROM kegiatan')) {
    if (have.has(r.id)) continue;
    await sql`INSERT INTO kegiatan (id, user_id, timestamp, foto_path, uraian, hasil)
      VALUES (${r.id}, ${r.user_id}, ${ts(r.timestamp)}, ${await migratePhoto(r.foto_path)}, ${r.uraian}, ${r.hasil})
      ON CONFLICT DO NOTHING`;
  }
}

async function importLcsReports() {
  const have = await existingIds('lcs_reports');
  // Same dedupe the Flask init_db ran: keep one row per (user, content), preferring a successful response, then the newest.
  const rows = all(`
    SELECT * FROM (
      SELECT *, ROW_NUMBER() OVER (
        PARTITION BY user_id, lcs_id
        ORDER BY json_extract(CASE WHEN json_valid(epusluh_response) THEN epusluh_response END, '$.status') DESC, id DESC
      ) rn FROM lcs_reports
    ) WHERE rn = 1`);
  for (const r of rows) {
    if (have.has(r.id)) continue;
    await sql`INSERT INTO lcs_reports (id, user_id, lcs_id, content_title, timestamp, evidence_like_path, evidence_comment_path, evidence_share_path, epusluh_response)
      VALUES (${r.id}, ${r.user_id}, ${r.lcs_id == null ? null : String(r.lcs_id)}, ${r.content_title}, ${ts(r.timestamp)},
              ${await migratePhoto(r.evidence_like_path)}, ${await migratePhoto(r.evidence_comment_path)}, ${await migratePhoto(r.evidence_share_path)},
              ${r.epusluh_response})
      ON CONFLICT DO NOTHING`;
  }
  return rows.length;
}

async function importLcsPending() {
  // Live DB may still have the legacy unique key on lcs_id alone; Neon's is (lcs_id, user_id).
  for (const r of all('SELECT * FROM lcs_pending')) {
    await sql`INSERT INTO lcs_pending (id, lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
      VALUES (${r.id}, ${r.lcs_id == null ? null : String(r.lcs_id)}, ${r.content_title}, ${r.link}, ${normLcsDate(r.date)},
              ${r.instruction ?? null}, ${r.media_type ?? null}, ${r.viewer_count ?? null}, ${r.user_id ?? null})
      ON CONFLICT DO NOTHING`;
  }
}

await importUsers();
console.log('users done');
await importAbsensi();
console.log('absensi done');
await importKegiatan();
console.log('kegiatan done');
const keptReports = await importLcsReports();
console.log('lcs_reports done');
await importLcsPending();
console.log('lcs_pending done');

// Continue serial ids after the imported ones.
for (const t of ['users', 'absensi', 'kegiatan', 'lcs_reports', 'lcs_pending']) {
  await sql.query(`SELECT setval(pg_get_serial_sequence('${t}', 'id'), COALESCE((SELECT max(id) FROM ${t}), 0) + 1, false)`);
}

console.log('\nRow counts (SQLite → Neon):');
for (const t of ['users', 'absensi', 'kegiatan', 'lcs_reports', 'lcs_pending']) {
  const s = src.prepare(`SELECT count(*) n FROM ${t}`).get().n;
  const [{ n }] = await sql.query(`SELECT count(*)::int n FROM ${t}`);
  const note = t === 'lcs_reports' ? ` (after dedupe: ${keptReports})` : '';
  console.log(`  ${t.padEnd(12)} ${String(s).padStart(5)} → ${n}${note}`);
}
if (missing.length) {
  console.log(`\n${missing.length} photo file(s) not found in ${photosDir}; their old paths were kept:`);
  for (const m of missing) console.log('  ' + m);
}
