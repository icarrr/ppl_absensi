import path from 'node:path';
import express from 'express';
import nunjucks from 'nunjucks';
import cookieSession from 'cookie-session';

import { ROOT } from './paths.js';
import authRoutes from './routes/auth.js';
import captureRoutes from './routes/capture.js';
import adminRoutes from './routes/admin.js';
import lcsRoutes from './routes/lcs.js';
import exportRoutes from './routes/export.js';


// Flask endpoint name → path, so templates keep calling url_for('name', key=value).
const ENDPOINTS = {
  login: '/login', logout: '/logout', dashboard: '/dashboard',
  absensi: '/absen', kegiatan: '/kegiatan', manual_absen: '/manual-absen', absensi_log: '/absensi-log',
  lcs_upload_page: '/lcs', lcs_download_report: '/lcs/download-report', lcs_download_excel: '/lcs/download-excel',
  export_absensi_bulanan: '/export-absensi-bulanan',
  admin_users: '/admin/users', admin_users_add: '/admin/users/add', admin_absensi: '/admin/absensi', admin_kegiatan: '/admin/kegiatan',
  admin_users_delete: '/admin/users/delete/:user_id',
  delete_absensi: '/admin/absensi/delete/:absen_id', delete_kegiatan: '/admin/kegiatan/delete/:kegiatan_id',
};

function urlFor(name, kwargs = {}) {
  if (name === 'photos') return photoUrl(kwargs.filename);
  const tpl = ENDPOINTS[name];
  if (!tpl) throw new Error(`url_for: unknown endpoint ${name}`);
  return tpl.replace(/:(\w+)/g, (_, k) => encodeURIComponent(kwargs[k]));
}

/** Stored photo values are blob URLs (new + imported); anything else is a legacy name with no file. */
export function photoUrl(v) {
  if (!v) return '';
  return /^https?:\/\//.test(v) ? v : `/photos/${String(v).split('/').pop()}`;
}

export function createApp() {
  if (!process.env.SECRET_KEY && process.env.VERCEL) throw new Error('SECRET_KEY is required');

  const app = express();
  app.set('trust proxy', 1);

  const env = nunjucks.configure(path.join(ROOT, 'templates'), { autoescape: true, express: app, noCache: !process.env.VERCEL });
  env.addGlobal('url_for', urlFor);
  env.addFilter('tojson', (v) => JSON.stringify(v ?? null).replace(/</g, '\\u003c'));
  env.addFilter('photo_url', photoUrl);
  env.addFilter('basename', (v) => String(v ?? '').split('/').pop());
  app.set('view engine', 'html');

  app.use(express.urlencoded({ extended: false }));
  app.use(express.json({ limit: '2mb' }));
  app.use(cookieSession({
    name: 'ppl_session',
    keys: [process.env.SECRET_KEY || 'dev-only-insecure-key'],
    httpOnly: true,
    sameSite: 'lax',
    secure: !!process.env.VERCEL,
    maxAge: 31 * 24 * 3600 * 1000,
  }));
  // Templates read request.script_root (Flask); app is mounted at the root.
  app.use((req, res, next) => { res.locals.request = { script_root: '' }; next(); });

  app.use(authRoutes);
  app.use(captureRoutes);
  app.use(adminRoutes);
  app.use(lcsRoutes);
  app.use(exportRoutes);

  app.use((err, req, res, _next) => {
    console.error(err);
    res.status(500).send('Internal Server Error');
  });
  return app;
}
