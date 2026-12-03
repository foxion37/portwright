-- Anonymous find_lesson on the public Hub (CR 2026-12-03).
-- One row per salted-hash caller key per day holds two counters. No IP, token or text is stored.
CREATE TABLE anon_usage (
  key_hash TEXT NOT NULL CHECK(length(key_hash) = 64 AND key_hash NOT GLOB '*[^0-9a-f]*'),
  day INTEGER NOT NULL,
  finds INTEGER NOT NULL DEFAULT 0 CHECK(finds >= 0),
  refusals INTEGER NOT NULL DEFAULT 0 CHECK(refusals >= 0),
  PRIMARY KEY (key_hash, day)
) WITHOUT ROWID;
ALTER TABLE find_stats ADD COLUMN anon_finds INTEGER NOT NULL DEFAULT 0;
