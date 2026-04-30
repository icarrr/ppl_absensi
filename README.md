# PPL Absensi - Sistem Laporan Penyuluh Pertanian

A Flask-based web application for managing attendance (absensi), daily activities (kegiatan), and LCS (Layanan Comunikasi dan Informasi) reporting for Penyuluh Pertanian Lapangan (PPL).

## Features

### 1. **Multi-User Support**
- Support for multiple PPL (Penyuluh Pertanian Lapangan)
- Each PPL has their own:
  - Personal data (NIP, nama, instansi, wilayah kerja)
  - Epusluh account credentials
  - Isolated LCS pending items

### 2. **Attendance System (Absensi)**
- Automatic watermark with timestamp, coordinates, and user data
- Morning (datang) and afternoon (pulang) attendance
- Manual attendance entry with custom timestamp
- PDF export for monthly attendance reports

### 3. **Daily Activities (Kegiatan)**
- Photo documentation with watermark
- Activity description (uraian) and results (hasil)
- Automatic metadata embedding

### 4. **LCS (Layanan Comunikasi dan Informasi)**
- **Per-user Epusluh integration**: Each PPL uses their own Epusluh account
- Auto-fetch pending LCS on login
- Cron job support for periodic LCS fetching
- Upload evidence (LIKE, COMMENT, SHARE) directly to Epusluh
- Import LCS from API or manual JSON input
- Monthly LCS reports in PDF format

### 5. **Admin Dashboard**
- User management with Epusluh credential testing
- View and manage all users' attendance and activities
- Delete/reset functionality for attendance and LCS reports

## Installation

### Prerequisites
- Python 3.8+
- pip
- virtualenv (recommended)

### Steps

```bash
# Clone the repository
git clone https://github.com/yourusername/ppl_absensi.git
cd ppl_absensi

# Create virtual environment
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Initialize the database
python -c "from app import init_db; init_db()"

# Run the application
python app.py
```

The application will be available at `http://localhost:5151`

## Configuration

### Epusluh Integration

1. **Per-User Setup**: Each PPL must have their own Epusluh credentials:
   - Login as admin
   - Go to "Kelola Users"
   - Add/edit user and fill in `Epusluh Username` and `Epusluh Password`
   - Use the "Test" button to verify credentials

2. **Cron Job Setup** (Optional):
   - Generate a secure secret:
     ```bash
     python -c "import secrets; print(secrets.token_urlsafe(32))"
     ```
   - Update `CRON_SECRET` in `app.py`
   - Add cron job:
     ```bash
     crontab -e
     ```
     Add line (adjust time as needed):
     ```
     0 */6 * * * curl -s "http://your-domain.com/cron/fetch-lcs?secret=YOUR_SECRET" >> /tmp/lcs_cron.log 2>&1
     ```

### Auto-Migration

The application automatically migrates the database on startup:
- Adds `epusluh_username` and `epusluh_password` columns to `users` table if missing
- Adds `user_id` column to `lcs_pending` table if missing
- Migrates existing LCS data to appropriate users

## Usage

### User Roles

#### **Admin**
- Access: `/admin/users`, `/admin/absensi`, `/admin/kegiatan`, `/manual-absen`, `/absensi-log`
- Can manage all users and view all records
- Can perform manual attendance entry

#### **User (PPL)**
- Access: `/absensi`, `/kegiatan`, `/lcs`, `/export-absensi-bulanan`
- Manage their own attendance and activities
- Upload LCS using their own Epusluh account
- Export monthly attendance PDF

### Typical Workflow

1. **Login** → System auto-fetches pending LCS for your Epusluh account
2. **Absen** → Take photo for morning/afternoon attendance
3. **Foto Kegiatan** → Document daily activities
4. **LCS** → Upload evidence (LIKE, COMMENT, SHARE) for pending content
5. **Export** → Generate monthly attendance PDF report

## API Endpoints

### Authentication
- `POST /login` - User login
- `GET /logout` - User logout

### User Management (Admin only)
- `GET /admin/users` - List all users
- `POST /admin/users/add` - Add new user
- `POST /admin/users/edit/<id>` - Edit user
- `POST /admin/users/delete/<id>` - Delete user
- `POST /admin/users/test-epusluh` - Test Epusluh credentials

### Attendance
- `GET/POST /absen` - Submit attendance
- `GET/POST /manual-absen` - Manual attendance entry (admin)
- `GET /export-absensi-bulanan` - Export monthly PDF

### Activities
- `GET/POST /kegiatan` - Submit daily activity

### LCS
- `GET/POST /lcs` - View/upload LCS
- `GET /lcs/get-pending` - Get pending LCS (JSON)
- `POST /lcs/import-pending` - Import pending LCS from Epusluh API
- `POST /lcs/import-manual` - Import LCS from JSON
- `POST /lcs/delete` - Delete LCS report
- `GET /lcs/download-report` - Download monthly LCS report

### Cron
- `GET /cron/fetch-lcs?secret=SECRET` - Fetch LCS for all users (cron job)

## Database Schema

### users
- `id` - Primary key
- `username` - Login username (unique)
- `password` - Login password
- `nama` - Full name
- `nip` - Nomor Induk Pegawai
- `instansi` - BPP/Instansi
- `desa`, `kecamatan`, `kabupaten`, `provinsi` - Work area
- `role` - 'user' or 'admin'
- `epusluh_username`, `epusluh_password` - Epusluh credentials

### absensi
- `id` - Primary key
- `user_id` - Foreign key to users
- `timestamp` - Attendance timestamp
- `foto_path` - Photo path
- `watermark_text` - Embedded watermark data

### kegiatan
- `id` - Primary key
- `user_id` - Foreign key to users
- `timestamp` - Activity timestamp
- `foto_path` - Photo path
- `uraian` - Activity description
- `hasil` - Activity results

### lcs_pending
- `id` - Primary key
- `lcs_id` - LCS ID from Epusluh
- `content_title` - Content title
- `link` - Content link
- `date` - Content date
- `instruction`, `media_type`, `viewer_count` - LCS metadata
- `user_id` - Foreign key to users (UNIQUE constraint with lcs_id)

### lcs_reports
- `id` - Primary key
- `user_id` - Foreign key to users
- `lcs_id` - LCS ID
- `content_title` - Content title
- `timestamp` - Upload timestamp
- `evidence_like_path`, `evidence_comment_path`, `evidence_share_path` - Evidence photos
- `epusluh_response` - API response

## Security Notes

1. **Change `CRON_SECRET`** to a secure random string
2. **Change `app.secret_key`** to a secure value in production
3. **Use HTTPS** in production
4. **Database file (`absensi.db`)** should be backed up regularly
5. **Epusluh passwords** are stored in plain text - consider encryption for production

## Technologies Used

- **Backend**: Python 3, Flask
- **Database**: SQLite3
- **Image Processing**: Pillow (PIL)
- **PDF Generation**: ReportLab
- **Frontend**: HTML, Tailwind CSS, JavaScript (Vanilla)
- **API Integration**: Epusluh API (https://2025.epusluh.id)

## Troubleshooting

### "Konten LCS yang perlu diupload" not showing
- Check if user has Epusluh credentials set
- Verify `lcs_pending` table has `user_id` set correctly
- Check browser console for JavaScript errors
- Run: `sqlite3 absensi.db "SELECT * FROM lcs_pending WHERE user_id IS NULL"` to find unassigned rows

### Login fails
- Verify credentials in database
- Check if user is active (not deleted)

### LCS upload fails
- Test Epusluh credentials using "Test" button in admin panel
- Check if LCS ID is already uploaded (check `lcs_reports` table)
- Verify evidence files are valid images

## License

MIT License

## Contributing

Pull requests are welcome. For major changes, please open an issue first to discuss what you would like to change.

---

**Developed for Penyuluh Pertanian Indonesia 🌾**
