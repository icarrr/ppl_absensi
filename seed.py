import secrets
import sqlite3
from werkzeug.security import check_password_hash, generate_password_hash

# Passwords are NOT stored here: each seeded user gets a random one,
# printed once to the console at seed time. See seed_default_users().
SEED_USERS = [
    {
        "username": "afriani",
        "nama": "Afriani SP",
        "nip": "23131231313131231",
        "instansi": "BPP Mapilli",
        "desa": "Ugibaru",
        "kecamatan": "Mapilli",
        "kabupaten": "Polewali Mandar",
        "provinsi": "Sulawesi Barat",
        "role": "user",
    },
    {
        "username": "icar",
        "nama": "Faizar Septiawan",
        "nip": "4234213123143243",
        "instansi": "BPP Sambalu",
        "desa": "Samoneng",
        "kecamatan": "Somba",
        "kabupaten": "Venezuela",
        "provinsi": "Sleman",
        "role": "admin",
    },
]


def _is_hashed(password):
    return password.startswith("pbkdf2:sha256:") or password.startswith("scrypt:")


def seed_default_users(db_path):
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users")
    count = c.fetchone()[0]

    if count == 0:
        for u in SEED_USERS:
            password = secrets.token_urlsafe(12)
            c.execute(
                """INSERT INTO users
                   (username, password, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (u["username"], generate_password_hash(password),
                 u["nama"], u["nip"], u["instansi"], u["desa"],
                 u["kecamatan"], u["kabupaten"], u["provinsi"], u["role"]),
            )
            print(f"Seeded user '{u['username']}' password: {password}")
        conn.commit()
        print(f"Seeded {len(SEED_USERS)} default users")
    else:
        c.execute("SELECT id, password FROM users")
        for uid, pw in c.fetchall():
            if not _is_hashed(pw):
                hashed = generate_password_hash(pw)
                c.execute("UPDATE users SET password=? WHERE id=?", (hashed, uid))
                print(f"Migrated user {uid} to hashed password")
        conn.commit()

    conn.close()
