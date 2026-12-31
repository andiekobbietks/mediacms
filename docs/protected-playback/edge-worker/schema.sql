-- D1 schema for entitlement / revocation / audit (scaffold)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS entitlements (
  subject TEXT NOT NULL,          -- user id / email / NetBird identity
  video_id TEXT NOT NULL,         -- video id or '*' for all
  status TEXT NOT NULL DEFAULT 'active', -- active|revoked|expired
  seat_limit INTEGER NOT NULL DEFAULT 1,
  expires_at INTEGER,             -- unix seconds, NULL = no expiry
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (subject, video_id)
);

CREATE TABLE IF NOT EXISTS revoked_tokens (
  jti TEXT PRIMARY KEY,
  subject TEXT,
  video_id TEXT,
  reason TEXT,
  revoked_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  jti TEXT PRIMARY KEY,
  subject TEXT NOT NULL,
  video_id TEXT NOT NULL,
  device_id TEXT,
  issued_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  ip_hash TEXT,
  user_agent TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER NOT NULL,
  subject TEXT,
  video_id TEXT,
  jti TEXT,
  event_type TEXT NOT NULL,
  detail TEXT
);

CREATE INDEX IF NOT EXISTS idx_entitlements_subject ON entitlements(subject);
CREATE INDEX IF NOT EXISTS idx_revoked_subject ON revoked_tokens(subject);
CREATE INDEX IF NOT EXISTS idx_audit_subject_ts ON audit_events(subject, ts);
