-- Planned extension: AlloyDB live leak status table (not required for core offline/BQ run).
-- Tracks human triage status without ever auto-modifying GCP resources.

CREATE TABLE IF NOT EXISTS open_leaks (
  resource_id TEXT PRIMARY KEY,
  leak_type TEXT NOT NULL,
  monthly_usd NUMERIC(12, 2) NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'fixed')),
  owner_team TEXT NOT NULL DEFAULT '',
  first_flagged DATE NOT NULL DEFAULT CURRENT_DATE,
  note TEXT NOT NULL DEFAULT ''
);
