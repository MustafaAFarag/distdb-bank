-- Seed demo accounts. Run after schema.sql (init_db.sh / init_db.ps1).
INSERT INTO accounts (name, balance)
SELECT 'Account ' || i, 10000.00
FROM generate_series(1, 10) AS i
ON CONFLICT DO NOTHING;

SELECT count(*) AS accounts, sum(balance) AS total_money FROM accounts;
