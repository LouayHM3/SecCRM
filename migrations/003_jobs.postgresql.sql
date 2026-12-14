BEGIN;
CREATE TABLE IF NOT EXISTS alert_jobs (
    alert_id integer PRIMARY KEY REFERENCES alerts(id) ON DELETE CASCADE,
    retry_at integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_alert_jobs_retry_at ON alert_jobs(retry_at);
COMMIT;
