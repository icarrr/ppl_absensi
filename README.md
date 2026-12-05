# PPL Absensi

Attendance and reporting app for Penyuluh Pertanian Lapangan (PPL), agricultural field officers in Sulawesi Barat, Indonesia.

Officers use a mobile browser to record GPS-tagged, watermarked attendance photos, log daily activities (kegiatan) with photos, and submit LCS evidence (LIKE / COMMENT / SHARE screenshots) to the Epusluh API. Admins manage users, review records and export monthly PDF and Excel reports.

## Stack

| Layer | Technology |
|---|---|
| Runtime | Node.js 24, Express 5, deployed as one Vercel Function (`api/index.js`, region `sin1`) |
| Templates | Nunjucks (Jinja-compatible), Tailwind CSS from CDN, vanilla JS inlined in templates |
| Database | Neon Postgres via `@neondatabase/serverless` (HTTP, tagged-template SQL, no ORM) |
| Photos | Vercel Blob (public store); the DB stores each photo's Blob URL |
| Images | `@napi-rs/canvas`: resize, watermark (bundled Liberation Sans), thumbnails |
| Reports | `pdfmake` 0.2 (PDF), `exceljs` (xlsx) |
| Auth | Signed cookie session (`cookie-session`); Werkzeug-compatible scrypt/pbkdf2 password hashes |

## Features

- **Landing page (`/`)**: public intro page with a link to `/login`; logged-out visitors to any protected page are sent here, and logged-in users go straight to the dashboard.
- **Attendance (`/absen`)**: camera photo + GPS, resized to 972×1296 and watermarked with time, coordinates, location, status (`datang` before noon, `pulang` 13:00–19:59) and index number.
- **Activities (`/kegiatan`)**: watermarked photo with description (`uraian`) and result (`hasil`).
- **LCS (`/lcs`)**: pending content list grouped by month; upload 3 evidence photos per item, which are sent to Epusluh and stored in Blob; delete returns an item to pending; pending list import from the API or pasted JSON.
- **Reports**: monthly attendance PDF (legal landscape), LCS PDF (A4), LCS Excel, all-users CSV (admin).
- **Admin**: user CRUD, Epusluh credential test, manual attendance with a custom timestamp, review and delete attendance and activity records.
- **Cron**: `/cron/fetch-lcs` refreshes pending LCS items for every user with Epusluh credentials.

All times are WITA (Asia/Makassar, UTC+8).

## Getting started

Requires Node 24 (`.nvmrc`) and the Vercel CLI (`npm i -g vercel`), logged in with access to the `ppl-absensi` project.

```bash
nvm use
npm install
vercel link                 # once, select the ppl-absensi project
vercel env pull .env        # DATABASE_URL, BLOB_READ_WRITE_TOKEN, SECRET_KEY, CRON_SECRET, ...
npm run db:migrate          # applies db/schema.sql (idempotent)
npm run dev                 # http://localhost:5151 (auto-restarts on change)
```

The local server uses the same Neon database and Blob store as the environment you pulled. Use a Neon branch if you need isolated data.

Optional: `bash scripts/install-hooks.sh` installs a pre-commit hook that scans staged changes for secrets.

### Environment variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Neon pooled connection string (set by the Neon Marketplace integration) |
| `BLOB_READ_WRITE_TOKEN` | Vercel Blob token (set when the Blob store is connected) |
| `SECRET_KEY` | Signs the session cookie. Required on Vercel |
| `CRON_SECRET` | Protects `/cron/fetch-lcs`. Vercel Cron sends it as `Authorization: Bearer …`; `?secret=` also works |

See `.env.example`.

### Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Local server on port 5151 with `--watch` |
| `npm test` | Unit tests (`node --test`): password hash compatibility, text parsers |
| `npm run db:migrate` | Apply `db/schema.sql` |
| `npm run db:seed` | Create the default users with random passwords (printed once) when `users` is empty; otherwise re-hash plain-text passwords |

## Project layout

```
api/index.js          Vercel Function entry (exports the Express app)
src/app.js            Express setup, Nunjucks, session, url_for shim
src/routes/           auth, capture (absen/kegiatan/manual), admin, lcs (+cron), export
src/reports/          absensi PDF, LCS PDF + Excel
src/epusluh.js        Epusluh API client
src/images.js         watermark, thumbnails
src/storage.js        Vercel Blob put/delete/read
src/time.js           WITA date helpers
db/schema.sql         Postgres schema
scripts/              migrate, seed, pre-commit secret-scan hook
templates/            Nunjucks pages
```

## Deployment

```bash
vercel deploy          # preview
vercel deploy --prod   # production
```

`vercel.json` pins the function to `sin1` (next to the Neon database in Singapore), bundles `templates/` and `assets/`, and schedules the cron daily at 22:00 UTC (06:00 WITA). The Hobby plan allows only daily crons. `.vercelignore` keeps `.env*`, `*.db`, `photos/` and `logs/` out of CLI uploads.

Vercel limits request and response bodies to 4.5 MB. The LCS page and the camera page downscale photos in the browser before upload, and the Excel report embeds JPEG thumbnails to stay under the limit.

## Security and privacy

- Admin routes (`/admin/*`, `/manual-absen`, `/absensi-log`, `/export-csv`) require the `admin` role.
- App passwords are hashed (scrypt, Werkzeug format, so hashes from the old Flask app still verify).
- Epusluh credentials are stored in plain text in `users`, because the API needs them. Protect database access accordingly.
- Photos are in a **public** Blob store. URLs carry a random suffix, so they are hard to guess but not access-controlled.

## Known issues

- **Epusluh from Vercel**: Epusluh's Cloudflare currently answers Vercel requests with HTTP 403, while the same login works from Indonesian networks. LCS upload, import-pending, the login-time refresh and the cron fail until that is resolved on Epusluh's side. Refusals are logged as `LCS Login refused: HTTP …` (see `vercel logs`).

## License

Not specified yet.
