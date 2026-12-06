#!/usr/bin/env python3
"""Stress test 1: take down a node while the app is running.

1. Keep sending transfers through the API from 4 clients at once.
2. After a few seconds, kill node 1 hard (SIGKILL / Stop-Process -Force,
   no graceful drain; see _cluster.py).
3. Keep going: psycopg's multi-host DSN reconnects to node 2 or 3 and the
   retry loop re-runs any transaction the dead node aborted.
4. Restart node 1 and show it rejoin the cluster and serve requests again.

Pass/fail checks printed at the end: every request answered 201, money
conserved, requests served by the surviving nodes while node 1 was down.
"""
import sys
import threading
import time
import uuid
from collections import Counter
from decimal import Decimal
from pathlib import Path

import httpx

from _cluster import kill_node, node_liveness, restart_node, wait_fully_replicated

API = "http://localhost:8000"
KILL_AFTER_S = 4
RUN_FOR_S = 14
AFTER_RESTART = 30  # requests sent once node 1 is back
CLIENTS = 4


def total_money(client, attempts=6):
    """Total balance; retries while a killed node's ranges get new leaseholders."""
    for i in range(attempts):
        try:
            r = client.get("/accounts")
            r.raise_for_status()
            return sum(Decimal(a["balance"]) for a in r.json()["accounts"])
        except Exception:
            if i == attempts - 1:
                raise
            print("(waiting for the cluster to move leases off the dead node...)")
            time.sleep(2)


def send(client, accounts, i, phase, log):
    src, dst = accounts[i % len(accounts)], accounts[(i + 3) % len(accounts)]
    t0 = time.time()
    try:
        r = client.post(
            "/transfers",
            json={"from_account": src, "to_account": dst, "amount": 5},
            headers={"Idempotency-Key": f"failover-{i}-{uuid.uuid4().hex[:8]}"},
        )
        # 200 + duplicated = our first attempt committed but the reply was lost
        # (node died at that instant); the retry found the idempotency key
        # and returned the original transfer instead of moving money twice.
        ok = r.status_code in (200, 201)
        body = r.json() if ok else {}
        status = "OK (replayed: committed before the crash)" if body.get("duplicated") else "OK"
        log.append((t0, phase, status if ok else f"HTTP {r.status_code}",
                    body.get("serving_node"), body.get("retries", 0)))
        print("." if ok else "x", end="", flush=True)
    except Exception as e:  # noqa: BLE001
        log.append((t0, phase, f"ERR {type(e).__name__}", None, 0))
        print("x", end="", flush=True)


def main():
    sys.stdout.reconfigure(line_buffering=True)  # live output even into a file
    client = httpx.Client(base_url=API, timeout=60)
    accounts = [a["id"] for a in client.get("/accounts").json()["accounts"]
                if Decimal(a["balance"]) >= 5000]
    before = total_money(client)
    wait_fully_replicated()  # a range living only on node 1 would die with it
    print(f"cluster before: {node_liveness()}  (node_id: is_live), all ranges on 3 nodes")
    log = []

    start = time.time()
    current = {"phase": "all_up"}
    counter = iter(range(1, 10**9))
    lock = threading.Lock()
    stop = threading.Event()

    def worker():
        # several clients at once, so some transaction is in flight on node 1
        # at the moment it dies (that is what exercises the retry loop)
        c = httpx.Client(base_url=API, timeout=60)
        while not stop.is_set():
            with lock:
                i = next(counter)
            send(c, accounts, i, current["phase"], log)
            time.sleep(0.05)

    print("sending transfers from 4 clients", end=" ", flush=True)
    threads = [threading.Thread(target=worker) for _ in range(CLIENTS)]
    for t in threads:
        t.start()
    time.sleep(KILL_AFTER_S)
    print("\n*** killing node 1 (hard kill, no graceful shutdown) ***")
    kill_node(1)
    current["phase"] = "node1_down"
    time.sleep(RUN_FOR_S - KILL_AFTER_S)
    stop.set()
    for t in threads:
        t.join()

    print("\n*** restarting node 1 ***")
    restart_node(1)
    time.sleep(5)
    print(f"cluster after restart: {node_liveness()}")
    for _ in range(AFTER_RESTART):
        send(client, accounts, next(counter), "rejoined", log)
        time.sleep(0.1)

    after = total_money(client)
    print("\n\n===== FAILOVER DEMO RESULTS =====")
    for phase in ("all_up", "node1_down", "rejoined"):
        rows = [r for r in log if r[1] == phase]
        ok = sum(1 for r in rows if r[2].startswith("OK"))
        nodes = Counter(r[3] for r in rows if r[2].startswith("OK"))
        retries = sum(r[4] for r in rows)
        print(f"{phase:11s} requests={len(rows):3d} ok={ok:3d} "
              f"retries={retries:3d} served_by_node={dict(sorted(nodes.items()))}")
    for t, ph, status, node, retries in sorted(log):
        if status != "OK" or retries:  # show every retry, replay and failure
            print(f"  t+{t - start:5.1f}s {ph:11s} {status} node={node} retries={retries}")
    all_ok = all(r[2].startswith("OK") for r in log)
    down_nodes = {r[3] for r in log if r[1] == "node1_down" and r[2].startswith("OK")}
    print(f"every request succeeded: {all_ok}")
    print(f"node 1 served nothing while down: {1 not in down_nodes}")
    print(f"money before={before} after={after} conserved={before == after}")

    # per-request timeline for the report's chart
    out = Path(__file__).resolve().parent.parent / "results" / "failover_timeline.csv"
    with open(out, "w") as f:
        f.write("t_seconds,phase,status,serving_node,retries\n")
        for t, ph, status, node, retries in sorted(log):
            f.write(f"{t - start:.3f},{ph},{status},{node or ''},{retries}\n")
    print(f"timeline written to results/{out.name}")


if __name__ == "__main__":
    main()
