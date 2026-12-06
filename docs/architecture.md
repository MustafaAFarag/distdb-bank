# Architecture and design decisions (short version)

The full write-up with measurements is in [report.md](report.md) / `report.pdf`.

| Decision | Why |
|---|---|
| 3 CockroachDB nodes, replication factor 3 | each range has a replica on every node; Raft needs 2 of 3 votes, so one node can die |
| Random UUID primary keys | sequential keys would send every insert to one range and one leaseholder node |
| Pre-split tables and indexes into 3 UUID slices + `SCATTER` | a new table is one range: without it one node leads everything at demo scale |
| `UNIQUE` idempotency keys (transfers required, accounts optional) | exactly-once is enforced by the database on every node |
| `SELECT ... FOR UPDATE` on both accounts in id order | contending transfers queue instead of aborting late; fixed order avoids deadlocks |
| Retry the whole transaction on 40001 and on connection errors | CockroachDB asks clients to retry serialization failures; connection errors mean the node died |
| Multi-host connection string in random order | client-side failover with no extra component, and an even spread of connections |
| `X-Serving-Node` read on the transaction's own connection | the load test can show which node really ran each request |
| HAProxy (`haproxy.cfg`) optional | the server-side alternative from the course references; not used in the measured runs |
