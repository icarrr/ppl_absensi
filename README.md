# PPL Absensi

Flask-based attendance and reporting system for Penyuluh Pertanian Lapangan (PPL) — agricultural field officers in Sulawesi Barat, Indonesia.

## Overview

PPL Absensi lets field officers record their daily work from a mobile browser: GPS-anchored photo attendance, photo-documented activity logs, and evidence-based LCS (Layanan Komunikasi dan Informasi) reporting to the Epusluh API. Admins manage users and can export monthly PDF/Excel reports.

The main workflow:

1. Officer logs in and captures a geotagged attendance photo (morning `datang`, afternoon `pulang`).
2. Officer logs daily activities (`kegiatan`) with photos and descriptions.
3. Officer uploads LIKE/COMMENT/SHARE evidence photos to the Epusluh system for each pending LCS item.
4. Admins export monthly attendance and LCS reports, or review/delete records.

## Features

- **Attendance (Absensi)** — GPS-anchored photo attendance with watermark overlay (coordinates, timestamp, user data). Morning and afternoon slots. Manual entry with custom timestamp (admin only).
- **Daily Activities (Kegiatan)** — Photo-documented activity logs with description (`uraian`) and results (`hasil`).
- **LCS Reporting** — Per-user Epusluh credentials, pending-item import from the API or JSON, evidence photo upload (LIKE/COMMENT/SHARE) via multipart PUT, delete-to-pending, and monthly PDF + Excel reports with photo thumbnails and signature blocks.
- **Admin Panel** — User CRUD, Epusluh credential testing, manual attendance entry, view/delete all attendance and activity records.
- **Exports** — Monthly attendance PDF (landscape legal), LCS PDF (A4), LCS Excel (xlsx), CSV export of all attendance records.
- **Automated sync** — `/cron/fetch-lcs` pulls pending LCS items for all users with Epusluh credentials.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.13.4, Flask 3.1.2 |
| Database | SQLite3 (raw SQL, no ORM) |
| Images | Pillow 12.1.0 (watermark, resize, thumbnail) |
| PDF | ReportLab 4.4.7 |
| Excel | openpyxl 3.1.5 |
| HTTP | requests 2.32.5 |
| Auth | Werkzeug (`generate_password_hash` / `check_password_hash`), Flask signed sessions |
| Frontend | Jinja2 templates, Tailwind CSS (CDN), vanilla JS, HTML5 Camera/Geolocation APIs |
| Font | Poppins (Google Fonts) |

## Requirements

- Python 3.13.4 (see `.python-version`)
- git
- Optional: a TrueType font at `/usr/share/fonts/truetype/arial/Arial.ttf` (path is hardcoded; used for the photo watermark — see Troubleshooting)
- Internet access to the Epusluh API (`https://2025.epusluh.id/api/v1`) for LCS features

## Getting Started

### Installation

```bash
git clone <repository-url> && cd ppl_absensi
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Environment Variables

Copy the template and set the two required values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Flask session signing key. Generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `CRON_SECRET` | Yes | Token protecting `/cron/fetch-lcs`. Generate with `python -c "import secrets; print(secrets.token_urlsafe(32))"` |

> **Security:** These are server-side secrets. Never expose them to the browser or commit them to the repository. If `SECRET_KEY` is unset, a random key is generated at startup, which invalidates sessions on restart.

### Running Locally

```bash
python app.py
# → http://localhost:5151
```

On first run the app creates the SQLite schema and seeds two default users with **randomly generated passwords**, printed once to the console. Change them via the admin panel afterwards.

| Username | Role  |
|----------|-------|
| afriani  | user  |
| icar     | admin |

Seed data and the reseeding routine live in `seed.py` (`SEED_USERS` + `seed_default_users()`).

## Project Structure

```
├── app.py                 # Flask monolith: routes, DB access, helpers, PDF/Excel generation
├── seed.py                # Default users + plain-text → hashed password migration
├── requirements.txt       # Python dependencies
├── .env.example           # Environment variable template
├── init.sql               # Local reference notes for manual seeding (not tracked)
├── absensi.db             # SQLite database (created at runtime, gitignored)
├── photos/                # Uploaded photo files (gitignored)
├── templates/             # 13 Jinja2 templates (login, dashboard, absen, kegiatan, lcs, admin…)
├── scripts/               # Git hook tooling
│   ├── install-hooks.sh            # Installs the pre-commit hook
│   └── pre-commit-secret-scan.sh   # Secret scan run before each commit
└── docs/                  # Local documentation (ARCHITECTURE.md, MEMORY.md — not tracked)
```

- `app.py` — single-file monolith (routes, helpers, DB, PDF and Excel generation). No blueprints.
- `templates/` — all UI. Vanilla JS is inlined in the templates; no separate JS files.
- `seed.py` — default users and password-hash migration.
- `scripts/` — optional git hooks that scan staged changes for secrets.

## Usage

### PPL Users

- **Attendance** — `/absen`: three-step wizard (data → photo → submit) using the device camera and GPS; the photo is watermarked with coordinates, timestamp, and user info.
- **Activities** — `/kegiatan`: photo + description + results.
- **LCS** — `/lcs`: pending items are grouped by month in an accordion; pick an item, preview and upload three evidence photos, and advance to the next item automatically. History and delete-to-pending are handled without page reloads.

### Administrators

- Manual attendance entry (`/manual-absen`) with custom timestamps.
- User management (`/admin/users`): add, edit, delete, reset password, test Epusluh credentials.
- Review and delete records: `/admin/absensi`, `/admin/kegiatan`.
- Monthly exports: attendance PDF (`/export-absensi-bulanan`), LCS PDF and Excel (`/lcs/download-report`, `/lcs/download-excel`), CSV (`/export-csv`).

The interface is mobile-first and works on phones, tablets, and desktops.

## Automated Data Synchronization

`/cron/fetch-lcs?secret=<CRON_SECRET>` fetches pending LCS items from the Epusluh API for every user with Epusluh credentials and stores them in the `lcs_pending` table.

- **What is synchronized:** pending LCS content list (id, title, link, date, instruction, media type, viewer count).
- **Where the data comes from:** Epusluh API (`GET /lcs?page=1&per_page=50`), per user.
- **Frequency:** external — call it on any schedule you choose. Example every 6 hours:

```bash
crontab -e
0 */6 * * * curl -s "http://localhost:5151/cron/fetch-lcs?secret=YOUR_SECRET" >> /tmp/lcs_cron.log 2>&1
```

- **Manual trigger:** hit the endpoint from a browser or `curl` with the secret.
- **Failures:** if `CRON_SECRET` is not configured, the endpoint returns `500 {"success": false, "error": "CRON_SECRET not configured"}`. Otherwise check the output/log tail for per-user results.
- **Monitoring:** no built-in dashboard; log the cron output as shown above and inspect it.

## Development

### Start the development server

```bash
python app.py
```

The app binds `0.0.0.0:5151` with Flask's debug mode enabled. All times are in the `Asia/Makassar` (WITA, UTC+8) timezone.

### Schema and migrations

The SQLite schema (`users`, `absensi`, `kegiatan`, `lcs_reports`, `lcs_pending`) is created inline by `init_db()` and runs automatically on the first request via `@app.before_request`. Missing columns are added with `ALTER TABLE` — no external migration tool.

### Reseed or migrate passwords

```bash
python -c "import seed; seed.seed_default_users('absensi.db')"
```

### Install git hooks (optional but recommended)

```bash
bash scripts/install-hooks.sh
```

Installs a pre-commit hook that scans staged changes for potential secrets.

### Tests and linting

The repository has no test suite, no linter, and no formatter configuration.

## Deployment

There is no Dockerfile or CI/CD pipeline. The deployment model is a single Python process behind a reverse proxy:

1. Install dependencies (`pip install -r requirements.txt`).
2. Set `SECRET_KEY` and `CRON_SECRET` via environment variables.
3. Run `python app.py` (binds `0.0.0.0:5151`).
4. Put nginx or Caddy in front with HTTPS, proxying to port 5151.
5. Schedule the LCS cron job (see Automated Data Synchronization).
6. Back up `absensi.db` and `photos/` regularly — copying the DB file while the app is idle is sufficient (SQLite).

## Security & Privacy

- **Secrets** live in environment variables (`SECRET_KEY`, `CRON_SECRET`), never in code or the README.
- **App passwords** are hashed with `werkzeug.security`. Legacy plain-text passwords are migrated to hashes automatically at startup.
- **Epusluh credentials** are stored in plain text in the `users` table — they are user-provided and required for API authentication. Keep the database and backups protected; they are the only copy of these credentials.
- **Cron endpoint** is protected by `CRON_SECRET` and returns 500 when the secret is not configured — it must not be publicly triggerable.
- **Admin routes** enforce an `admin` role check and return `403` otherwise.
- **Photo storage**: uploaded files are stored under `photos/` and served by a Flask route; the app configures no authentication on `/photos/<path>`.
- Public pages expose no donor/officer contact information beyond what the app itself renders (officer name, NIP, and location are watermarked onto attendance photos by design).

## Troubleshooting

### `/cron/fetch-lcs` returns "CRON_SECRET not configured"

`CRON_SECRET` is missing from the environment. Set it in `.env` (or the process environment) and restart.

### Watermark font error at startup/attendance

`FONT_PATH` defaults to `/usr/share/fonts/truetype/arial/Arial.ttf` (hardcoded). On systems without that file, install the font or edit the `FONT_PATH` constant at the top of `app.py`.

### Attendance photo missing from admin views

The photo row references a file under `photos/`. If the file was deleted (photos are gitignored and not part of backups by default), the UI falls back to showing the filename.

## Contributing

1. Fork the repository.
2. Create a feature branch (`feature/...` or `fix/...`).
3. Make your changes and run `bash scripts/install-hooks.sh` so the pre-commit secret scan runs locally.
4. Open a pull request describing the change and how it was tested.

There is no automated test or lint step — verify manually against a local instance.

## License

A license has not yet been specified.