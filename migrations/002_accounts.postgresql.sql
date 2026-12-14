BEGIN;
ALTER TABLE users
    ADD COLUMN role varchar(16) NOT NULL DEFAULT 'viewer',
    ADD COLUMN version integer NOT NULL DEFAULT 1,
    ADD COLUMN failures integer NOT NULL DEFAULT 0,
    ADD COLUMN locked_until integer NOT NULL DEFAULT 0;
-- Renseigner les comptes validés pour chaque organisation avant exécution.
-- UPDATE users SET role = 'admin' WHERE id IN (1, 5);
-- UPDATE users SET role = 'analyst' WHERE id IN (2, 7);
DO $$
BEGIN
    IF EXISTS (SELECT organization FROM users GROUP BY organization
               HAVING count(*) FILTER (WHERE role = 'admin' AND is_active) = 0) THEN
        RAISE EXCEPTION 'An active administrator is required per organization';
    END IF;
END $$;
CREATE TABLE audit_events (
    id serial PRIMARY KEY,
    organization varchar(100) NOT NULL REFERENCES organizations(slug),
    actor varchar(120) NOT NULL,
    action varchar(100) NOT NULL,
    target_id integer NOT NULL,
    created_at timestamptz NOT NULL
);
CREATE INDEX ix_audit_events_organization ON audit_events (organization);
COMMIT;
