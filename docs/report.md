# Distributed Bank on CockroachDB

**Distributed Database Systems, Fall 2026, Course Project Report**
Faculty of Computers and Data Sciences, Alexandria University
Professor: Dr. Hatem. TAs: Eng Zeina Sherif, Aly Sewelam

**Team:**

| Name | Student ID |
|---|---|
| Mohamed Samir Abdallah | 23011475 |
| Abdelrahman Ibrahim Desouky | 23011100 |
| Mustafa Ashraf Saad | 23012069 |
| Yousef Sherif Mohamed Samir | 23011187 |
| Amr Sherif Soliman | 23011396 |
| Mohaymen Hany Mohamed | 23011572 |


**Application topic:** 1. Simple banking transfer system
**Repository:** https://github.com/MustafaAFarag/distdb-bank

## 1. Overview

We built a simple banking transfer system on a 3-node CockroachDB v23.1 cluster. There is no UI, as the brief allows: the application is a REST API (FastAPI + psycopg 3) for accounts and money transfers.

The point of the project is not the app itself. The point is that the app behaves correctly on a distributed database:

- the schema suits a multi-node cluster
- failed transactions are handled: retry on serialization failure, idempotent sends, connection failover
- the load reaches every node
- the app keeps working when a node dies and when many inserts arrive at once

Every number in this report comes from the run saved in the repository's `results/` folder: 3 nodes on one machine (macOS, Apple Silicon), CockroachDB v23.1.28, `--insecure`.

| Brief requirement | Where it is done | Evidence |
|---|---|---|
| Design the database schema | `schema.sql` | Section 3 |
| Suited for a distributed database | UUID keys, range pre-split + scatter, `UNIQUE` idempotency keys | Sections 3, 5.2 |
| 2-4 nodes | 3 nodes, `scripts/start_cluster.sh` | Figure 2 |
| Retry on failed serialization | `app/db.py: run_with_retry` | 5.2, 5.4 |
| Idempotent sends | `Idempotency-Key` + `UNIQUE` constraint | 5.1, 5.2, 5.3, 5.4 |
| Connection failover | multi-host DSN + retry loop | 5.3 |
| Load test, all nodes utilised | `scripts/load_test.py`, DB Console | 5.2, Figure 3 |
| Stress: take down a node | `scripts/failover_demo.py` | 5.3 |
| Stress: multiple insertions at once | `scripts/concurrent_insert_test.py` | 5.4 |
| Schema, ERD, GitHub repo, PDF report | `schema.sql`, `docs/erd.png`, repo, this file | |

## 2. Architecture and cluster setup

```
 clients (curl, test scripts)
    |  HTTP  (REST API)
    v
 FastAPI app (app/main.py, app/db.py)
    |  psycopg 3: multi-host DSN, random node order, retry loop
    v
 CockroachDB: node1 :26257   node2 :26258   node3 :26259
    (every range has 3 replicas, kept consistent by Raft)
```

`scripts/start_cluster.sh` starts three nodes on one machine, joins them, and runs `cockroach init`. `scripts/init_db.sh` loads the schema and seeds 10 accounts with 10,000 each, so the starting total is 100,000. The cluster was checked with `cockroach node status` and the DB Console: 3 live nodes, 0 under-replicated ranges (Figure 2).

CockroachDB replicates every range 3 times by default, so with 3 nodes each node has a replica of every range. Each range has one **leaseholder** that serves its reads and coordinates its writes. Writes commit through **Raft** consensus. With 3 replicas a write needs 2 votes, so the cluster survives the loss of any one node.

## 3. Schema design for a distributed database

![ERD. Each transfer references accounts twice: sender and recipient.](erd.png)

Two tables, `accounts` and `transfers`. The decisions that make the schema suit a distributed database:

1. **Random UUID primary keys** (`gen_random_uuid()`), not `SERIAL`. Sequential keys put every new row at the end of the key space, so every insert lands in the same range, and one node (its leaseholder) takes all writes. Random UUIDs spread inserts over the whole key space.
2. **Pre-split and scatter.** A new table is one range, so at demo scale one node would still lead everything. `schema.sql` splits each table and each secondary index into 3 equal slices of the UUID space and runs `SCATTER`. This moves replicas and leases across the nodes. Before we added this, the first load test showed all 4 bank ranges led by node 1 (`{1: 4}`). The other two nodes only forwarded SQL.
3. **Idempotency keys with `UNIQUE` constraints.** `transfers.idempotency_key` is required and unique. `accounts.idempotency_key` is optional and unique (NULLs never conflict). Exactly-once becomes a property of the data that every node enforces, not a convention between clients.
4. **CHECK constraints** (`balance >= 0`, `amount > 0`, `from_account <> to_account`) and foreign keys. Invalid states cannot be written through any node.
5. **Secondary indexes** on `from_account` and `to_account`, for account history lookups.

## 4. Handling failed transactions

### 4.1 Retry on failed serialization

CockroachDB runs SERIALIZABLE isolation. When two transactions conflict, one of them is aborted with SQLSTATE `40001`, and the client is expected to retry the whole transaction. `run_with_retry()` in `app/db.py` does this:

- opens a fresh connection
- runs the whole unit of work
- on `SerializationFailure` it backs off exponentially with jitter (50 ms doubling, capped at 2 s) and tries again, up to 10 attempts

Application errors (insufficient funds, unknown account, constraint violations) are not retried.

Each transfer also locks both accounts with `SELECT ... FOR UPDATE` in a fixed order (by id). Contending transfers then queue on the lock instead of aborting late, which keeps the number of retries low even on one hot account (Section 5.4).

### 4.2 Idempotent sends

Every `POST /transfers` must carry an `Idempotency-Key` header. Without one it is rejected with 400, so a client cannot accidentally send a transfer that is unsafe to retry. Inside one transaction the API does 4 steps:

1. If the key is already recorded, return that transfer (`duplicated: true`, HTTP 200). No balance check, no money moves. If the same key arrives with a different payload, return 409.
2. Lock both accounts and check that both exist and that the balance covers the amount.
3. `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING`. If a concurrent request with the same key committed first, this inserts nothing and no money moves.
4. Move the money.

`POST /accounts` accepts an optional `Idempotency-Key` in the same way, so a resent "create account" never creates a second account.

### 4.3 Connection failover

The connection string lists all three nodes in a random order on every connection:

```
postgresql://root@localhost:26258,localhost:26257,localhost:26259/bank
```

psycopg tries the hosts in order and uses the first live one. A dead node is skipped at connect time. If a node dies during a transaction, the client gets an `OperationalError` or `InterfaceError`. `run_with_retry` treats those as retryable, opens a new connection (which lands on a live node), and runs the transaction again.

This is safe only because every write is idempotent. A commit can succeed on the server just before the connection dies, and the retry then finds the idempotency key instead of applying the transfer twice. Section 5.3 shows this happening.

The random order also spreads connections evenly over the nodes. `haproxy.cfg` shows the server-side alternative from the course references: HAProxy health-checks the nodes and gives clients one address. It is optional. We did not run it, and no numbers in this report come from it.

## 5. Testing: what we ran and what we got

Each API response carries `X-Serving-Node`: the id of the CockroachDB node that ran that request's transaction. It is read with `crdb_internal.node_id()` on the same connection that ran the transaction.

### 5.1 Functional checks (`scripts/functional_checks.sh`, `results/functional_checks.txt`)

| Request | Result |
|---|---|
| Transfer 250 between two seeded accounts | 201, balances 10000 -> 9750 and 10000 -> 10250 |
| Same request again with the same key | 200, same transfer id, `duplicated: true`, balances unchanged |
| Same key, different amount | 409, "idempotency key already used for a different transfer" |
| No `Idempotency-Key` | 400 |
| Amount above the balance | 400, "insufficient funds", nothing moved |
| Unknown recipient | 404, "account not found" |
| Transfer to the same account | 422 |
| Invalid account id, negative opening balance | 422 |

### 5.2 Load test (`scripts/load_test.py`, `results/load_test.txt`)

8 concurrent clients x 25 transfers = 200 requests, with random accounts and amounts. About 1 call in 5 deliberately re-sends the previous request with the same idempotency key, as a client would after a timeout.

| Metric | Result |
|---|---|
| Requests | 200, all succeeded |
| Throughput | 45.4 requests/s (one laptop runs all 3 nodes, the API and the clients) |
| Latency | p50 79 ms, p95 499 ms |
| Serialization retries absorbed | 11 |
| Duplicate re-sends | 37, all returned the original transfer |
| New transfer rows | 163 = 200 - 37 duplicates (plus 1 from 5.1) |
| Money | 100000.0000 before = 100000.0000 after |
| Requests per serving node | node 1: 65, node 2: 62, node 3: 73 |
| Range leaseholders per node | node 1: 6, node 2: 5, node 3: 1 |

All three nodes served SQL traffic and all three led ranges. Leases keep moving: CockroachDB rebalances them by load, and after a longer run the split was `{1: 1, 2: 6, 3: 5}`. Figure 3 shows replicas and ranges per node evenly balanced in the DB Console.

![DB Console overview: 3 live nodes, 0 under-replicated and 0 unavailable ranges.](img/console-nodes.png)

![DB Console, Replication dashboard: ranges and replicas per node during the tests (the dips are node 1 being killed and rejoining).](img/console-replication.png)

### 5.3 Stress test: take down a node (`scripts/failover_demo.py`, `results/failover_demo.txt`, `results/failover_timeline.csv`)

The demo first waits until every range has a replica on all 3 nodes (see Section 6). Then:

1. 4 clients send transfers continuously.
2. After 4 seconds node 1 is killed hard (SIGKILL, no graceful drain).
3. The clients keep going for another 10 seconds.
4. Node 1 is restarted, and 30 more transfers are sent.

| Phase | Requests | Succeeded | Served by node |
|---|---|---|---|
| All 3 nodes up | 183 | 183 | 1: 59, 2: 62, 3: 62 |
| Node 1 killed | 173 | 173 | 2: 84, 3: 89 |
| Node 1 restarted | 30 | 30 | 1: 11, 2: 13, 3: 6 |

- Every request succeeded and node 1 served nothing while it was down.
- After the restart the cluster reported `{1: True, 2: True, 3: True}`, and node 1 served requests again.
- Money was conserved: 100000.0000 before and after.

The kill hit one transfer at the exact moment of its commit:

```
t+  4.0s all_up   OK (replayed: committed before the crash) node=3 retries=1
```

The transfer had committed on node 1, but the reply was lost with the node. The API's retry connected to node 3, found the idempotency key, and returned the original transfer (HTTP 200, `duplicated: true`) instead of moving the money a second time. This is the case that retries and idempotency together exist to handle.

### 5.4 Stress test: multiple insertions at the same time (`scripts/concurrent_insert_test.py`, `results/concurrent_insert_test.txt`)

1. **Concurrent account inserts:** 12 threads created 180 accounts at once. 180 of 180 succeeded in 1.4 s.
2. **Hot account:** 180 transfers, all debiting the same account at once. This is the worst case for contention. 180 of 180 succeeded, with 11 serialization retries absorbed by the retry loop. The row locks made most of the contending transfers wait instead of abort.
3. **Replay:** all 180 account inserts were sent again at once with the same idempotency keys. 180 of 180 returned the original account, and the account count stayed at 190. No duplicates.
4. **Money:** 100000.0000 + 180 x 1000 = 280000.0000. Exactly matched.

## 6. Problems we hit

- **The cluster start hung on a fresh data directory.** `cockroach start --background` returns only once the node is ready, and a brand-new cluster is not ready until `cockroach init` runs. Starting the nodes one after another therefore blocked on the first one. The script now starts all three in parallel, then runs `init`, then waits.
- **One node led every range.** The first load test showed `{1: 4}` leaseholders: UUID keys alone do not help while a table is still a single range. The fix was the pre-split + `SCATTER` in `schema.sql` (Section 3).
- **Killing a node right after `init` froze requests.** Our first kill on a freshly created cluster left 4 requests hanging for 60 s. Just after `init`, CockroachDB is still copying ranges to the other nodes. When we checked, 11 of 75 ranges still had fewer than 3 replicas, so any range whose only copy was on node 1 became unavailable. The demo now waits until every range has 3 replicas before it kills a node (`wait_fully_replicated` in `scripts/_cluster.py`). Lesson: replication factor 3 protects you only once the replicas exist.
- **The serving node was measured on the wrong connection.** An early version read the node id on a separate connection, so it did not show which node really ran the transfer. It is now read on the transaction's own connection.
- **A resend with a different payload was silently accepted.** The API now answers 409. The load test also had to be fixed to resend the exact same request, as a real client retry does.

## 7. Limitations

- All three nodes run on one machine in `--insecure` mode. That is fine for the course demo. Production would use TLS certificates and separate machines or zones.
- Throughput numbers come from one shared laptop and only show that the system works, not its ceiling.
- HAProxy is configured (`haproxy.cfg`) but was not used in the measured runs.
- With 3 nodes and 3 replicas the cluster survives one node failure, not two.

## 8. How to reproduce

```bash
bash scripts/start_cluster.sh                 # 3 nodes
bash scripts/init_db.sh                       # schema + splits + seed data
uvicorn app.main:app --port 8000              # API (docs page: /docs)
bash scripts/functional_checks.sh
cd scripts
python load_test.py                           # 8 clients x 25 requests
python concurrent_insert_test.py
python failover_demo.py                       # kills node 1, then restarts it
cd .. && bash scripts/stop_cluster.sh
```

Windows: the same steps with the `.ps1` scripts (see README).
