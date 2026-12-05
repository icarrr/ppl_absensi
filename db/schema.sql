-- Idempotent. Run with: npm run db:migrate
-- timestamp columns hold Asia/Makassar (WITA) wall time, no zone, same as the old SQLite TEXT values.
CREATE TABLE IF NOT EXISTS users (
  id serial PRIMARY KEY,
  username text UNIQUE NOT NULL,
  password text NOT NULL,
  nama text, nip text, instansi text, desa text, kecamatan text, kabupaten text, provinsi text,
  role text NOT NULL DEFAULT 'user',
  epusluh_username text,
  epusluh_password text
);

CREATE TABLE IF NOT EXISTS absensi (
  id serial PRIMARY KEY,
  user_id integer,
  timestamp timestamp,
  foto_path text,
  watermark_text text
);
CREATE INDEX IF NOT EXISTS idx_absensi_user_ts ON absensi(user_id, timestamp);

CREATE TABLE IF NOT EXISTS kegiatan (
  id serial PRIMARY KEY,
  user_id integer,
  timestamp timestamp,
  foto_path text,
  uraian text,
  hasil text
);
CREATE INDEX IF NOT EXISTS idx_kegiatan_user_ts ON kegiatan(user_id, timestamp);

CREATE TABLE IF NOT EXISTS lcs_reports (
  id serial PRIMARY KEY,
  user_id integer,
  lcs_id text,
  content_title text,
  timestamp timestamp,
  evidence_like_path text,
  evidence_comment_path text,
  evidence_share_path text,
  epusluh_response text,
  UNIQUE (user_id, lcs_id)
);

CREATE TABLE IF NOT EXISTS lcs_pending (
  id serial PRIMARY KEY,
  lcs_id text,
  content_title text,
  link text,
  date text,
  instruction text,
  media_type text,
  viewer_count integer,
  user_id integer,
  UNIQUE (lcs_id, user_id)
);
