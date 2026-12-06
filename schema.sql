-- Distributed Bank — CockroachDB schema (v23.1)
-- Design notes for a distributed database:
--  * UUID primary keys (gen_random_uuid) instead of SERIAL: sequential keys
--    would concentrate all inserts on one range / one node ("hot range").
--    Random UUIDs spread writes evenly across the cluster's ranges.
--  * idempotency_key UNIQUE (transfers, and optionally accounts): makes
--    client retries and double submissions safe at the database level, not
--    just by convention. NULL keys never conflict, so the accounts key is
--    optional.
--  * CHECK constraints keep invariants close to the data on every node.

CREATE DATABASE IF NOT EXISTS bank;
USE bank;

CREATE TABLE IF NOT EXISTS accounts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL,
    balance     DECIMAL(19,4) NOT NULL DEFAULT 0 CHECK (balance >= 0),
    idempotency_key  TEXT UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS transfers (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key  TEXT NOT NULL UNIQUE,
    from_account     UUID NOT NULL REFERENCES accounts (id),
    to_account       UUID NOT NULL REFERENCES accounts (id),
    amount           DECIMAL(19,4) NOT NULL CHECK (amount > 0),
    status           TEXT NOT NULL DEFAULT 'completed',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (from_account <> to_account)
);

-- Lookups by account for statements / history.
CREATE INDEX IF NOT EXISTS idx_transfers_from ON transfers (from_account);
CREATE INDEX IF NOT EXISTS idx_transfers_to   ON transfers (to_account);

-- Spread the data over the nodes from day one.
-- A new table is a single range, and one range has one leaseholder node that
-- serves all its reads and writes: with only demo-sized data, one node would
-- do all the work while the others just forward requests. Random UUID keys
-- are uniform, so we pre-split every table and index into 3 equal slices of
-- the UUID space and SCATTER them, which moves replicas and leaseholders
-- across the nodes. (CockroachDB also splits and rebalances by itself as data
-- and load grow; this only makes the effect visible at demo scale.)
ALTER TABLE accounts SPLIT AT VALUES
    ('55555555-5555-5555-5555-555555555555'::UUID), ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'::UUID);
ALTER TABLE transfers SPLIT AT VALUES
    ('55555555-5555-5555-5555-555555555555'::UUID), ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'::UUID);
ALTER INDEX transfers@idx_transfers_from SPLIT AT VALUES
    ('55555555-5555-5555-5555-555555555555'::UUID), ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'::UUID);
ALTER INDEX transfers@idx_transfers_to SPLIT AT VALUES
    ('55555555-5555-5555-5555-555555555555'::UUID), ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'::UUID);
ALTER TABLE accounts SCATTER;
ALTER TABLE transfers SCATTER;
