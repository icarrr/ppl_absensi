# Architecture

## System Overview

Single-file Flask monolith serving a Jinja2 frontend with SQLite3 persistence. External integration with the Epusluh API for LCS reporting. Photo files stored on local filesystem.

```mermaid
graph TB
    subgraph Browser
        HTML[Jinja2 Templates]
        JS[Vanilla JS]
        TAIL[Tailwind CSS CDN]
        GPS[Geolocation API]
        CAM[Camera API]
    end

    subgraph Server[Flask app.py :5151]
        ROUTES[Route Handlers]
        HELPERS[Helper Functions]
        PDF[PDF Generator / ReportLab]
        XLSX[Excel Generator / openpyxl]
        WATER[Watermark Engine]
        DB[SQLite3 Driver]
    end

    subgraph Storage
        SQL[(absensi.db)]
        PHOTOS[(photos/ dir)]
    end

    subgraph External
        EP[Epusluh API<br/>2025.epusluh.id]
    end

    Browser <-->|HTTP| ROUTES
    ROUTES --> HELPERS --> WATER
    ROUTES --> PDF
    ROUTES --> XLSX
    ROUTES --> DB <--> SQL
    WATER --> PHOTOS
    ROUTES -->|POST/PUT multipart| EP
    EP -->|GET /lcs| ROUTES
```

## Application Architecture

### Route Layer

All routes defined in `app.py:441-2275`. No blueprints, no class-based views.

| Group | Routes | Auth |
|-------|--------|------|
| Auth | `/login`, `/logout`, `/set-coordinate`, `/get-metadata` | Session |
| Dashboard | `/`, `/dashboard` | Session |
| Absensi | `/absen`, `/manual-absen`, `/check-today`, `/export-absensi-bulanan`, `/export-csv` | Session |
| Kegiatan | `/kegiatan` | Session |
| LCS | `/lcs`, `/lcs/delete`, `/lcs/import-pending`, `/lcs/import-manual`, `/lcs/get-pending`, `/lcs/download-report`, `/lcs/download-excel` | Session |
| Admin | `/admin/absensi`, `/admin/absensi/delete/<id>`, `/admin/kegiatan`, `/admin/kegiatan/delete/<id>`, `/admin/users`, `/admin/users/add`, `/admin/users/edit/<id>`, `/admin/users/delete/<id>`, `/admin/users/test-epusluh`, `/absensi-log` | Session + `admin_only()` |
| Cron | `/cron/fetch-lcs?secret=...` | `CRON_SECRET` |
| Static | `/photos/<path>` | Public |

### Helper Layer

- `waktu_absen(now)` — returns `"datang"` (06:00-11:59) or `"pulang"` (13:00-19:59)
- `get_random_default_coord()` — random jitter ±2m around base coordinate (-3.4001, 119.1969)
- `add_watermark(image, text)` — PIL overlay at bottom-right with shadow
- `compress_image_for_pdf(img_path)` — Pillow resize+compress to ~400px
- `make_pdf_image(img_path)` — returns RLImage at 80×80pt or Paragraph fallback
- `extract_status_absen()` / `extract_koordinat()` — regex parse from watermark text

### PDF Generation Layer

- **Attendance PDF** (`export_absensi_bulanan`): `landscape(legal)`, grouped by day with datang/pulang columns, auto-generated uraian/hasil text, signature block (KELSI, KATIMKER, PPL).
- **LCS Report PDF** (`lcs_download_report`): `A4`, per-row evidence photo thumbnails at 80×80pt, signature block.

### Excel Generation Layer

- **LCS Report Excel** (`lcs_download_excel`): xlsx with title, info block, data table, evidence photos embedded as PNG thumbnails (90×90pt, centered in cell), signature block with printed date before signatures. Matches PDF layout.

### LCS Service Layer

- `lcs_login()` — POST `/auth/login` → JWT token
- `lcs_upload()` — POST `/lcs/{id}` with multipart PUT override, 3 evidence files
- `get_available_lcs_ids()` / `get_available_lcs_data()` — GET `/lcs?page=1&per_page=50`, sync to `lcs_pending`
- `cron_fetch_lcs()` — iterates all users with Epusluh credentials, calls `get_available_lcs_ids()` per user

## Auth Flow

```mermaid
sequenceDiagram
    Browser->>Server: POST /login (username, password)
    Server->>SQLite: SELECT ... WHERE username=?
    SQLite-->>Server: user row
    Server->>Server: check_password_hash(password, hash)
    Server->>Session: session["user"] = {id, nama, role, ...}
    Server->>Epusluh: POST /auth/login (epusluh_username, epusluh_password)
    alt has Epusluh creds
        Epusluh-->>Server: JWT token
        Server->>Epusluh: GET /lcs (Bearer token)
        Epusluh-->>Server: pending LCS list
        Server->>SQLite: INSERT/REPLACE lcs_pending
    end
    Server-->>Browser: redirect /dashboard
```

Subsequent requests: `session["user"]` checked on every protected route. Admin routes additionally call `admin_only()` which calls `abort(403)` if role != "admin".

## Data Flow — Attendance

```mermaid
sequenceDiagram
    Browser->>Browser: getUserMedia() capture photo
    Browser->>Browser: getCurrentPosition() GPS
    Browser->>Server: POST /absen (photo file + coordinates)
    Server->>Server: PIL resize to 972x1296
    Server->>Server: add_watermark(timestamp, coords, user, status)
    Note over Server: Watermark includes: datetime, coords, desa, kecamatan, kabupaten, provinsi, altitude, speed, status, instansi, nama, index
    Server->>photos/: save JPEG
    Server->>SQLite: INSERT absensi
    Server-->>Browser: send_file JPEG
```

## Data Flow — LCS Upload

```mermaid
sequenceDiagram
    Browser->>Server: POST /lcs (lcs_id, 3 evidence files)
    Server->>Server: save files to photos/
    Server->>Epusluh: lcs_login() → token
    Server->>Epusluh: POST /lcs/{id} multipart PUT (like, comment, share)
    alt success (200/201)
        Server->>SQLite: INSERT lcs_reports
        Server-->>Browser: redirect /lcs
    else failure
        Server-->>Browser: error message
    end
```

## Deployment

No Docker, no CI/CD. Run directly:

```bash
python app.py
```

Recommended production setup: reverse proxy (nginx/caddy) with HTTPS, set `SECRET_KEY` and `CRON_SECRET`, regular `absensi.db` backups.

## Security Context

- **Sessions**: Flask signed cookies (`SECRET_KEY` from environment or auto-generated).
- **Passwords**: Hashed via `werkzeug.security.generate_password_hash`. Plain-text comparison removed. Auto-migration on startup.
- **Epusluh credentials**: Stored in plain text in `users` table (user-provided, required for API auth).
- **File upload**: JPEG/PNG photos stored in `photos/`, served via Flask route.
- **Cron endpoint**: Token-protected via query param matching `CRON_SECRET` env var.
