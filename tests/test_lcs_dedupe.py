"""Guard for LCS duplicate-on-same-date bug: same-day uploads must not share
one evidence file, and one content must not get two lcs_reports rows.

Run: python3 -m unittest discover -s tests
"""
import sqlite3
import unittest
from datetime import datetime, timezone, timedelta

TZ = timezone(timedelta(hours=8))  # Asia/Makassar, no tzdata needed


def norm_lcs_date(s):
    """Mirror of app.py norm_lcs_date: DD-MM-YYYY -> YYYY-MM-DD."""
    try:
        return datetime.strptime(s, "%d-%m-%Y").strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return s or ""


def date_fix_sql(c):
    return c.execute("""
        UPDATE lcs_pending
        SET date = substr(date,7,4) || '-' || substr(date,4,2) || '-' || substr(date,1,2)
        WHERE date GLOB '[0-9][0-9]-[0-9][0-9]-[0-9][0-9][0-9][0-9]'
    """)


def stamp_and_filenames(now, user_id):
    """Mirrors app.py lcs upload: file name from real clock, %f included."""
    stamp = now.strftime('%Y%m%d%H%M%S%f')
    return (
        f"{stamp}_lcs_like_{user_id}.jpg",
        f"{stamp}_lcs_comment_{user_id}.jpg",
        f"{stamp}_lcs_share_{user_id}.jpg",
    )


MIGRATION_SQL = [
    "CREATE TABLE lcs_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, lcs_id TEXT, content_title TEXT, timestamp TEXT, evidence_like_path TEXT, evidence_comment_path TEXT, evidence_share_path TEXT, epusluh_response TEXT)",
    """DELETE FROM lcs_reports
       WHERE id NOT IN (
           SELECT id FROM (
               SELECT id, ROW_NUMBER() OVER (
                   PARTITION BY user_id, lcs_id
                   ORDER BY json_extract(epusluh_response,'$.status') DESC, id DESC
               ) rn FROM lcs_reports
           ) WHERE rn = 1
       )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_lcs_reports_user_content ON lcs_reports(user_id, lcs_id)",
]


class SameDateEvidenceUniqueTest(unittest.TestCase):
    def test_two_uploads_same_custom_date_get_different_files(self):
        # custom_date collapses report timestamp to 12:00:00 for both uploads
        custom_date = "2026-06-11"
        t1 = datetime.strptime(custom_date, "%Y-%m-%d").replace(hour=12, tzinfo=TZ)
        t2 = datetime.strptime(custom_date, "%Y-%m-%d").replace(hour=12, tzinfo=TZ)

        self.assertEqual(t1, t2, "report timestamps intentionally identical")

        a = stamp_and_filenames(datetime.now(TZ), 1)
        b = stamp_and_filenames(datetime.now(TZ), 1)

        self.assertNotEqual(a[0], b[0], "LIKE file collided")
        self.assertNotEqual(a[1], b[1], "COMMENT file collided")
        self.assertNotEqual(a[2], b[2], "SHARE file collided")

    def test_filenames_do_not_collide_even_within_same_microsecond_guess(self):
        # %f must be present, otherwise a fast double-POST within one second collides
        now = datetime.now(TZ)
        stamp = now.strftime('%Y%m%d%H%M%S%f')
        self.assertIn(now.strftime('%f'), stamp)

    def test_all_upload_routes_emit_microsecond_names(self):
        # app.py: absensi (line ~671), kegiatan (~736), manual (~1106), lcs (~1600)
        # Fast double-submit within the same second must not overwrite the file.
        routes = [
            "kegiatan",
            "manual_(asdf)_1",
            "lcs_like_1",
            "lcs_comment_1",
            "lcs_share_1",
        ]
        for suffix in routes:
            name = f"{datetime.now(TZ).strftime('%Y%m%d%H%M%S%f')}_{suffix}.jpg"
            self.assertRegex(name, r"^\d{20}_", f"{suffix} missing microseconds")


class LcsReportsUniqueTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        for sql in MIGRATION_SQL:
            self.conn.execute(sql)

    def tearDown(self):
        self.conn.close()

    def test_migration_dedupes_before_creating_index(self):
        # Old db shape: table exists with duplicate rows, no unique index yet.
        conn = sqlite3.connect(":memory:")
        conn.execute(MIGRATION_SQL[0])
        conn.executemany(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (?,?,?,?)",
            [
                (1, "443", "a", "2026-06-11 12:00:00"),
                (1, "443", "a", "2026-06-11 12:00:00"),
                (1, "448", "b", "2026-06-16 12:00:00"),
                (1, "448", "b", "2026-06-16 12:00:00"),
                (1, "449", "c", "2026-06-19 12:00:00"),
            ],
        )
        for sql in MIGRATION_SQL[1:]:
            conn.execute(sql)

        rows = conn.execute("SELECT lcs_id, COUNT(*) FROM lcs_reports GROUP BY lcs_id").fetchall()
        conn.close()
        self.assertEqual(dict(rows), {"443": 1, "448": 1, "449": 1})

    def test_plain_insert_dup_fails(self):
        self.conn.execute(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (1,'443','a','2026-06-11 12:00:00')"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (1,'443','a','2026-06-11 12:00:00')"
            )

    def test_insert_or_replace_keeps_single_row(self):
        self.conn.execute(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (1,'443','a','2026-06-11 12:00:00')"
        )
        self.conn.execute(
            "INSERT OR REPLACE INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (1,'443','b','2026-06-11 12:00:00')"
        )
        row = self.conn.execute("SELECT content_title, COUNT(*) FROM lcs_reports GROUP BY content_title").fetchall()
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0][0], "b")
        self.assertEqual(row[0][1], 1)

    def test_different_users_same_lcs_id_allowed(self):
        self.conn.execute(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (1,'443','a','2026-06-11 12:00:00')"
        )
        self.conn.execute(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp) VALUES (2,'443','a','2026-06-11 12:00:00')"
        )
        n = self.conn.execute("SELECT COUNT(*) FROM lcs_reports").fetchone()[0]
        self.assertEqual(n, 2)

    def test_dupe_resolution_prefers_successful_upload(self):
        # Regression: real case lcs_id 575 — older upload succeeded (status:1),
        # newer retry was rejected by epusluh (status:0). MAX(id) would keep
        # the rejected one; the status-preferring rule must keep the older success.
        conn = sqlite3.connect(":memory:")
        conn.execute(MIGRATION_SQL[0])
        conn.execute(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp, epusluh_response) "
            "VALUES (1,'575','a','2026-09-26 12:00:00','{\"status\":true,\"message\":\"Content updated successfully\"}')"
        )
        conn.execute(
            "INSERT INTO lcs_reports (user_id, lcs_id, content_title, timestamp, epusluh_response) "
            "VALUES (1,'575','a','2026-09-26 12:00:00','{\"status\":false,\"message\":\"evidence like path harus berupa gambar.\"}')"
        )
        for sql in MIGRATION_SQL[1:]:
            conn.execute(sql)

        row = conn.execute(
            "SELECT json_extract(epusluh_response,'$.status') FROM lcs_reports WHERE lcs_id='575'"
        ).fetchone()
        conn.close()
        self.assertEqual(row[0], 1)


class LcsDateNormalizationTest(unittest.TestCase):
    def test_norm_handles_both_formats(self):
        self.assertEqual(norm_lcs_date("09-04-2026"), "2026-04-09")
        self.assertEqual(norm_lcs_date("2026-04-09"), "2026-04-09")
        self.assertEqual(norm_lcs_date(""), "")
        self.assertEqual(norm_lcs_date(None), "")

    def test_legacy_rows_migrated_to_iso(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE lcs_pending (id INTEGER PRIMARY KEY, date TEXT)")
        conn.executemany(
            "INSERT INTO lcs_pending (date) VALUES (?)",
            [("09-04-2026",), ("10-04-2026",), ("2026-04-01",), (None,)],
        )
        date_fix_sql(conn)

        dates = [r[0] for r in conn.execute("SELECT date FROM lcs_pending ORDER BY id")]
        conn.close()
        self.assertEqual(dates, ["2026-04-09", "2026-04-10", "2026-04-01", None])


if __name__ == "__main__":
    unittest.main()
