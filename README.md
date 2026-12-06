# Distributed Bank on CockroachDB

Distributed Database Systems course project, Fall 2026 (Dr. Hatem), Faculty of
Computers and Data Sciences, Alexandria University.

A simple banking transfer system on a 3-node CockroachDB v23.1 cluster, with a
Python REST API that handles failed transactions and dead nodes.

**Team:**

| Name | Student ID |
|---|---|
| Mohamed Samir Abdallah | 23011475 |
| Abdelrahman Ibrahim Desouky | 23011100 |
| Mustafa Ashraf Saad | 23012069 |
| Yousef Sherif Mohamed Samir | 23011187 |
| Amr Sherif Soliman | 23011396 |
| Mohaymen Hany Mohamed | 23011572 |

**Report:** [`docs/report.pdf`](docs/report.pdf) (source: [`docs/report.md`](docs/report.md))

**How it works, in 7 visual pages:** [`docs/how-it-works.pdf`](docs/how-it-works.pdf) (built from `results/` by `docs/guide/build.py`)

**Egyptian Arabic version:** [`docs/how-it-works-ar.pdf`](docs/how-it-works-ar.pdf)

## Brief requirements and where they are done

| Requirement | Where |
|---|---|
| Database schema | [`schema.sql`](schema.sql) |
| ERD | [`erd.mmd`](erd.mmd), [`docs/erd.png`](docs/erd.png) |
| Suited for a distributed database | random UUID keys, ranges pre-split + scattered over the nodes, `UNIQUE` idempotency keys (`schema.sql`) |
| At least 2-4 nodes | 3 nodes: [`scripts/start_cluster.sh`](scripts/start_cluster.sh) |
| Retry on failed serialization | `run_with_retry` in [`app/db.py`](app/db.py): SQLSTATE 40001, exponential backoff + jitter, 10 attempts |
| Idempotent sends | required `Idempotency-Key` header + `UNIQUE` column + `ON CONFLICT DO NOTHING` (`transfer_money`, `create_account` in `app/db.py`) |
| Connection failover | multi-host connection string in random node order + reconnect-and-retry on connection errors (`app/db.py`); optional HAProxy setup in [`haproxy.cfg`](haproxy.cfg) |
| Load test, all nodes utilised | [`scripts/load_test.py`](scripts/load_test.py): requests per serving node + range leaseholders per node |
| Stress: take a node down while the app runs | [`scripts/failover_demo.py`](scripts/failover_demo.py): kills node 1, keeps going, restarts it |
| Stress: multiple insertions at the same time | [`scripts/concurrent_insert_test.py`](scripts/concurrent_insert_test.py) |
| PDF report | [`docs/report.pdf`](docs/report.pdf) |

Output of the reported run: [`results/`](results/).

## Architecture

```
 clients (curl, test scripts)
    |  HTTP
    v
 FastAPI app (app/main.py)  -- REST API
    |  psycopg 3: multi-host connection string, random node order, retry loop
    v
 CockroachDB cluster: node1 :26257   node2 :26258   node3 :26259
    (every range has 3 replicas, kept consistent by Raft)
```

## API

Start it with `uvicorn app.main:app --port 8000`. Interactive docs: http://localhost:8000/docs

| Method | Path | What |
|---|---|---|
| GET | `/health` | which node answered |
| POST | `/accounts` | create an account `{"name", "balance"}`; optional `Idempotency-Key` header |
| GET | `/accounts` | list accounts |
| GET | `/accounts/{id}` | one account and its balance |
| POST | `/transfers` | move money `{"from_account", "to_account", "amount"}`; `Idempotency-Key` header required |
| GET | `/transfers?limit=100` | latest transfers + total count |

Every response carries `X-Serving-Node`, the CockroachDB node that ran the
request's transaction.

Status codes:

- transfer created: 201
- same key sent again: 200 with `duplicated: true`, and no money moves
- key reused for a different transfer: 409
- missing key or insufficient funds: 400
- unknown account: 404
- invalid input: 422
- no live node after all retries: 503

```bash
curl -X POST localhost:8000/transfers \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: pay-001' \
  -d '{"from_account":"<uuid>","to_account":"<uuid>","amount":250}'
```

## Run it on Linux / macOS

```bash
# 1. CockroachDB v23.1 into ./cockroach/ (the scripts look there, then on PATH)
mkdir -p cockroach
#    Linux x86-64:
curl -L https://binaries.cockroachdb.com/cockroach-v23.1.28.linux-amd64.tgz | tar xz -C cockroach --strip-components=1
#    macOS Apple Silicon:
curl -L https://binaries.cockroachdb.com/cockroach-v23.1.28.darwin-11.0-arm64.tgz | tar xz -C cockroach --strip-components=1

# 2. Python environment
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. cluster + schema + seed data (10 accounts x 10,000)
bash scripts/start_cluster.sh
bash scripts/init_db.sh

# 4. API (keep this terminal open)
uvicorn app.main:app --port 8000

# 5. tests, in a second terminal (activate .venv there too)
bash scripts/functional_checks.sh
cd scripts
python load_test.py               # 8 clients x 25 transfers
python concurrent_insert_test.py  # simultaneous inserts + hot account + replay
python failover_demo.py           # kills node 1 mid-run, then restarts it
cd ..

# 6. stop
bash scripts/stop_cluster.sh
```

Restart one node by hand: `bash scripts/start_cluster.sh 1`.
DB Console (nodes, ranges, leaseholders, SQL per node): http://localhost:18080

## Run it on Windows (PowerShell)

Same Python code, PowerShell scripts for the cluster. Windows blocks local
`.ps1` files by default, so every command passes `-ExecutionPolicy Bypass`.

```powershell
# 1. one-time setup: CockroachDB v23.1.28 into .\cockroach\, .venv, requirements
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1

# 2. cluster + schema
.\.venv\Scripts\Activate.ps1
powershell -ExecutionPolicy Bypass -File scripts\start_cluster.ps1
powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1

# 3. API
uvicorn app.main:app --port 8000

# 4. tests (second window, activate .venv there too)
cd scripts
python load_test.py
python concurrent_insert_test.py
python failover_demo.py

# 5. stop
powershell -ExecutionPolicy Bypass -File scripts\stop_cluster.ps1
```

Windows notes:

- If Windows Firewall asks about `cockroach.exe`, allow it on private networks. The nodes listen on localhost only.
- Ports 26257-26259 (SQL) and 18080-18082 (DB Console) must be free.
- Data lives in `%TEMP%\crdb` (`/tmp/crdb` on Linux/macOS). Override it with `$env:DATA` or `DATA`.
- Restart one node: `start_cluster.ps1 -Node 1`.

## Repo layout

| Path | What |
|---|---|
| `schema.sql` | tables, constraints, indexes, range pre-split |
| `erd.mmd`, `docs/erd.png` | ERD (Mermaid source + rendered image) |
| `app/db.py` | connections + failover, retry loop, idempotent writes |
| `app/main.py` | REST API |
| `scripts/start_cluster.*`, `stop_cluster.*`, `init_db.*`, `seed.sql` | cluster and data (`.sh` for Linux/macOS, `.ps1` for Windows) |
| `scripts/_cluster.py` | kill / restart a node, node liveness, leaseholders (shared by the tests) |
| `scripts/functional_checks.sh`, `load_test.py`, `concurrent_insert_test.py`, `failover_demo.py` | functional, load and stress tests |
| `results/` | output of the run in the report |
| `docs/report.md`, `docs/report.pdf`, `docs/img/` | report and DB Console screenshots |
| `docs/architecture.md` | design decisions in one table |
| `haproxy.cfg` | optional server-side load balancer (not used in the tests) |
