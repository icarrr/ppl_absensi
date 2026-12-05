import { put, del } from '@vercel/blob';

// Photos live in Vercel Blob (public, random suffix). DB columns store the returned URL.
const isUrl = (v) => /^https?:\/\//.test(v ?? '');

export async function savePhoto(buffer, filename, contentType = 'image/jpeg') {
  const { url } = await put(`photos/${filename}`, buffer, { access: 'public', addRandomSuffix: true, contentType });
  return url;
}

export async function deletePhoto(url) {
  if (!isUrl(url)) return;
  try {
    await del(url);
  } catch (e) {
    console.error('Blob delete failed:', url, e.message);
  }
}

/** Buffer or null (missing/legacy path). */
export async function readPhoto(url) {
  if (!isUrl(url)) return null;
  try {
    const res = await fetch(url);
    return res.ok ? Buffer.from(await res.arrayBuffer()) : null;
  } catch {
    return null;
  }
}
