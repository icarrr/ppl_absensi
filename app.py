import io
import os
import random
import re
import sqlite3
import uuid
from collections import defaultdict
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

import requests
from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   send_file, send_from_directory, session, url_for)
from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import landscape, legal
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__, template_folder="templates")
app.secret_key = os.environ.get("SECRET_KEY", os.urandom(24).hex())

# Auto-migrate on first request
@app.before_request
def ensure_db_migration():
    if not hasattr(app, '_db_migrated'):
        init_db()
        app._db_migrated = True
# CONFIG
# =====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "absensi.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "photos")
FONT_PATH = "/usr/share/fonts/truetype/arial/Arial.ttf"
FONT_SIZE = 35
TEXT_COLOR = (255, 255, 255)
SHADOW_COLOR = (0, 0, 0)
MARGIN = 30
LINE_SPACING = 6

# LCS API CONFIG
LCS_API_BASE = "https://2025.epusluh.id/api/v1"

# CRON CONFIG
CRON_SECRET = os.environ.get("CRON_SECRET", "")

NAMA_BULAN_ID = {
    1: "Januari",
    2: "Februari",
    3: "Maret",
    4: "April",
    5: "Mei",
    6: "Juni",
    7: "Juli",
    8: "Agustus",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Desember",
}

os.makedirs(UPLOAD_DIR, exist_ok=True)

# =====================
# DATABASE INIT
# =====================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT,
        nama TEXT,
        nip TEXT,
        instansi TEXT,
        desa TEXT,
        kecamatan TEXT,
        kabupaten TEXT,
        provinsi TEXT,
        role TEXT DEFAULT 'user',
        epusluh_username TEXT,
        epusluh_password TEXT
    )
    """)

    c.execute("PRAGMA table_info(users)")
    columns = [col[1] for col in c.fetchall()]
    if "epusluh_username" not in columns:
        c.execute("ALTER TABLE users ADD COLUMN epusluh_username TEXT")
    if "epusluh_password" not in columns:
        c.execute("ALTER TABLE users ADD COLUMN epusluh_password TEXT")

    c.execute("""
    CREATE TABLE IF NOT EXISTS absensi (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        timestamp TEXT,
        foto_path TEXT,
        watermark_text TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS kegiatan (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        timestamp TEXT,
        foto_path TEXT,
        uraian TEXT,
        hasil TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS lcs_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        lcs_id TEXT,
        content_title TEXT,
        timestamp TEXT,
        evidence_like_path TEXT,
        evidence_comment_path TEXT,
        evidence_share_path TEXT,
        epusluh_response TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS lcs_pending (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lcs_id TEXT,
        content_title TEXT,
        link TEXT,
        date TEXT,
        instruction TEXT,
        media_type TEXT,
        viewer_count INTEGER,
        user_id INTEGER,
        UNIQUE(lcs_id, user_id)
    )
    """)

    c.execute("""
        DELETE FROM lcs_reports
        WHERE id NOT IN (
            SELECT id FROM (
                SELECT id, ROW_NUMBER() OVER (
                    PARTITION BY user_id, lcs_id
                    ORDER BY json_extract(epusluh_response,'$.status') DESC, id DESC
                ) rn FROM lcs_reports
            ) WHERE rn = 1
        )
        """)
    c.execute("""
    CREATE UNIQUE INDEX IF NOT EXISTS idx_lcs_reports_user_content
    ON lcs_reports(user_id, lcs_id)
    """)

    c.execute("PRAGMA table_info(lcs_pending)")
    pending_cols = [col[1] for col in c.fetchall()]
    if "date" not in pending_cols:
        c.execute("ALTER TABLE lcs_pending ADD COLUMN date TEXT")
    if "instruction" not in pending_cols:
        c.execute("ALTER TABLE lcs_pending ADD COLUMN instruction TEXT")
    if "media_type" not in pending_cols:
        c.execute("ALTER TABLE lcs_pending ADD COLUMN media_type TEXT")
    if "viewer_count" not in pending_cols:
        c.execute("ALTER TABLE lcs_pending ADD COLUMN viewer_count INTEGER")
    if "user_id" not in pending_cols:
        c.execute("ALTER TABLE lcs_pending ADD COLUMN user_id INTEGER")
        # Migrate existing data: assign to first user with Epusluh credentials
        c.execute("SELECT id FROM users WHERE epusluh_username != '' AND epusluh_password != '' LIMIT 1")
        first_user = c.fetchone()
        if first_user:
            c.execute("UPDATE lcs_pending SET user_id = ? WHERE user_id IS NULL", (first_user[0],))
            print(f"Migrated existing lcs_pending rows to user_id {first_user[0]}")

    # Normalize legacy DD-MM-YYYY dates to YYYY-MM-DD
    c.execute("""
        UPDATE lcs_pending
        SET date = substr(date,7,4) || '-' || substr(date,4,2) || '-' || substr(date,1,2)
        WHERE date GLOB '[0-9][0-9]-[0-9][0-9]-[0-9][0-9][0-9][0-9]'
    """)

    conn.commit()
    conn.close()

    _seed_default_users()


def _seed_default_users():
    import seed
    seed.seed_default_users(DB_PATH)


# =====================
# HELPER
# =====================
def waktu_absen(now):
    if 6 <= now.hour < 12:
        return "datang"
    elif 13 <= now.hour <= 19:
        return "pulang"
    return "datang"


def get_random_default_coord():
    """
    Generate koordinat random ±2 meter dari titik default
    """
    BASE_LAT = -3.4001
    BASE_LON = 119.1969

    # ±2 meter (1m ≈ 0.000009 deg)
    delta = 0.000018

    lat = BASE_LAT + random.uniform(-delta, delta)
    lon = BASE_LON + random.uniform(-delta, delta)

    lat_s = f"{lat:.6f}S" if lat < 0 else f"{lat:.6f}N"
    lon_s = f"{lon:.6f}E" if lon > 0 else f"{lon:.6f}W"

    return lat_s, lon_s


def get_index_number(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM absensi WHERE user_id=?", (user_id,))
    count = c.fetchone()[0]
    conn.close()
    return count + 1


def extract_status_absen(watermark_text):
    if not watermark_text:
        return "-"
    for line in watermark_text.split("\n"):
        line_lower = line.lower().strip()
        if line_lower.startswith("status:"):
            return line_lower.replace("status:", "").strip()
    return "-"


def extract_koordinat(text):
    if not text:
        return "-"

    for line in text.splitlines():
        line = line.strip()

        # CASE 1: -5.5476°, 120.1759°
        m = re.search(
            r'(-?\d+\.\d+)\s*°?\s*,\s*(-?\d+\.\d+)\s*°?',
            line
        )
        if m:
            return f"{m.group(1)}, {m.group(2)}"

        # CASE 2: -3,4001S, +119,1969E or -3.4001S, +119.1969E
        m = re.search(
            r'([+-]?\d+(?:[,.]\d+)?)\s*([NS])\s*,\s*([+-]?\d+(?:[,.]\d+)?)\s*([EW])',
            line,
            re.IGNORECASE
        )
        if m:
            lat, ns, lon, ew = m.groups()

            lat = lat.replace(",", ".").replace("+", "")
            lon = lon.replace(",", ".").replace("+", "")

            lat_val = float(lat)
            lon_val = float(lon)

            if ns.upper() == "S":
                lat_val = -abs(lat_val)
            if ew.upper() == "W":
                lon_val = -abs(lon_val)

            return f"{lat_val}, {lon_val}"

    return "-"


def add_watermark(image, text):
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(FONT_PATH, FONT_SIZE)

    lines = text.split("\n")
    boxes = [draw.textbbox((0, 0), l, font=font) for l in lines]
    heights = [(b[3] - b[1]) for b in boxes]

    total_height = sum(heights) + LINE_SPACING * (len(lines) - 1)
    y = image.height - total_height - MARGIN

    for line, box, h in zip(lines, boxes, heights):
        text_width = box[2] - box[0]
        x = image.width - text_width - MARGIN

        draw.text((x+2, y+2), line, font=font, fill=SHADOW_COLOR)
        draw.text((x, y), line, font=font, fill=TEXT_COLOR)

        y += h + LINE_SPACING

    return image


def compress_image_for_pdf(
    img_path,
    max_size=(300, 300),
    quality=50
):
    """
    Resize + compress image for PDF usage.
    Return BytesIO object.
    """
    img = PILImage.open(img_path)
    img = img.convert("RGB")
    img.thumbnail(max_size)

    img_buffer = io.BytesIO()
    img.save(
        img_buffer,
        format="JPEG",
        quality=quality,
        optimize=True
    )
    img_buffer.seek(0)
    return img_buffer


def extract_tanggal(ts):
    return ts.split(" ")[0]


def extract_waktu(ts):
    return ts.split(" ")[1][:5]


# =====================
# LCS HELPER
# =====================
def lcs_login(epusluh_username, epusluh_password):
    """Login ke epusluh dan ambil token"""
    if not epusluh_username or not epusluh_password:
        print("LCS Login error: Username or password not set")
        return None
    try:
        resp = requests.post(
            f"{LCS_API_BASE}/auth/login",
            json={"username": epusluh_username, "password": epusluh_password},
            headers={
                "content-type": "application/json",
                "origin": "https://dev.epusluh.id",
                "referer": "https://dev.epusluh.id/",
                "user-agent": "Mozilla/5.0"
            },
            timeout=30
        )
        data = resp.json()
        token = data.get("data", {}).get("token")
        if data.get("status") is True and token:
            return token
    except Exception as e:
        print(f"LCS Login error: {e}")
    return None


def norm_lcs_date(s):
    """Normalize DD-MM-YYYY -> YYYY-MM-DD, leave other values untouched."""
    try:
        return datetime.strptime(s, "%d-%m-%Y").strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return s or ""


def lcs_upload(token, lcs_id, like_path, comment_path, share_path):
    """Upload evidence ke epusluh"""
    try:
        with open(like_path, "rb") as fl, \
             open(comment_path, "rb") as fc, \
             open(share_path, "rb") as fs:
            files = {
                "evidence_like_path": fl,
                "evidence_comment_path": fc,
                "evidence_share_path": fs
            }
            data = {"_method": "PUT"}
            headers = {
                "authorization": f"Bearer {token}",
                "accept": "application/json, text/plain, */*"
            }

            resp = requests.post(
                f"{LCS_API_BASE}/lcs/{lcs_id}",
                data=data,
                files=files,
                headers=headers,
                timeout=60
            )
            print(f"LCS Upload HTTP: {resp.status_code}, Response: {resp.text}")
            return resp.status_code, resp.text
    except Exception as e:
        print(f"LCS Upload error: {e}")
        return 500, str(e)


def get_available_lcs_ids(token, user_id):
    """Ambil daftar LCS yang belum diupload untuk user tertentu"""
    try:
        resp = requests.get(
            f"{LCS_API_BASE}/lcs?url=%2Flcs&page=1&per_page=50",
            headers={"authorization": f"Bearer {token}"},
            timeout=30
        )
        data = resp.json()
        ids = [item["id"] for item in data.get("data", []) if item.get("reports_count") == 0]

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        import re
        for item in data.get("data", []):
            if item.get("reports_count") == 0:
                lcs_id = item.get("id")
                title = item.get("title", "")
                title = re.sub(r'^\d+\s*\(', '(', title)
                c.execute("""
                    INSERT OR REPLACE INTO lcs_pending
                    (lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (lcs_id, title, item.get("link", ""),
                      norm_lcs_date(item.get("date", "")), item.get("instruction", ""),
                      item.get("type", ""), item.get("viewer_count", 0), user_id))
        conn.commit()
        conn.close()

        return ids
    except Exception as e:
        print(f"Get LCS IDs error: {e}")
        return []


def get_available_lcs_data(token, user_id):
    """Ambil daftar LCS yang belum diupload dengan detail untuk user tertentu"""
    try:
        resp = requests.get(
            f"{LCS_API_BASE}/lcs?url=%2Flcs&page=1&per_page=50",
            headers={"authorization": f"Bearer {token}"},
            timeout=30
        )
        data = resp.json()
        result = []

        for item in data.get("data", []):
            if item.get("reports_count") == 0:
                title = item.get("title", "")
                import re
                title = re.sub(r'^\d+\s*\(', '(', title)
                result.append({
                    "id": item.get("id"),
                    "title": title,
                    "link": item.get("link", "")
                })

        return result
    except Exception as e:
        print(f"Get LCS Data error: {e}")
        return []


# =====================
# ROUTES
# =====================
@app.route('/photos/<path:filename>')
def photos(filename):
    return send_from_directory('photos', filename)


@app.route("/set-coordinate", methods=["POST"])
def set_coordinate():
    if "user" not in session:
        return jsonify({"error": "unauthorized"}), 401

    data = request.json
    session["user"]["lat"] = data.get("lat")
    session["user"]["lon"] = data.get("lon")
    return jsonify({"success": True})


@app.route("/get-metadata")
def get_metadata():
    if "user" not in session:
        return jsonify({"error": "unauthorized"}), 401

    user = session["user"]

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "SELECT COUNT(*) FROM absensi WHERE user_id=?",
        (user["id"],)
    )
    count = c.fetchone()[0]
    conn.close()

    lat = user.get("lat", "")
    lon = user.get("lon", "")

    now = datetime.now(ZoneInfo("Asia/Makassar"))
    absen = waktu_absen(now)

    return jsonify({
        "nama": user["nama"],
        "instansi": user["instansi"],
        "desa": user["desa"],
        "kecamatan": user["kecamatan"],
        "kabupaten": user["kabupaten"],
        "provinsi": user["provinsi"],
        "lat": lat,
        "lon": lon,
        "status_absen": absen,
        "index_number": count + 1
    })


@app.route("/")
def root_redirect():
    if "user" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            SELECT id, nama, instansi, desa, kecamatan, kabupaten, provinsi, role, nip, epusluh_username, epusluh_password, password
            FROM users WHERE username=?
        """, (username,))
        user = c.fetchone()
        conn.close()

        if not user or not check_password_hash(user[11], password):
            return "Login gagal", 401

        session["user"] = {
            "id": user[0],
            "nama": user[1],
            "instansi": user[2],
            "desa": user[3],
            "kecamatan": user[4],
            "kabupaten": user[5],
            "provinsi": user[6],
            "role": user[7],
            "nip": user[8]
        }

        # Fetch LCS for this user after login if they have Epusluh credentials
        epusluh_username = user[9]
        epusluh_password = user[10]

        if epusluh_username and epusluh_password:
            token = lcs_login(epusluh_username, epusluh_password)
            if token:
                try:
                    resp = requests.get(
                        f"{LCS_API_BASE}/lcs?url=%2Flcs&page=1&per_page=50",
                        headers={"authorization": f"Bearer {token}"},
                        timeout=30
                    )
                    data = resp.json()

                    conn = sqlite3.connect(DB_PATH)
                    c = conn.cursor()

                    for item in data.get("data", []):
                        if item.get("reports_count") == 0:
                            lcs_id = item.get("id")
                            import re
                            title = item.get("title", "")
                            title = re.sub(r'^\d+\s*\(', '(', title)
                            c.execute("""
                                INSERT OR REPLACE INTO lcs_pending
                                (lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """, (lcs_id, title, item.get("link", ""),
                                  norm_lcs_date(item.get("date", "")), item.get("instruction", ""),
                                  item.get("type", ""), item.get("viewer_count", 0), user[0]))

                    conn.commit()
                    conn.close()
                except:
                    pass  # Silently fail - LCS fetch is not critical for login

        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect(url_for("login"))

    user = session["user"]

    role = user.get("role", "user")

    return render_template(
        "dashboard.html",
        nama=user["nama"],
        role=role
    )


@app.route("/absen", methods=["GET", "POST"])
def absensi():
    if "user" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        if "photo" not in request.files:
            return "Foto wajib diisi", 400

        user = session["user"]
        file = request.files["photo"]
        now = datetime.now(ZoneInfo("Asia/Makassar"))

        index_number = get_index_number(user["id"])
        absen = waktu_absen(now)

        image = PILImage.open(file.stream).convert("RGBA")
        image = image.resize((972, 1296), PILImage.LANCZOS)

        nama = request.form.get("nama") or user["nama"]
        instansi = request.form.get("instansi") or user["instansi"]
        desa = request.form.get("desa") or user["desa"]
        kecamatan = request.form.get("kecamatan") or user["kecamatan"]
        kabupaten = request.form.get("kabupaten") or user["kabupaten"]
        provinsi = request.form.get("provinsi") or user["provinsi"]
        
        lat = request.form.get("lat")
        lon = request.form.get("lon")
        if not lat or not lon:
            lat, lon = get_random_default_coord()
        coords = f"{lat}, {lon}"

        watermark = f"""{now.strftime('%d %b %Y %H:%M:%S')}
{coords}
273° W
{desa}
Kecamatan {kecamatan}
Kabupaten {kabupaten}
{provinsi}
Altitude:75.1msnm
Speed:1.8km/h
Status: {absen}
{instansi}
{nama}
Index number: {index_number}"""

        image = add_watermark(image, watermark)

        filename = f"{now.strftime('%Y%m%d%H%M%S%f')}_{index_number}.jpg"
        path = os.path.join(UPLOAD_DIR, filename)
        image.convert("RGB").save(path, quality=95)

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            INSERT INTO absensi (user_id, timestamp, foto_path, watermark_text)
            VALUES (?, ?, ?, ?)
        """, (user["id"], now.strftime("%Y-%m-%d %H:%M:%S"), path, watermark))
        conn.commit()
        conn.close()

        # ===== RETURN FILE (BLOB) =====
        return send_file(
            path,
            mimetype="image/jpeg",
            as_attachment=False,
            download_name=filename
        )
    return render_template("absen.html")


@app.route("/kegiatan", methods=["GET", "POST"])
def kegiatan():
    if "user" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        if "foto_kegiatan" not in request.files:
            return "Foto kegiatan wajib diisi", 400

        user = session["user"]
        file = request.files["foto_kegiatan"]

        timestamp = datetime.now(ZoneInfo("Asia/Makassar"))

        uraian = request.form.get("uraian_kegiatan", "")
        hasil = request.form.get("hasil_kegiatan", "")

        lat = request.form.get("lat")
        lon = request.form.get("lon")
        if not lat or not lon:
            lat, lon = get_random_default_coord()
        coords = f"{lat}, {lon}"

        # Watermark
        watermark = f"""{timestamp.strftime('%d %b %Y %H:%M:%S')}
{coords}
273° W
{user['desa']}
Kecamatan {user['kecamatan']}
Kabupaten {user['kabupaten']}
{user['provinsi']}
Altitude:75.1msnm
Speed:1.8km/h
Uraian: {uraian or '-'}
{user['instansi']}
{user['nama']}"""

        image = PILImage.open(file.stream).convert("RGBA")
        image = image.resize((972, 1296), PILImage.LANCZOS)
        image = add_watermark(image, watermark)

        # Simpan foto
        filename = f"{timestamp.strftime('%Y%m%d%H%M%S%f')}_kegiatan_{user['id']}.jpg"
        path = os.path.join(UPLOAD_DIR, filename)
        image.convert("RGB").save(path, quality=90)

        # Simpan ke DB
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            INSERT INTO kegiatan (user_id, timestamp, foto_path, uraian, hasil)
            VALUES (?, ?, ?, ?, ?)
        """, (user["id"], timestamp.strftime("%Y-%m-%d %H:%M:%S"), path, uraian, hasil))
        conn.commit()
        conn.close()

        return send_file(path, mimetype="image/jpeg", as_attachment=False)

    now = datetime.now(ZoneInfo("Asia/Makassar")).strftime("%Y-%m-%dT%H:%M")
    return render_template("kegiatan.html", now=now)


def admin_only():
    if "user" not in session or session["user"]["role"] != "admin":
        abort(403)


@app.route("/admin/absensi")
def admin_absensi():
    admin_only()
    if "user" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT 
            a.id,
            u.nama,
            a.timestamp,
            a.foto_path,
            a.watermark_text
        FROM absensi a
        JOIN users u ON a.user_id = u.id
        ORDER BY a.timestamp DESC
    """)
    rows = c.fetchall()
    conn.close()

    return render_template("admin_absensi.html", rows=rows)


@app.route("/admin/absensi/delete/<int:absen_id>", methods=["POST"])
def delete_absensi(absen_id):
    if "user" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Ambil foto_path dulu
    c.execute("SELECT foto_path FROM absensi WHERE id=?", (absen_id,))
    row = c.fetchone()

    if not row:
        conn.close()
        return "Data tidak ditemukan", 404

    foto_path = row[0]

    # Hapus DB
    c.execute("DELETE FROM absensi WHERE id=?", (absen_id,))
    conn.commit()
    conn.close()

    # Hapus file foto
    if foto_path and os.path.exists(foto_path):
        try:
            os.remove(foto_path)
        except Exception as e:
            print("Gagal hapus foto:", e)

    return redirect(url_for("admin_absensi"))


@app.route("/admin/kegiatan")
def admin_kegiatan():
    admin_only()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT
            k.id,
            u.nama,
            k.timestamp,
            k.foto_path,
            k.uraian,
            k.hasil
        FROM kegiatan k
        JOIN users u ON k.user_id = u.id
        ORDER BY k.timestamp DESC
    """)
    rows = c.fetchall()
    conn.close()

    return render_template("admin_kegiatan.html", rows=rows)


@app.route("/admin/kegiatan/delete/<int:kegiatan_id>", methods=["POST"])
def delete_kegiatan(kegiatan_id):
    admin_only()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Ambil foto_path dulu
    c.execute("SELECT foto_path FROM kegiatan WHERE id=?", (kegiatan_id,))
    row = c.fetchone()

    if not row:
        conn.close()
        return "Data tidak ditemukan", 404

    foto_path = row[0]

    # Hapus dari DB
    c.execute("DELETE FROM kegiatan WHERE id=?", (kegiatan_id,))
    conn.commit()
    conn.close()

    # Hapus file foto jika ada
    if foto_path and os.path.exists(foto_path):
        try:
            os.remove(foto_path)
        except Exception as e:
            print("Gagal hapus foto kegiatan:", e)

    return redirect(url_for("admin_kegiatan"))


@app.route("/admin/users")
def admin_users():
    admin_only()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT id, username, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, 
               epusluh_username, epusluh_password
        FROM users
        ORDER BY id ASC
    """)
    rows = c.fetchall()
    conn.close()

    return render_template("admin_users.html", rows=rows)


@app.route("/admin/users/add", methods=["POST"])
def admin_users_add():
    admin_only()

    username = request.form.get("username")
    password = request.form.get("password")
    nama = request.form.get("nama")
    nip = request.form.get("nip", "")
    instansi = request.form.get("instansi", "")
    desa = request.form.get("desa", "")
    kecamatan = request.form.get("kecamatan", "")
    kabupaten = request.form.get("kabupaten", "")
    provinsi = request.form.get("provinsi", "")
    role = request.form.get("role", "user")
    epusluh_username = request.form.get("epusluh_username", "")
    epusluh_password = request.form.get("epusluh_password", "")

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("""
            INSERT INTO users (username, password, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (username, generate_password_hash(password), nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password))
        conn.commit()
    except:
        pass
    conn.close()

    return redirect(url_for("admin_users"))


@app.route("/admin/users/edit/<int:user_id>", methods=["POST"])
def admin_users_edit(user_id):
    admin_only()

    nama = request.form.get("nama")
    nip = request.form.get("nip", "")
    instansi = request.form.get("instansi", "")
    desa = request.form.get("desa", "")
    kecamatan = request.form.get("kecamatan", "")
    kabupaten = request.form.get("kabupaten", "")
    provinsi = request.form.get("provinsi", "")
    role = request.form.get("role", "user")
    epusluh_username = request.form.get("epusluh_username", "")
    epusluh_password = request.form.get("epusluh_password", "")
    password = request.form.get("password", "")

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    if password:
        c.execute("""
            UPDATE users SET nama=?, nip=?, instansi=?, desa=?, kecamatan=?, kabupaten=?, provinsi=?, role=?, epusluh_username=?, epusluh_password=?, password=?
            WHERE id=?
        """, (nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password, generate_password_hash(password), user_id))
    else:
        c.execute("""
            UPDATE users SET nama=?, nip=?, instansi=?, desa=?, kecamatan=?, kabupaten=?, provinsi=?, role=?, epusluh_username=?, epusluh_password=?
            WHERE id=?
        """, (nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role, epusluh_username, epusluh_password, user_id))
    conn.commit()
    conn.close()

    return redirect(url_for("admin_users"))


@app.route("/admin/users/delete/<int:user_id>", methods=["POST"])
def admin_users_delete(user_id):
    admin_only()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()

    return redirect(url_for("admin_users"))


@app.route("/admin/users/test-epusluh", methods=["POST"])
def test_epusluh_credentials():
    admin_only()

    user_id = request.form.get("user_id")

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT epusluh_username, epusluh_password FROM users WHERE id=?", (user_id,))
    user_creds = c.fetchone()
    conn.close()

    if not user_creds or not user_creds[0] or not user_creds[1]:
        return jsonify({"success": False, "message": "Username atau password Epusluh belum diisi"})

    epusluh_username = user_creds[0]
    epusluh_password = user_creds[1]

    try:
        resp = requests.post(
            f"{LCS_API_BASE}/auth/login",
            json={"username": epusluh_username, "password": epusluh_password},
            headers={
                "content-type": "application/json",
                "origin": "https://dev.epusluh.id",
                "referer": "https://dev.epusluh.id/",
                "user-agent": "Mozilla/5.0"
            },
            timeout=30
        )
        return jsonify({
            "success": resp.status_code in [200, 201],
            "status_code": resp.status_code,
            "response": resp.json()
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


@app.route("/check-today")
def check_today():
    if "user" not in session:
        return jsonify({"error": "unauthorized"}), 401

    user_id = session["user"]["id"]
    today = datetime.now(ZoneInfo("Asia/Makassar")).strftime("%Y-%m-%d")
    now = datetime.now(ZoneInfo("Asia/Makassar"))

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Absen datang pagi
    c.execute("""
        SELECT timestamp FROM absensi
        WHERE user_id=? AND DATE(timestamp)=? AND CAST(strftime('%H', timestamp) AS INTEGER) < 12
    """, (user_id, today))
    datang = c.fetchone() is not None

    # Absen pulang sore
    c.execute("""
        SELECT timestamp FROM absensi
        WHERE user_id=? AND DATE(timestamp)=? AND CAST(strftime('%H', timestamp) AS INTEGER) >= 13
    """, (user_id, today))
    pulang = c.fetchone() is not None

    # Kegiatan
    c.execute("""
        SELECT id FROM kegiatan
        WHERE user_id=? AND DATE(timestamp)=?
    """, (user_id, today))
    kegiatan = c.fetchone() is not None

    conn.close()

    # Tentukan absen expected berdasarkan jam sekarang
    absen_datang_expected = not datang and now.hour >= 6
    absen_pulang_expected = not pulang and now.hour >= 13

    return jsonify({
        "datang": datang,
        "pulang": pulang,
        "kegiatan": kegiatan,
        "absen_datang_expected": absen_datang_expected,
        "absen_pulang_expected": absen_pulang_expected
    })


@app.route("/absensi-log")
def absensi_log():
    admin_only()

    if "user" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT timestamp, foto_path, watermark_text
        FROM absensi
        ORDER BY timestamp DESC
    """)
    rows = c.fetchall()
    conn.close()

    return render_template("absensi_log.html", rows=rows)


@app.route("/manual-absen", methods=["GET", "POST"])
def manual_absen():
    if "user" not in session:
        return redirect(url_for("login"))

    user = session["user"]

    if request.method == "POST":
        if "photo" not in request.files:
            return "Foto wajib diisi", 400

        file = request.files["photo"]

        # Ambil timestamp dari form
        ts_str = request.form.get("timestamp")
        if ts_str:
            # "2026-01-13T21:50" -> datetime
            timestamp = datetime.strptime(ts_str, "%Y-%m-%dT%H:%M")
        else:
            timestamp = datetime.now(ZoneInfo("Asia/Makassar"))
            
        absen = waktu_absen(timestamp)

        index_number = get_index_number(user["id"])

        # Simpan foto tanpa watermark
        image = PILImage.open(file.stream).convert("RGB")
        # Filename from real clock, not form-parsed timestamp: form value is
        # minute-precision, so two same-minute submissions would overwrite.
        filename = f"{datetime.now(ZoneInfo('Asia/Makassar')).strftime('%Y%m%d%H%M%S%f')}_manual_{index_number}.jpg"
        path = os.path.join(UPLOAD_DIR, filename)
        image.save(path, quality=95)

        # Ambil metadata dari form
        nama = request.form.get("nama") or user["nama"]
        instansi = request.form.get("instansi") or user["instansi"]
        desa = request.form.get("desa") or user["desa"]
        kecamatan = request.form.get("kecamatan") or user["kecamatan"]
        kabupaten = request.form.get("kabupaten") or user["kabupaten"]
        provinsi = request.form.get("provinsi") or user["provinsi"]
        lat = request.form.get("lat") or ""
        lon = request.form.get("lon") or ""

        watermark_text = f"""Manual submit:
{timestamp.strftime('%d %b %Y %H:%M:%S')}
{lat}, {lon}
{desa}
Kecamatan {kecamatan}
Kabupaten {kabupaten}
{provinsi}
Altitude:75.1msnm
Speed:1.8km/h
Status: {absen}
Instansi: {instansi}
Nama: {nama}
Index number: {index_number}"""

        # Simpan ke DB
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            INSERT INTO absensi (user_id, timestamp, foto_path, watermark_text)
            VALUES (?, ?, ?, ?)
        """, (user["id"], timestamp.strftime("%Y-%m-%d %H:%M:%S"), path, watermark_text))
        conn.commit()
        conn.close()

        return redirect(url_for("manual_absen"))

    # GET request
    # Default timestamp sekarang untuk input datetime-local
    now = datetime.now(ZoneInfo("Asia/Makassar")).strftime("%Y-%m-%dT%H:%M")
    return render_template("manual_absen.html", user=user, now=now)


@app.route("/export-absensi-bulanan", methods=["GET", "POST"])
def export_absensi_bulanan():
    if "user" not in session:
        return redirect(url_for("login"))

    user = session["user"]
    styles = getSampleStyleSheet()
    styleN = styles["Normal"]
    styleB = styles["Heading4"]
    styleB.fontSize = 10
    styleN.fontSize = 9
    styleN.leading = 12
    
    now = datetime.now(ZoneInfo("Asia/Makassar"))

    def make_pdf_image(img_bytes):
        if not img_bytes:
            return Paragraph("-", styleN)
        return RLImage(
            io.BytesIO(img_bytes),
            width=50,
            height=50
        )

    if request.method == "POST":
        bulan = int(request.form.get("bulan"))
        tahun = int(request.form.get("tahun"))

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        c.execute("""
            SELECT
                DATE(timestamp) AS tanggal,
                timestamp,
                foto_path,
                watermark_text
            FROM absensi
            WHERE user_id = ?
            AND strftime('%m', timestamp) = ?
            AND strftime('%Y', timestamp) = ?
            ORDER BY timestamp ASC
        """, (user["id"], f"{bulan:02d}", str(tahun)))

        absensi_rows = c.fetchall()

        conn.close()

        if not absensi_rows:
            return "Belum ada data absensi untuk bulan ini", 400

        # ==========================
        # GROUP DATA PER HARI
        # ==========================
        data_harian = defaultdict(lambda: {
            "absen": {
                "datang": {"waktu": "-", "koordinat": "-", "foto": None},
                "pulang": {"waktu": "-", "koordinat": "-", "foto": None},
            }
        })

        # =====================
        # PROSES ABSENSI
        # =====================
        for tanggal, timestamp, foto_path, watermark_text in absensi_rows:
            tanggal = extract_tanggal(timestamp)
            waktu = extract_waktu(timestamp)
            hari = data_harian[tanggal]

            foto_bytes = None
            if foto_path and os.path.exists(foto_path):
                try:
                    foto_bytes = compress_image_for_pdf(
                        foto_path,
                        max_size=(300, 300),
                        quality=45
                    ).getvalue()
                except Exception:
                    foto_bytes = None

            status = extract_status_absen(watermark_text)
            koordinat = extract_koordinat(watermark_text)
            if koordinat != "-":
                koordinat = koordinat.replace(",", ",\n")

            if "datang" in status:
                hari["absen"]["datang"] = {
                    "waktu": waktu,
                    "koordinat": koordinat,
                    "foto": foto_bytes
                }
            elif "pulang" in status:
                hari["absen"]["pulang"] = {
                    "waktu": waktu,
                    "koordinat": koordinat,
                    "foto": foto_bytes
                }

        # =====================
        # BANGUN URAIAN DAN HASIL
        # =====================
        for tanggal, data in data_harian.items():
            absen = data["absen"]
            dt = datetime.strptime(tanggal, "%Y-%m-%d")
            is_kamis = dt.weekday() == 3  # 0=Mon, 3=Thu

            uraian_base = """• Absen datang<br/>
            • Apel Pagi<br/>
            • Diseminasi lap.epuslus LTT<br/>
            • Diseminasi imformasi pertanian LCS<br/>
            • Diseminasi informasi penyuluhan pertanian di poktan."""
            hasil_base = """• Absen Pulang<br/>
            • Telah melakukan apel pagi<br/>
            • Telah melakukan pelaporan epusluh LTT<br/>
            • Telah melakukan pelaporan diseminasi LCS<br/>
            • Terlaksananya diseminasi informasi penyuluhan pertanian di poktan"""

            if is_kamis:
                uraian_base += f"<br/>• Diskusi rutin di {user.get('instansi','-')}"
                hasil_base += f"<br/>• Mengikuti diskusi rutin di {user.get('instansi','-')}"

            if absen["datang"]["waktu"] != "-":
                absen["datang"]["uraian"] = uraian_base
            else:
                absen["datang"]["uraian"] = "-"

            if absen["pulang"]["waktu"] != "-":
                absen["pulang"]["hasil"] = hasil_base
            else:
                absen["pulang"]["hasil"] = "-"

        # ==========================
        # PDF SETUP
        # ==========================
        buffer = io.BytesIO()
        page_width, page_height = landscape(legal)

        margin_ratio = 0.02
        left_margin = right_margin = page_width * margin_ratio
        table_width = page_width * (1 - 2 * margin_ratio)

        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(legal),
            leftMargin=left_margin,
            rightMargin=right_margin,
            topMargin=20,
            bottomMargin=20
        )

        elements = []

        # ==========================
        # HEADER
        # ==========================
        style_header_title = ParagraphStyle(
            "header_title",
            fontSize=16,
            alignment=TA_CENTER,
            leading=18
        )

        header_shift = page_width * 0.02
        style_header_sub = ParagraphStyle(
            "header_sub",
            fontSize=12,
            leftIndent=left_margin + header_shift
        )
        
        nama_bulan = NAMA_BULAN_ID.get(bulan, str(bulan))

        header_text = [
            Paragraph(f"ABSEN MANUAL PENYULUH PERTANIAN TAHUN {tahun}", style_header_title),
            Paragraph(f"<b>Bulan</b>: {nama_bulan}", style_header_sub),
            Paragraph(f"<b>Nama Penyuluh</b>: {user['nama']}", style_header_sub),
            Paragraph(f"<b>Wilayah Binaan</b>: {user['desa']}", style_header_sub),
            Paragraph(f"- Provinsi: {user['provinsi']}", style_header_sub),
            Paragraph(f"- Kabupaten: {user['kabupaten']}", style_header_sub),
            Paragraph(f"- Kecamatan: {user['kecamatan']}", style_header_sub),
            Paragraph(f"- BPP: {user.get('instansi','-')}", style_header_sub)
        ]

        for line in header_text:
            elements.append(line)

        elements.append(Spacer(1, 10))

        # ==========================
        # TABLE HEADER
        # ==========================
        table_data = [
            [
                "No", "Tanggal", "Nama",
                "Absen Datang", "", "", "",
                "Absen Pulang", "", "", ""
            ],
            [
                "", "", "",
                "Waktu", "Koordinat", "Uraian Kegiatan", "Foto",
                "Waktu", "Koordinat", "Hasil Kegiatan", "Foto"
            ]
        ]

        col_ratios = [
            0.03,  # No (diperkecil)
            0.08,  # Tanggal
            0.12,  # Nama

            0.045, # Datang - Waktu (diperkecil)
            0.09,  # Datang - Koordinat (ditambah)
            0.135, # Datang - Uraian (ditambah)
            0.07,  # Datang - Foto

            0.045, # Pulang - Waktu (diperkecil)
            0.09,  # Pulang - Koordinat (ditambah)
            0.135, # Pulang - Hasil (ditambah)
            0.07   # Pulang - Foto
        ]

        col_widths = [table_width * r for r in col_ratios]

        # ==========================
        # TABLE ROWS
        # ==========================
        row_no = 1

        for tanggal, data in sorted(data_harian.items()):

            absen = data["absen"]
            dt = datetime.strptime(tanggal, "%Y-%m-%d")
            nama_hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"][dt.weekday()]
            tanggal_display = f"{nama_hari}, {tanggal}"

            # === BARIS ABSENSI ===
            table_data.append([
                Paragraph(str(row_no), styleN),
                Paragraph(tanggal_display, styleN),
                Paragraph(user["nama"], styleN),

                Paragraph(absen["datang"]["waktu"], styleN),
                Paragraph(absen["datang"]["koordinat"], styleN),
                Paragraph(absen["datang"]["uraian"], styleN),
                make_pdf_image(absen["datang"]["foto"]),

                Paragraph(absen["pulang"]["waktu"], styleN),
                Paragraph(absen["pulang"]["koordinat"], styleN),
                Paragraph(absen["pulang"]["hasil"], styleN),
                make_pdf_image(absen["pulang"]["foto"]),
            ])

            row_no += 1

        t = Table(table_data, colWidths=col_widths, repeatRows=2)
        t.setStyle(TableStyle([
            # GRID & ALIGN
            ('GRID', (0,0), (-1,-1), 0.5, colors.black),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),

            ('BACKGROUND', (0,0), (-1,1), colors.lightgrey),

            ('SPAN', (0,0), (0,1)),
            ('SPAN', (1,0), (1,1)),
            ('SPAN', (2,0), (2,1)),
            ('SPAN', (3,0), (6,0)),
            ('SPAN', (7,0), (10,0)),
        ]))

        elements.append(t)

        # ==========================
        # TANDA TANGAN (FINAL ALIGN)
        # ==========================
        elements.append(Spacer(1, 20))

        # === TANGGAL (KANAN ATAS) ===
        bulan_id = {
            "January": "Januari", "February": "Februari", "March": "Maret",
            "April": "April", "May": "Mei", "June": "Juni",
            "July": "Juli", "August": "Agustus", "September": "September",
            "October": "Oktober", "November": "November", "December": "Desember"
        }

        tanggal_cetak = f"{user['kecamatan'].upper()}, {now.day} {bulan_id[now.strftime('%B')]} {now.year}"

        style_right = ParagraphStyle(
            "right",
            fontSize=10,
            alignment=TA_RIGHT,
            rightIndent=page_width * 0.10
        )

        elements.append(Paragraph(tanggal_cetak, style_right))
        elements.append(Spacer(1, 10))

        # === STYLE CENTER ===
        style_center = ParagraphStyle(
            "center",
            fontSize=10,
            alignment=TA_CENTER,
            leading=14
        )

        # === TABEL TANDA TANGAN ===
        ttd_table_data = [
            # MENGETAHUI (SPAN KOL 1 & 2)
            [
                Paragraph("<b>Mengetahui</b>", style_center),
                "",
                ""
            ],

            # JABATAN
            [
                Paragraph("KELSI Prov. Sulawesi Barat", style_center),
                Paragraph("KATIMKER Kab. Polewali Mandar", style_center),
                Paragraph("Penyuluh Pertanian", style_center),
            ],

            ["", "", ""],
            ["", "", ""],
            ["", "", ""],

            # NAMA
            [
                Paragraph("<b><u>SAFARUDDIN, SP</u></b>", style_center),
                Paragraph("<b><u>A. MUKMIN, SP</u></b>", style_center),
                Paragraph(f"<b><u>{user['nama'].upper()}</u></b>", style_center),
            ],

            # NIP
            [
                Paragraph("NIP. 197504292014021002", style_center),
                Paragraph("NIP. 197501022007011010", style_center),
                Paragraph(f"NIP. {user.get('nip','-')}", style_center),
            ],
        ]

        ttd_table = Table(
            ttd_table_data,
            colWidths=[table_width / 3] * 3
        )

        ttd_table.setStyle(TableStyle([
            ('SPAN', (0,0), (1,0)),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 6),
            ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ]))

        elements.append(ttd_table)

        doc.build(elements)
        buffer.seek(0)

        uid = uuid.uuid4().hex[:12]
        ts = datetime.now(ZoneInfo("Asia/Makassar")).strftime("%Y%m%d%H%M%S")
        filename = f"absensi_{user['nama']}_{tahun}_{bulan:02d}_{ts}_{uid}.pdf"
        return send_file(
            buffer,
            as_attachment=True,
            download_name=filename,
            mimetype="application/pdf"
        )

    return render_template("export_absensi_bulanan.html", now=now)


@app.route("/export-csv")
def export():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT u.nama, u.instansi, u.desa, u.kecamatan, u.kabupaten, u.provinsi,
               a.timestamp, a.foto_path
        FROM absensi a
        JOIN users u ON a.user_id = u.id
    """)
    rows = c.fetchall()
    conn.close()

    output = BytesIO()
    output.write(b"nama,instansi,desa,kecamatan,kabupaten,provinsi,timestamp,foto\n")

    for r in rows:
        output.write(",".join(map(str, r)).encode() + b"\n")

    output.seek(0)
    return send_file(output, mimetype="text/csv",
                     as_attachment=True, download_name="absensi.csv")


# =====================
# LCS ROUTES
# =====================
@app.route("/lcs", methods=["GET", "POST"])
def lcs_upload_page():
    if "user" not in session:
        return redirect(url_for("login"))

    user = session["user"]

    available_lcs = []
    submitted_lcs_ids = []

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT lcs_id FROM lcs_reports WHERE user_id=?", (user["id"],))
    submitted_lcs_ids = [row[0] for row in c.fetchall()]
    conn.close()

    if request.method == "POST":
        lcs_id = request.form.get("lcs_id")
        content_title = request.form.get("content_title")
        custom_date = request.form.get("custom_date")

        if "evidence_like" not in request.files or \
           "evidence_comment" not in request.files or \
           "evidence_share" not in request.files:
            return "Semua evidence (LIKE, COMMENT, SHARE) wajib diisi", 400

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT epusluh_username, epusluh_password FROM users WHERE id=?", (user["id"],))
        user_creds = c.fetchone()
        conn.close()

        epusluh_username = user_creds[0] if user_creds else None
        epusluh_password = user_creds[1] if user_creds else None

        token = lcs_login(epusluh_username, epusluh_password)
        if not token:
            return "Gagal login ke epusluh", 500

        if custom_date:
            timestamp = datetime.strptime(custom_date, "%Y-%m-%d").replace(hour=12, minute=0, second=0)
            timestamp = timestamp.replace(tzinfo=ZoneInfo("Asia/Makassar"))
        else:
            timestamp = datetime.now(ZoneInfo("Asia/Makassar"))

        like_file = request.files["evidence_like"]
        comment_file = request.files["evidence_comment"]
        share_file = request.files["evidence_share"]

        # Filename from real clock, not normalized custom_date, so multiple
        # uploads on the same date don't overwrite each other's evidence.
        stamp = datetime.now(ZoneInfo("Asia/Makassar")).strftime('%Y%m%d%H%M%S%f')
        like_filename = f"{stamp}_lcs_like_{user['id']}.jpg"
        comment_filename = f"{stamp}_lcs_comment_{user['id']}.jpg"
        share_filename = f"{stamp}_lcs_share_{user['id']}.jpg"

        like_path = os.path.join(UPLOAD_DIR, like_filename)
        comment_path = os.path.join(UPLOAD_DIR, comment_filename)
        share_path = os.path.join(UPLOAD_DIR, share_filename)

        like_file.save(like_path)
        comment_file.save(comment_path)
        share_file.save(share_path)

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT 1 FROM lcs_reports WHERE user_id=? AND lcs_id=?", (user["id"], lcs_id))
        already_reported = c.fetchone() is not None
        conn.close()

        if already_reported:
            # Retry of an already-reported content: re-render evidence, skip epusluh POST.
            status_code, response_text = 200, '{"status":true,"message":"Already reported; evidence refreshed locally"}'
        else:
            status_code, response_text = lcs_upload(token, lcs_id, like_path, comment_path, share_path)

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            INSERT OR REPLACE INTO lcs_reports 
            (user_id, lcs_id, content_title, timestamp, evidence_like_path, 
             evidence_comment_path, evidence_share_path, epusluh_response)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (user["id"], lcs_id, content_title, timestamp.strftime("%Y-%m-%d %H:%M:%S"),
              like_path, comment_path, share_path, response_text))
        conn.commit()
        conn.close()

        if status_code in (200, 201):
            return redirect(url_for("lcs_upload_page"))
        else:
            return f"Gagal upload ke epusluh (HTTP {status_code})", 500

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT lcs_id, content_title, timestamp, 
               evidence_like_path, evidence_comment_path, evidence_share_path
        FROM lcs_reports
        WHERE user_id = ?
        ORDER BY timestamp DESC
    """, (user["id"],))
    rows = c.fetchall()

    c.execute("""
        SELECT lcs_id, content_title, link, date
        FROM lcs_pending
        WHERE user_id = ? AND lcs_id NOT IN (SELECT lcs_id FROM lcs_reports WHERE user_id = ?)
        ORDER BY date ASC
    """, (user["id"], user["id"],))
    pending_rows = c.fetchall()
    conn.close()

    return render_template("lcs.html", rows=rows, pending_rows=pending_rows, submitted_lcs_ids=submitted_lcs_ids, available_lcs=len(pending_rows) > 0)

@app.route("/lcs/delete", methods=["POST"])
def lcs_delete():
    if "user" not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    user = session["user"]
    data = request.get_json()
    lcs_id = data.get("lcs_id")

    if not lcs_id:
        return jsonify({"success": False, "error": "LCS ID wajib diisi"}), 400

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Evidence files stay on disk — delete only removes the report row so the
    # content returns to pending for re-upload.
    c.execute("DELETE FROM lcs_reports WHERE user_id = ? AND lcs_id = ?", (user["id"], lcs_id))
    conn.commit()

    conn.close()

    return jsonify({"success": True, "message": "LCS dihapus dan kembali ke pending"})


@app.route("/lcs/import-pending", methods=["POST"])
def lcs_import_pending():
    if "user" not in session:
        return jsonify({"error": "unauthorized"}), 401

    user = session["user"]

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT epusluh_username, epusluh_password FROM users WHERE id=?", (user["id"],))
    user_creds = c.fetchone()
    conn.close()

    epusluh_username = user_creds[0] if user_creds else None
    epusluh_password = user_creds[1] if user_creds else None

    token = lcs_login(epusluh_username, epusluh_password)
    if not token:
        return jsonify({"error": "Gagal login ke epusluh"}), 500

    try:
        resp = requests.get(
            f"{LCS_API_BASE}/lcs?url=%2Flcs&page=1&per_page=50",
            headers={"authorization": f"Bearer {token}"},
            timeout=30
        )
        data = resp.json()

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        for item in data.get("data", []):
            lcs_id = item.get("id")
            c.execute("""
                INSERT OR REPLACE INTO lcs_pending
                (lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (lcs_id, item.get("title", ""), item.get("link", ""),
                  norm_lcs_date(item.get("date", "")), item.get("instruction", ""),
                  item.get("type", ""), item.get("viewer_count", 0), user["id"]))

        conn.commit()
        conn.close()

        return jsonify({"success": True, "message": f"Diimport {len(data.get('data', []))} data"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/lcs/import-manual", methods=["POST"])
def lcs_import_manual():
    """Import manual JSON data"""
    if "user" not in session:
        return jsonify({"error": "unauthorized"}), 401

    user = session["user"]
    data = request.json.get("data", [])
    if not data:
        return jsonify({"error": "Data kosong"}), 400

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    imported = 0
    for item in data:
        # Support both direct format and nested "data" format
        lcs_data = item.get("data", item)
        lcs_id = lcs_data.get("id")

        if lcs_id:
            date_str = norm_lcs_date(lcs_data.get("date", ""))

            c.execute("""
                INSERT OR REPLACE INTO lcs_pending
                (lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (lcs_id, lcs_data.get("title", ""), lcs_data.get("link", ""),
                  date_str, lcs_data.get("instruction", ""),
                  lcs_data.get("type", ""), lcs_data.get("viewer_count", 0), user["id"]))
            imported += 1

    conn.commit()
    conn.close()

    return jsonify({"success": True, "message": f"Diimport {imported} data"})


@app.route("/lcs/get-pending")
def lcs_get_pending():
    if "user" not in session:
        return jsonify({"error": "unauthorized"}), 401

    user = session["user"]

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT lcs_id FROM lcs_reports WHERE user_id=?", (user["id"],))
    submitted_ids = [row[0] for row in c.fetchall()]

    c.execute("""
        SELECT lcs_id, content_title, link, date, instruction, media_type, viewer_count
        FROM lcs_pending
        WHERE user_id = ? OR (user_id IS NULL AND lcs_id NOT IN (SELECT lcs_id FROM lcs_reports WHERE user_id = ?))
        ORDER BY date ASC
    """, (user["id"], user["id"]))
    all_pending = c.fetchall()
    conn.close()

    pending = []
    for row in all_pending:
        lcs_id = row[0]
        if lcs_id not in submitted_ids:
            pending.append({
                "id": row[0],
                "title": row[1],
                "link": row[2],
                "date": row[3],
                "instruction": row[4],
                "media_type": row[5],
                "viewer_count": row[6]
            })

    return jsonify(pending)


@app.route("/lcs/download-report", methods=["GET", "POST"])
def lcs_download_report():
    if "user" not in session:
        return redirect(url_for("login"))

    user = session["user"]
    now = datetime.now(ZoneInfo("Asia/Makassar"))

    if request.method == "POST":
        bulan = int(request.form.get("bulan"))
        tahun = int(request.form.get("tahun"))

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        
        c.execute("""
            SELECT lcs_id, content_title, timestamp,
                   evidence_like_path, evidence_comment_path, evidence_share_path
            FROM lcs_reports
            WHERE user_id = ?
            AND strftime('%m', timestamp) = ?
            AND strftime('%Y', timestamp) = ?
            ORDER BY timestamp ASC
        """, (user["id"], f"{bulan:02d}", str(tahun)))
        rows = c.fetchall()
        
        c.execute("SELECT nip FROM users WHERE id=?", (user["id"],))
        user_nip = c.fetchone()[0] or "-"
        conn.close()

        if not rows:
            return "Belum ada data LCS untuk bulan ini", 400

        buffer = io.BytesIO()
        from reportlab.lib.pagesizes import A4
        page_width, page_height = A4
        margin = page_width * 0.05
        doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=25, bottomMargin=25, leftMargin=margin, rightMargin=margin)

        elements = []

        style_title = ParagraphStyle("title", fontSize=12, alignment=TA_CENTER, leading=14, fontName="Helvetica-Bold")
        style_subtitle = ParagraphStyle("subtitle", fontSize=11, alignment=TA_CENTER, leading=12)
        style_info = ParagraphStyle("info", fontSize=10, leading=12)
        style_info_right = ParagraphStyle("info_right", fontSize=10, alignment=TA_RIGHT, leading=12)
        style_center = ParagraphStyle("center", fontSize=9, alignment=TA_CENTER, leading=10)
        style_center_bold = ParagraphStyle("center_bold", fontSize=9, alignment=TA_CENTER, leading=10, fontName="Helvetica-Bold")
        style_cell = ParagraphStyle("cell", fontSize=9, leading=10)
        style_cell_wrap = ParagraphStyle("cell_wrap", fontSize=8, leading=10)
        style_th = ParagraphStyle("th", fontSize=9, fontName="Helvetica-Bold", leading=10)

        nama_bulan = NAMA_BULAN_ID.get(bulan, str(bulan))

        elements.append(Paragraph(f"LAPORAN PENDERASAN INFORMASI DAN PEMBANGUNAN PERTANIAN<br/>PENYULUH PERTANIAN TAHUN {tahun}", style_title))
        elements.append(Spacer(1, 3))
        elements.append(Spacer(1, 10))

        info_data = [
            [Paragraph("<b>PERIODE</b>", style_info), Paragraph(":", style_info), Paragraph(f"BULAN {nama_bulan.upper()}", style_info)],
            [Paragraph("<b>Nama Penyuluh</b>", style_info), Paragraph(":", style_info), Paragraph(f"{user.get('nama', '-').upper()}", style_info)],
            [Paragraph("<b>NIP</b>", style_info), Paragraph(":", style_info), Paragraph(f"{user_nip}", style_info)],
            [Paragraph("<b>Wilayah Kerja</b>", style_info), Paragraph(":", style_info), Paragraph(f"Desa {user.get('desa', '-')}", style_info)],
            [Paragraph("<b>Provinsi</b>", style_info), Paragraph(":", style_info), Paragraph(f"{user.get('provinsi', '-')}", style_info)],
            [Paragraph("<b>Kabupaten</b>", style_info), Paragraph(":", style_info), Paragraph(f"{user.get('kabupaten', '-')}", style_info)],
            [Paragraph("<b>Kecamatan</b>", style_info), Paragraph(":", style_info), Paragraph(f"{user.get('kecamatan', '-')}", style_info)],
            [Paragraph("<b>BPP</b>", style_info), Paragraph(":", style_info), Paragraph(f"{user.get('instansi', '-')}", style_info)],
        ]

        info_table = Table(info_data, colWidths=[90, 15, doc.width - 125])
        info_table.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'LEFT'),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('FONTSIZE', (0,0), (-1,-1), 10),
            ('TOPPADDING', (0,0), (-1,-1), 2),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ]))

        elements.append(info_table)
        elements.append(Spacer(1, 15))

        table_data = [
            [Paragraph("No", style_th), Paragraph("Judul Kontent", style_th), Paragraph("Tanggal", style_th), Paragraph("LIKE", style_th), Paragraph("COMMENT", style_th), Paragraph("SHARE", style_th)]
        ]

        for i, row in enumerate(rows, 1):
            lcs_id, content_title, timestamp, like_path, comment_path, share_path = row
            like_img = make_pdf_image(like_path) if like_path and os.path.exists(like_path) else Paragraph("-", style_cell)
            comment_img = make_pdf_image(comment_path) if comment_path and os.path.exists(comment_path) else Paragraph("-", style_cell)
            share_img = make_pdf_image(share_path) if share_path and os.path.exists(share_path) else Paragraph("-", style_cell)

            title_cell = Paragraph(content_title or "-", style_cell_wrap)

            table_data.append([
                str(i),
                title_cell,
                timestamp.split(" ")[0],
                like_img,
                comment_img,
                share_img
            ])

        col_widths = [0.05, 0.32, 0.10, 0.17, 0.17, 0.17]
        table = Table(table_data, colWidths=[doc.width * w for w in col_widths])
        table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 0.5, colors.black),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BACKGROUND', (0,0), (-1,0), colors.Color(0.85, 0.85, 0.85)),
            ('FONTSIZE', (0,0), (-1,-1), 9),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ]))

        elements.append(table)
        elements.append(Spacer(1, 20))

        tgl_cetak = now.strftime("%d %B %Y")
        elements.append(Paragraph(f"{user.get('kabupaten', '-').title()}, {tgl_cetak}", style_info_right))
        elements.append(Spacer(1, 20))

        ttd_table_data = [
            [Paragraph("<b>Mengetahui</b>", style_center), "", ""],
            [Paragraph("KELSI Prov. Sulawesi Barat", style_center), Paragraph("KATIMKER Kab. Polewali Mandar", style_center), Paragraph("Penyuluh Pertanian", style_center)],
            ["", "", ""],
            ["", "", ""],
            ["", "", ""],
            [Paragraph("<b><u>SAFARUDDIN, SP</u></b>", style_center), Paragraph("<b><u>A. MUKMIN, SP</u></b>", style_center), Paragraph(f"<b><u>{user.get('nama', '-').upper()}</u></b>", style_center)],
            [Paragraph("NIP. 197504292014021002", style_center), Paragraph("NIP. 197501022007011010", style_center), Paragraph(f"NIP. {user_nip}", style_center)],
        ]

        ttd_table = Table(ttd_table_data, colWidths=[doc.width/3, doc.width/3, doc.width/3])
        ttd_table.setStyle(TableStyle([
            ('SPAN', (0,0), (2,0)),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('FONTSIZE', (0,0), (-1,-1), 9),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ]))

        elements.append(ttd_table)
        doc.build(elements)
        buffer.seek(0)

        uid = uuid.uuid4().hex[:12]
        filename = f"lcs_report_{user['nama']}_{tahun}_{bulan:02d}_{uid}.pdf"
        return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")

    return render_template("lcs_download.html", now=now)


@app.route("/lcs/download-excel", methods=["GET", "POST"])
def lcs_download_excel():
    if "user" not in session:
        return redirect(url_for("login"))

    user = session["user"]
    now = datetime.now(ZoneInfo("Asia/Makassar"))

    if request.method == "POST":
        bulan = int(request.form.get("bulan"))
        tahun = int(request.form.get("tahun"))

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            SELECT lcs_id, content_title, timestamp,
                   evidence_like_path, evidence_comment_path, evidence_share_path
            FROM lcs_reports
            WHERE user_id = ?
            AND strftime('%m', timestamp) = ?
            AND strftime('%Y', timestamp) = ?
            ORDER BY timestamp ASC
        """, (user["id"], f"{bulan:02d}", str(tahun)))
        rows = c.fetchall()

        c.execute("SELECT nip FROM users WHERE id=?", (user["id"],))
        user_nip = c.fetchone()[0] or "-"
        conn.close()

        if not rows:
            return "Belum ada data LCS untuk bulan ini", 400

        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
        from openpyxl.drawing.image import Image as XLImage

        wb = Workbook()
        ws = wb.active
        ws.title = "Laporan LCS"

        bold_font = Font(bold=True)
        center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
        left_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell_font = Font(size=10)
        header_fill = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )

        col_letters = ["A", "B", "C", "D", "E", "F"]

        nama_bulan = NAMA_BULAN_ID.get(bulan, str(bulan))
        r = 1

        # Title rows
        ws.merge_cells(f"A{r}:F{r}")
        ws[f"A{r}"] = "LAPORAN PENDERASAN INFORMASI DAN PEMBANGUNAN PERTANIAN"
        ws[f"A{r}"].font = Font(bold=True, size=14)
        ws[f"A{r}"].alignment = center_align
        r += 1
        ws.merge_cells(f"A{r}:F{r}")
        ws[f"A{r}"] = f"PENYULUH PERTANIAN TAHUN {tahun}"
        ws[f"A{r}"].font = Font(bold=True, size=12)
        ws[f"A{r}"].alignment = center_align
        r += 2  # blank row

        # Info block
        info_rows = [
            ("PERIODE", f"BULAN {nama_bulan.upper()}"),
            ("Nama Penyuluh", user.get("nama", "-").upper()),
            ("NIP", user_nip),
            ("Wilayah Kerja", f"Desa {user.get('desa', '-')}"),
            ("Provinsi", user.get("provinsi", "-")),
            ("Kabupaten", user.get("kabupaten", "-")),
            ("Kecamatan", user.get("kecamatan", "-")),
            ("BPP", user.get("instansi", "-")),
        ]
        for label, value in info_rows:
            ws[f"A{r}"] = label
            ws[f"A{r}"].font = bold_font
            ws[f"B{r}"] = ":"
            ws[f"C{r}"] = value
            ws.merge_cells(f"C{r}:F{r}")
            for c in ["A", "B", "C"]:
                ws[f"{c}{r}"].alignment = left_align
            r += 1

        r += 1  # blank row

        # Table header
        headers = ["No", "Judul Kontent", "Tanggal", "LIKE", "COMMENT", "SHARE"]
        for i, h in enumerate(headers, 1):
            cell = ws[f"{col_letters[i-1]}{r}"]
            cell.value = h
            cell.font = bold_font
            cell.alignment = center_align
            cell.fill = header_fill
            cell.border = thin_border

        header_row = r
        r += 1

        # Data rows
        excel_row_start = r
        for row_idx, row in enumerate(rows, 1):
            lcs_id, content_title, timestamp, like_path, comment_path, share_path = row

            ws[f"A{r}"] = row_idx
            ws[f"A{r}"].alignment = center_align
            ws[f"A{r}"].border = thin_border

            ws[f"B{r}"] = content_title or "-"
            ws[f"B{r}"].alignment = left_align
            ws[f"B{r}"].border = thin_border

            ws[f"C{r}"] = timestamp.split(" ")[0] if timestamp else "-"
            ws[f"C{r}"].alignment = center_align
            ws[f"C{r}"].border = thin_border

            # Embed photos for LIKE, COMMENT, SHARE
            for col_offset, col_letter, path in [
                (0, "D", like_path),
                (1, "E", comment_path),
                (2, "F", share_path),
            ]:
                cell = ws[f"{col_letter}{r}"]
                cell.border = thin_border
                cell.alignment = center_align

                if path and os.path.exists(path):
                    try:
                        # Match PDF: thumbnail at 400px, display at fixed 107×107 box (= 80pt)
                        img = PILImage.open(path)
                        if img.mode in ('RGBA', 'P'):
                            img = img.convert('RGB')
                        img.thumbnail((400, 400))
                        buf = BytesIO()
                        img.save(buf, format="PNG")
                        buf.seek(0)
                        xl_img = XLImage(buf)
                        xl_img.width = 120
                        xl_img.height = 120
                        # Build anchor with centering offsets
                        from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor, AnchorMarker
                        from openpyxl.drawing.xdr import XDRPositiveSize2D
                        col_idx = ord(col_letter) - ord('A')
                        row_idx = r - 1
                        anchor = OneCellAnchor()
                        anchor._from = AnchorMarker(col=col_idx, colOff=95000, row=row_idx, rowOff=95000)
                        anchor.ext = XDRPositiveSize2D(
                            cx=int(xl_img.width * 9525),
                            cy=int(xl_img.height * 9525)
                        )
                        xl_img.anchor = anchor
                        ws._images.append(xl_img)
                        cell.value = ""  # hide text behind image
                    except Exception:
                        cell.value = os.path.basename(path)
                else:
                    cell.value = os.path.basename(path) if path else "-"

            ws.row_dimensions[r].height = 105
            r += 1

        excel_row_end = r - 1

        # Apply borders to data range
        for row_idx_d in range(excel_row_start, excel_row_end + 1):
            for col_l in col_letters:
                ws[f"{col_l}{row_idx_d}"].font = cell_font

        # Set column widths
        col_widths = [6, 50, 14, 20, 20, 20]
        for i, w in enumerate(col_widths, 1):
            ws.column_dimensions[col_letters[i-1]].width = w

        r += 1  # blank row

        # Printed date (before signature, matches PDF layout)
        tgl_cetak = now.strftime("%d %B %Y")
        ws.merge_cells(f"D{r}:F{r}")
        ws[f"D{r}"] = f"{user.get('kabupaten', '-').title()}, {tgl_cetak}"
        ws[f"D{r}"].alignment = Alignment(horizontal="right", vertical="center")
        r += 2

        # Signature block
        sig_start = r
        ws.merge_cells(f"A{r}:C{r}")
        ws[f"A{r}"] = "Mengetahui"
        ws[f"A{r}"].font = bold_font
        ws[f"A{r}"].alignment = center_align
        r += 1

        sig_titles = [
            ("KELSI Prov. Sulawesi Barat", "KATIMKER Kab. Polewali Mandar", "Penyuluh Pertanian"),
        ]
        for title_row in sig_titles:
            for col_i, val in enumerate(title_row):
                cell = ws[f"{col_letters[col_i]}{r}"]
                cell.value = val
                cell.alignment = center_align
            ws.merge_cells(f"D{r}:F{r}")
            r += 1

        r += 3  # space for signatures

        sig_names = [
            ("SAFARUDDIN, SP", "A. MUKMIN, SP", user.get("nama", "-").upper()),
        ]
        for name_row in sig_names:
            for col_i, val in enumerate(name_row):
                cell = ws[f"{col_letters[col_i]}{r}"]
                cell.value = val
                cell.font = Font(bold=True, underline="single")
                cell.alignment = center_align
            ws.merge_cells(f"D{r}:F{r}")
            r += 1

        sig_nips = [
            ("NIP. 197504292014021002", "NIP. 197501022007011010", f"NIP. {user_nip}"),
        ]
        for nip_row in sig_nips:
            for col_i, val in enumerate(nip_row):
                cell = ws[f"{col_letters[col_i]}{r}"]
                cell.value = val
                cell.alignment = center_align
            ws.merge_cells(f"D{r}:F{r}")
            r += 1

        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        uid = uuid.uuid4().hex[:12]
        filename = f"lcs_report_{user['nama']}_{tahun}_{bulan:02d}_{uid}.xlsx"
        return send_file(
            buffer,
            as_attachment=True,
            download_name=filename,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    return render_template("lcs_download.html", now=now)


def make_pdf_image(img_path):
    if not img_path or not os.path.exists(img_path):
        return Paragraph("-", getSampleStyleSheet()["Normal"])
    try:
        img_buffer = compress_image_for_pdf(img_path, max_size=(400, 400), quality=60)
        return RLImage(img_buffer, width=80, height=80)
    except:
        return Paragraph("-", getSampleStyleSheet()["Normal"])


@app.route("/cron/fetch-lcs")
def cron_fetch_lcs():
    """Cron job endpoint to fetch pending LCS for all users with Epusluh credentials"""
    # Verify cron secret
    secret = request.args.get("secret")
    if not CRON_SECRET:
        return jsonify({"success": False, "error": "CRON_SECRET not configured"}), 500
    if secret != CRON_SECRET:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Get all users with Epusluh credentials
    c.execute("SELECT id, nama, epusluh_username, epusluh_password FROM users WHERE epusluh_username != '' AND epusluh_password != ''")
    users = c.fetchall()

    results = []
    for user_id, nama, username, password in users:
        if not username or not password:
            continue

        token = lcs_login(username, password)
        if not token:
            results.append({"user": nama, "success": False, "message": "Login failed"})
            continue

        try:
            resp = requests.get(
                f"{LCS_API_BASE}/lcs?url=%2Flcs&page=1&per_page=50",
                headers={"authorization": f"Bearer {token}"},
                timeout=30
            )
            data = resp.json()

            imported = 0
            for item in data.get("data", []):
                if item.get("reports_count") == 0:
                    lcs_id = item.get("id")
                    c.execute("""
                        INSERT OR REPLACE INTO lcs_pending
                        (lcs_id, content_title, link, date, instruction, media_type, viewer_count, user_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (lcs_id, item.get("title", ""), item.get("link", ""),
                          norm_lcs_date(item.get("date", "")), item.get("instruction", ""),
                          item.get("type", ""), item.get("viewer_count", 0), user_id))
                    imported += 1

            conn.commit()
            results.append({"user": nama, "success": True, "imported": imported})

        except Exception as e:
            results.append({"user": nama, "success": False, "message": str(e)})

    conn.close()

    return jsonify({"success": True, "results": results})


if __name__ == "__main__":
    # init_db() already called on module import
    app.run(host='0.0.0.0', port=5151, debug=True)
