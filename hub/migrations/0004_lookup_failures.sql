-- Daily count of submit-time duplicate lookups that failed and were skipped (numbers only, no text).
ALTER TABLE find_stats ADD COLUMN lookup_failures INTEGER NOT NULL DEFAULT 0;
