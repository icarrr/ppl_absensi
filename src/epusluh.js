import { sql } from './db.js';
import { normLcsDate } from './parse.js';

export const LCS_API_BASE = 'https://2025.epusluh.id/api/v1';

/** Raw login call; returns { status, json }. Throws on network error. */
export async function loginRaw(username, password) {
  const res = await fetch(`${LCS_API_BASE}/auth/login`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      origin: 'https://dev.epusluh.id',
      referer: 'https://dev.epusluh.id/',
      'user-agent': 'Mozilla/5.0',
    },
    body: JSON.stringify({ username, password }),
    signal: AbortSignal.timeout(30_000),
  });
  const text = await res.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* WAF/HTML error pages */ }
  return { status: res.status, json, server: res.headers.get('server'), snippet: json ? '' : text.slice(0, 160) };
}

/** Token or null. */
export async function login(username, password) {
  if (!username || !password) return null;
  try {
    const { status, json, server, snippet } = await loginRaw(username, password);
    const token = json?.data?.token;
    if (json?.status === true && token) return token;
    console.error(`LCS Login refused: HTTP ${status} server=${server}`, json?.message ?? snippet.replace(/\s+/g, ' '));
    return null;
  } catch (e) {
    console.error('LCS Login error:', e.message);
    return null;
  }
}

/** First page (50) of the user's LCS list. */
export async function listLcs(token) {
  const res = await fetch(`${LCS_API_BASE}/lcs?url=%2Flcs&page=1&per_page=50`, {
    headers: { authorization: `Bearer ${token}` },
    signal: AbortSignal.timeout(30_000),
  });
  const json = await res.json();
  return json?.data ?? [];
}

/** Multipart POST with _method=PUT. files: { like, comment, share } as { buffer, name, type }. Returns [status, text]. */
export async function upload(token, lcsId, files) {
  try {
    const fd = new FormData();
    fd.append('_method', 'PUT');
    for (const [key, f] of [['evidence_like_path', files.like], ['evidence_comment_path', files.comment], ['evidence_share_path', files.share]]) {
      fd.append(key, new Blob([f.buffer], { type: f.type || 'image/jpeg' }), f.name);
    }
    const res = await fetch(`${LCS_API_BASE}/lcs/${encodeURIComponent(lcsId)}`, {
      method: 'POST',
      headers: { authorization: `Bearer ${token}`, accept: 'application/json, text/plain, */*' },
      body: fd,
      signal: AbortSignal.timeout(60_000),
    });
    const text = await res.text();
    console.log(`LCS Upload HTTP: ${res.status}, Response: ${text}`);
    return [res.status, text];
  } catch (e) {
    console.error('LCS Upload error:', e.message);
    return [500, String(e.message)];
  }
}

/** Upsert API items into lcs_pending for one user (replaces INSERT OR REPLACE). One HTTP round trip. */
export async function upsertPending(userId, items, { stripTitleNumber = false } = {}) {
  if (!items.length) return 0;
  await sql.transaction(items.map((item) => {
    let title = item.title ?? '';
    if (stripTitleNumber) title = title.replace(/^\d+\s*\(/, '(');
    return sql`
      INSERT INTO lcs_pending (lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
      VALUES (${String(item.id)}, ${title}, ${item.link ?? ''}, ${normLcsDate(item.date ?? '')},
              ${item.instruction ?? ''}, ${item.type ?? ''}, ${item.viewer_count ?? 0}, ${userId})
      ON CONFLICT (lcs_id, user_id) DO UPDATE SET
        content_title = EXCLUDED.content_title, link = EXCLUDED.link, date = EXCLUDED.date,
        instruction = EXCLUDED.instruction, media_type = EXCLUDED.media_type, viewer_count = EXCLUDED.viewer_count`;
  }));
  return items.length;
}
