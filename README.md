# PPL Absensi

Flask-based attendance & reporting system for Penyuluh Pertanian Lapangan (PPL) in Sulawesi Barat, Indonesia.

## Features

- **Attendance (Absensi)** — GPS-anchored photo attendance with watermark (coords, timestamp, user data). Morning ("datang") and afternoon ("pulang") slots. Manual entry with custom timestamp.
- **Daily Activities (Kegiatan)** — Photo-documented activity logs with description and results.
- **LCS Reporting** — Upload LIKE/COMMENT/SHARE evidence photos to Epusluh API per-user. Import pending items from API or JSON. Monthly PDF report.
- **Admin Panel** — User CRUD, Epusluh credential testing, view/delete all attendance & activities.
- **PDF Exports** — Monthly attendance report (landscape legal) and LCS report (A4) with photo thumbnails and signature blocks.
- **Cron** — `/cron/fetch-lcs` fetches pending LCS for all users with Epusluh credentials.

## Architecture

Monolithic single-file Flask app. SQLite3 database, no ORM. Session-based auth. External integration with Epusluh API v1.

```
[Browser] → [Flask app.py] → [SQLite3 absensi.db]
                  ↓
            [photos/ dir]
                  ↓
            [Epusluh API]
```

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.13.4, Flask 3.1.2 |
| Database | SQLite3 (raw SQL) |
| Images | Pillow 12.1.0 (watermark, resize) |
| PDF | ReportLab 4.4.7 |
| HTTP | requests 2.32.5 |
| Frontend | Tailwind CSS (CDN), Vanilla JS, HTML5 Camera/Geolocation APIs |
| Font | Poppins (Google Fonts) |

## Project Structure

```
├── app.py                 # 2008-line monolith: routes, DB, helpers, PDF
├── requirements.txt       # Python deps
├── init.sql               # Seed: 2 test users (admin + ppl)
├── absensi.db             # SQLite database
├── photos/                # Uploaded photos (~109 files)
├── templates/             # 13 Jinja2 templates
│   ├── base.html, login.html, dashboard.html
│   ├── absen.html, kegiatan.html
│   ├── lcs.html, lcs_download.html
│   ├── manual_absen.html, absensi_log.html
│   ├── admin_absensi.html, admin_kegiatan.html, admin_users.html
│   └── export_absensi_bulanan.html
└── docs/                  # Documentation
```

## Setup & Run

```bash
git clone <repo> && cd ppl_absensi
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # edit .env with your SECRET_KEY and CRON_SECRET
python app.py
# → http://localhost:5151
```

### Default users (from init.sql)

| Username | Password | Role  |
|----------|----------|-------|
| afriani  | (set in init.sql) | user  |
| icar     | (set in init.sql) | admin |

## Configuration

Via environment variables (copy `.env.example` to `.env`):

| Setting | Default | Notes |
|---------|---------|-------|
| `SECRET_KEY` | auto-generated | Flask session signing key |
| `CRON_SECRET` | (required) | Secret for `/cron/fetch-lcs` |
| `FONT_PATH` | `/usr/share/fonts/truetype/arial/Arial.ttf` | Font for watermark |
| `DB_PATH` | `absensi.db` | SQLite file |
| `UPLOAD_DIR` | `photos` | Photo storage |
| `LCS_API_BASE` | `https://2025.epusluh.id/api/v1` | Epusluh API |

### Cron setup

```bash
crontab -e
0 */6 * * * curl -s "http://localhost:5151/cron/fetch-lcs?secret=YOUR_SECRET" >> /tmp/lcs_cron.log 2>&1
```

## Deployment

Run behind a reverse proxy (nginx/caddy) with HTTPS. Set `app.secret_key` and `CRON_SECRET` via environment variables. The app listens on `0.0.0.0:5151`. There is no Dockerfile or CI/CD configuration in the repository.

## Important Notes

- **Plain-text passwords** — Epusluh credentials stored in plain text (user-provided, used for API auth). App passwords are now hashed via `werkzeug.security`.
- **SQLite3** — not suitable for concurrent write-heavy workloads. Consider PostgreSQL for scale.
- **Auto-migration** — `init_db()` runs on first request and adds missing columns via `ALTER TABLE`.
- **No tests, no CI/CD** — the repository has no testing infrastructure.
- **Photo files** — stored on local filesystem under `photos/`, served via Flask route.
- **Time zone** — hardcoded to `Asia/Makassar` (WITA, UTC+8).
