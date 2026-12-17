-- Run ONCE on a database created by an earlier phase (create_all never alters existing tables).
-- Fresh databases do not need this. Safe to re-run.
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified boolean NOT NULL DEFAULT false;
UPDATE users SET email_verified = true WHERE email_verified = false AND password_hash IS NULL;  -- OAuth-created accounts
CREATE UNIQUE INDEX IF NOT EXISTS uq_jobs_one_active ON jobs (user_id, kind)
  WHERE status IN ('queued','running') AND kind <> 'video';
-- the videos table is created automatically if missing; if you already ran Phase 3, add the new columns:
ALTER TABLE videos ADD COLUMN IF NOT EXISTS meta json;
ALTER TABLE videos ADD COLUMN IF NOT EXISTS seo json;
ALTER TABLE videos ADD COLUMN IF NOT EXISTS thumbnails json;
ALTER TABLE videos ADD COLUMN IF NOT EXISTS youtube json;
ALTER TABLE videos ADD COLUMN IF NOT EXISTS ig json;
UPDATE videos SET meta = '{}'::json WHERE meta IS NULL;
UPDATE videos SET thumbnails = '[]'::json WHERE thumbnails IS NULL;
