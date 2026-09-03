# MEMORY — PPL Absensi

## 1. CORE SUMMARY

Single-file Flask monolith (`app.py`, 2275 lines) for Indonesian agricultural field officers (PPL). SQLite3, session auth, Tailwind CSS frontend. Three domains: Absensi (GPS-photo attendance), Kegiatan (activity logs), LCS (Epusluh API reporting with photo evidence). No ORM, no tests, no Docker, no CI/CD. Port 5151, WITA timezone.

## 2. DOMAIN BREAKDOWN

### Absensi
- Morning ("datang" 06-11:59) and afternoon ("pulang" 13-19:59) attendance
- GPS coords + photo → watermark overlay → saved to `photos/`
- Watermark: datetime, coords, desa/kec/kab/prov, altitude/speed, status, instansi, nama, index
- Manual entry with custom timestamp (admin only)
- Monthly PDF: landscape legal, grouped by day, signature block (KELSI, KATIMKER, PPL)
- CSV export of all records

### Kegiatan
- Photo + description (uraian) + results (hasil)
- Same watermark pattern (no status field)
- No export — managed via admin panel

### LCS (Layanan Komunikasi dan Informasi)
- Per-user Epusluh credentials stored in `users` table
- Fetch pending LCS from Epusluh API on login + cron
- Import via API or manual JSON (dd-mm-yyyy date conversion)
- Upload 3 evidence photos (LIKE, COMMENT, SHARE) via multipart PUT
- Delete-to-pending (soft revert)
- **Monthly PDF**: A4 table with evidence thumbnails at 80×80pt
- **Monthly Excel**: xlsx with same data, PNG lossless photos at 90×90pt centered in cell
- Frontend: month-grouped accordion, auto-advance after upload, photo preview, icons, progress bar
- Cron endpoint `/cron/fetch-lcs` iterates all users with creds

### Admin
- User CRUD, manual absen, view all records per domain
- Epusluh credential test button
- Delete absensi/kegiatan (DB row + photo file)

## 3. API MAP

### Authentication
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET/POST | `/login` | Public | POST with form `username`,`password` |
| GET | `/logout` | Session | `session.clear()` |
| POST | `/set-coordinate` | Session | JSON `{lat, lon}` → session |
| GET | `/get-metadata` | Session | Returns user + GPS + absen status + index |

### Absensi
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET/POST | `/absen` | Session | POST: multipart `photo` + coords → returns JPEG |
| GET/POST | `/manual-absen` | Session | Admin. Form with `timestamp`, `photo` |
| GET | `/check-today` | Session | JSON `{datang, pulang, kegiatan}` |
| GET | `/export-absensi-bulanan` | Session | POST: `bulan`, `tahun` → PDF |
| GET | `/export-csv` | Session | All absensi CSV |

### Kegiatan
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET/POST | `/kegiatan` | Session | POST: `foto_kegiatan`, `uraian_kegiatan`, `hasil_kegiatan` |

### LCS
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET/POST | `/lcs` | Session | POST: multipart + `lcs_id`, `content_title`, 3 evidence files |
| POST | `/lcs/delete` | Session | JSON `{lcs_id}` → deletes + restores to pending |
| POST | `/lcs/import-pending` | Session | Fetches from Epusluh API |
| POST | `/lcs/import-manual` | Session | JSON `{data: [{id, title, link, ...}]}` |
| GET | `/lcs/get-pending` | Session | Returns JSON array of pending LCS |
| GET/POST | `/lcs/download-report` | Session | POST: `bulan`, `tahun` → PDF |
| GET/POST | `/lcs/download-excel` | Session | POST: `bulan`, `tahun` → xlsx with embedded photos |

### Admin
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET | `/admin/absensi` | Admin | All absensi joined with users |
| POST | `/admin/absensi/delete/<id>` | Admin | Deletes row + photo file |
| GET | `/admin/kegiatan` | Admin | All kegiatan joined with users |
| POST | `/admin/kegiatan/delete/<id>` | Admin | Deletes row + photo file |
| GET | `/admin/users` | Admin | User list |
| POST | `/admin/users/add` | Admin | Form with all user fields |
| POST | `/admin/users/edit/<id>` | Admin | Form update |
| POST | `/admin/users/delete/<id>` | Admin | DELETE user |
| POST | `/admin/users/test-epusluh` | Admin | `user_id` → tests Epusluh login |
| GET | `/absensi-log` | Admin | Card-based log viewer |

### Cron
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET | `/cron/fetch-lcs` | `?secret=` | Fetches LCS for all users with creds |

### Static
| Method | Path | Auth | Notes |
|--------|------|------|-------|
| GET | `/photos/<path>` | Public | Serves uploaded files |

## 4. DATA MAP

### Tables

**users**
`id|username|password|nama|nip|instansi|desa|kecamatan|kabupaten|provinsi|role|epusluh_username|epusluh_password`

**absensi**
`id|user_id→users|timestamp|foto_path|watermark_text`

**kegiatan**
`id|user_id→users|timestamp|foto_path|uraian|hasil`

**lcs_reports**
`id|user_id→users|lcs_id|content_title|timestamp|evidence_like_path|evidence_comment_path|evidence_share_path|epusluh_response`

**lcs_pending**
`id|lcs_id+user_id UNIQUE|content_title|link|date|instruction|media_type|viewer_count|user_id→users`

### Relationships
- `users` 1:N `absensi`, `kegiatan`, `lcs_reports`, `lcs_pending`
- All photos stored in `photos/` dir, referenced by path

### Storage Notes
- SQLite file: `absensi.db` (in repo root — not gitignored)
- Extra DB copies: `absensi-7_53.db`, `absensi-64_96.db` (merged into main)
- `photos/` dir is gitignored via `.gitignore`
- App passwords: **hashed** via `werkzeug.security.generate_password_hash`
- Epusluh passwords: stored in plain text (user-provided, required for API auth)
- Seed data in `seed.py`: 2 users (admin + user), auto-migrates plain-text to hashed

## 5. UI MAP

### Page Tree
```
/login                          → login.html
/dashboard                      → dashboard.html
  ├── /absen                    → absen.html
  ├── /kegiatan                 → kegiatan.html
  ├── /lcs                      → lcs.html
  ├── /lcs/download-report      → lcs_download.html
  ├── /export-absensi-bulanan   → export_absensi_bulanan.html
  ├── /manual-absen (admin)     → manual_absen.html
  ├── /absensi-log (admin)      → absensi_log.html
  ├── /admin/users (admin)      → admin_users.html
  ├── /admin/absensi (admin)    → admin_absensi.html
  └── /admin/kegiatan (admin)   → admin_kegiatan.html
```

### Template Features
- `base.html`: Shell with Tailwind CDN + Poppins font + custom `xs` breakpoint
- `login.html`: Glass-morphism card, gradient bg, async fetch w/ toast
- `dashboard.html`: Farming theme, green gradient, glass cards, role-based menus, AJAX on load
- `absen.html`: 3-step wizard (data → foto → kirim), `getUserMedia` camera, GPS, canvas capture
- `kegiatan.html`: 3-step wizard, client-side image compression, XHR progress bar
- `lcs.html` (562 lines): Month-grouped accordion pending list, auto-advance upload wizard, photo preview thumbnails, icon labels (👍 LIKE / 💬 KOMENTAR / 🔄 BAGIKAN), progress bar, history with month groups and delete without reload, mobile responsive (flex-wrap, 44px touch targets, responsive padding)
- `lcs_download.html`: Two-button form (PDF indigo + Excel green), shared year/month selects
- `admin_users.html`: Split add (L) + table (R), edit modal, test koneksi button
- `admin_absensi.html` / `admin_kegiatan.html`: Table with filter + delete

### Component Patterns
- All JS inline in templates (no separate JS files)
- Form encoding: `multipart/form-data` for photo uploads, `application/json` for LCS delete/import
- Flash messages via inline toast divs (no Flask `flash` used)
- Mobile-first responsive: `p-3 sm:p-6` body, `flex-wrap` headers, `py-2.5` minimum touch targets

## 6. INFRA MAP

| Aspect | Detail |
|--------|--------|
| Runtime | Python 3.13.4, Flask dev server (`app.run(debug=True)`) |
| Host | Binds `0.0.0.0:5151` |
| Database | SQLite3 file (`absensi.db`) |
| Storage | Local filesystem `photos/` dir (~172 files) |
| External | Epusluh API `https://2025.epusluh.id/api/v1` |
| Containerization | None |
| CI/CD | None |
| Monitoring | None |
| Backup | Manual `absensi.db` copies |
| Reverse proxy | Not configured (recommend nginx/caddy + HTTPS) |

## 7. CHANGE DIGEST

### Committed (chronological):

| Hash | Description |
|------|-------------|
| `988cc3e` | Init |
| `d9f87be` | PDF image compression |
| `792617d` | Admin kegiatan page |
| `d7d3978` | Timezone-aware absensi, watermark kegiatan, monthly PDF export |
| `68f6bcf` | Timezone handling, image upload response, UI enhancements |
| `da7389d` | Coordinate handling, enhanced monthly PDF |
| `9cc678d` | LCS upload + Epusluh integration, user management, PDF report |
| `34f2dde` | LCS import JSON, pending data mgmt, custom date for backdated reports |
| `7b931f8` | Dashboard redesign with modern UI and card layout |
| `6ccbc4c` | Farming theme, green gradient, glass cards |
| `74cf89d` | Capture button safeguard, dashboard back buttons, LCS reupload, save to pending |
| `37f97ed` | LCS upload flow improvement, delete-to-pending feature |
| `df2e35a` | Multi-PPL support with per-user Epusluh accounts |

### Uncommitted (current session):

| Area | Changes |
|------|---------|
| **Security** | Moved secrets to env vars (`SECRET_KEY`, `CRON_SECRET`). Added password hashing via `werkzeug.security` with auto-migration. Created `.env.example`. |
| **Seed data** | Extracted to `seed.py` (`SEED_USERS` list + `seed_default_users()`). Added password field to admin edit modal. |
| **Excel export** | New route `/lcs/download-excel` using openpyxl. xlsx with title, info block, 33 data rows, 99 PNG photos at 90×90pt (centered, lossless), signature block with printed date before signatures. Added `openpyxl==3.1.5` to requirements. Updated `lcs_download.html` with two-formaction buttons. |
| **Bug fixes** | Fixed `%%m` → `%m` in SQL strftime (caused wrong month filtering). Fixed missing-photo fallback (shows filename, not just `-`). |
| **LCS page UI** | Month-grouped accordion for pending items. Auto-advance after upload (no page reload). Photo preview thumbnails. Icon labels: 👍 💬 🔄. Progress bar. History month groups with delete without reload. Larger touch targets (44px). Mobile responsive (flex-wrap, responsive padding). |
| **DB merge** | Merged `absensi-7_53.db` (47 rows, April 2026) into main `absensi.db`. Total LCS reports: 80 (April + June). |

Tip: Always check `app.py` first. Templates are in `templates/`. DB schema is created in `init_db()` at lines 72-172. Seed data defined in `seed.py`, called via `seed.seed_default_users()` in `_seed_default_users()` at line 175.
