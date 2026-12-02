-- find_lesson (CR 2026-12-02, revision 4).
-- Two counter tables hold numbers only (no text, no ids beyond the token hash the refusal limit needs),
-- and the two submit fields the commons pipeline and the Operator review read later.
CREATE TABLE find_refusals (
  token_hash TEXT NOT NULL CHECK(length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
  day INTEGER NOT NULL,
  count INTEGER NOT NULL CHECK(count >= 0),
  PRIMARY KEY (token_hash, day)
) WITHOUT ROWID;

CREATE TABLE find_stats (
  day INTEGER PRIMARY KEY,
  finds INTEGER NOT NULL DEFAULT 0,
  exact_hits INTEGER NOT NULL DEFAULT 0,
  similar_hits INTEGER NOT NULL DEFAULT 0,
  empty_results INTEGER NOT NULL DEFAULT 0,
  trial_opt_ins INTEGER NOT NULL DEFAULT 0,
  refusals INTEGER NOT NULL DEFAULT 0,
  limit_hits INTEGER NOT NULL DEFAULT 0,
  duplicate_refusals INTEGER NOT NULL DEFAULT 0,
  distinct_accepted INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;

ALTER TABLE intake ADD COLUMN error_line TEXT CHECK(error_line IS NULL OR length(CAST(error_line AS BLOB)) <= 300);
ALTER TABLE intake ADD COLUMN distinct_from TEXT CHECK(distinct_from IS NULL OR json_valid(distinct_from));
