-- No names, emails, IP addresses or times of day.
CREATE TABLE IF NOT EXISTS responses (
  id              TEXT PRIMARY KEY,
  status          TEXT NOT NULL CHECK (status IN ('started', 'completed')),
  started_on      TEXT NOT NULL,
  completed_on    TEXT,
  age             INTEGER,
  prior_knowledge INTEGER,
  trials          TEXT
);
