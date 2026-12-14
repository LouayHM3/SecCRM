BEGIN;
CREATE TABLE IF NOT EXISTS organizations (slug varchar(100) PRIMARY KEY);
ALTER TABLE users ADD COLUMN organization varchar(100) REFERENCES organizations(slug);
ALTER TABLE customers ADD COLUMN organization varchar(100) REFERENCES organizations(slug);

-- Remplacer ces exemples par les affectations validées avant exécution.
-- INSERT INTO organizations (slug) VALUES ('default'), ('equipe-b');
-- UPDATE users SET organization = 'default' WHERE id IN (1, 2);
-- UPDATE customers SET organization = 'default' WHERE id IN (3, 4);
-- UPDATE users SET organization = 'equipe-b' WHERE id = 5;
-- UPDATE customers SET organization = 'equipe-b' WHERE id = 6;

ALTER TABLE users ALTER COLUMN organization SET NOT NULL;
ALTER TABLE customers ALTER COLUMN organization SET NOT NULL;
CREATE INDEX ix_users_organization ON users (organization);
CREATE INDEX ix_customers_organization ON customers (organization);
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM alerts a JOIN assets s ON s.id = a.asset_id
        WHERE s.customer_id <> a.customer_id
    ) THEN
        RAISE EXCEPTION 'Alert and asset belong to different customers';
    END IF;
END $$;
COMMIT;
