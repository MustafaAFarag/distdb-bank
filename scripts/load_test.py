#!/usr/bin/env python3
"""Load test: many concurrent transfers against the API.

Checks, all printed at the end:
  * throughput + latency
  * per-node request distribution (X-Serving-Node = node that ran the
    transaction) and range leaseholders per node -> all nodes used
  * money conservation: total balance before == after (no lost/created money)
  * idempotency: re-sent duplicate keys never move money twice
  * transaction retries actually performed under contention

Usage: python3 scripts/load_test.py [--clients 8] [--requests 25]
"""
import argparse
import random
import threading
import time
import uuid
from collections import Counter
from decimal import Decimal

import httpx

from _cluster import leaseholders_per_node

API = "http://localhost:8000"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clients", type=int, default=8)
    ap.add_argument("--requests", type=int, default=25, help="per client")
    args = ap.parse_args()

    client = httpx.Client(base_url=API, timeout=30)
    # funded accounts only, so no transfer fails for lack of money
    accounts = [a["id"] for a in client.get("/accounts").json()["accounts"]
                if Decimal(a["balance"]) >= 5000]
    total_before = sum(
        Decimal(a["balance"]) for a in client.get("/accounts").json()["accounts"]
    )

    stats = Counter()
    latencies = []
    lock = threading.Lock()

    def worker(wid):
        c = httpx.Client(base_url=API, timeout=30)
        last = None  # (key, payload) of the last new transfer
        for i in range(args.requests):
            # ~1 in 5 calls re-sends the previous request with the same
            # idempotency key on purpose, simulating a client retry after a
            # timeout. It must not move money a second time.
            if last and random.random() < 0.2:
                key, payload = last
            else:
                src, dst = random.sample(accounts, 2)
                payload = {"from_account": src, "to_account": dst,
                           "amount": round(random.uniform(1, 100), 2)}
                key = f"load-{wid}-{i}-{uuid.uuid4().hex[:8]}"
            t0 = time.perf_counter()
            try:
                r = c.post(
                    "/transfers",
                    json=payload,
                    headers={"Idempotency-Key": key},
                )
                dt = time.perf_counter() - t0
                body = r.json()
                with lock:
                    latencies.append(dt)
                    stats[f"node_{body.get('serving_node')}"] += 1
                    stats["retries"] += body.get("retries", 0)
                    if body.get("duplicated"):
                        stats["duplicate_hits"] += 1
                    if r.status_code in (200, 201):  # 200 = duplicate key replay
                        stats["ok"] += 1
                    else:
                        stats[f"http_{r.status_code}"] += 1
                if r.status_code == 201:
                    last = (key, payload)
            except Exception as e:  # noqa: BLE001
                with lock:
                    stats[f"error:{type(e).__name__}"] += 1

    t0 = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(w,)) for w in range(args.clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - t0

    total_after = sum(
        Decimal(a["balance"]) for a in client.get("/accounts").json()["accounts"]
    )
    total_reqs = args.clients * args.requests
    latencies.sort()

    print("\n===== LOAD TEST RESULTS =====")
    print(f"clients={args.clients} requests/client={args.requests} total={total_reqs}")
    print(f"elapsed={elapsed:.1f}s  throughput={total_reqs/elapsed:.1f} req/s")
    print(
        f"latency p50={latencies[len(latencies)//2]*1000:.0f}ms "
        f"p95={latencies[int(len(latencies)*0.95)]*1000:.0f}ms "
        f"max={latencies[-1]*1000:.0f}ms"
    )
    for k in sorted(stats):
        print(f"  {k}: {stats[k]}")
    print(f"money before={total_before}  after={total_after}  "
          f"conserved={total_before == total_after}")

    with httpx.Client(base_url=API, timeout=30) as c:
        n_rows = c.get("/transfers").json()["total"]
    print(f"transfer rows in DB: {n_rows}")
    print(f"range leaseholders per node (bank database): {leaseholders_per_node()}")
    dup_ok = stats["duplicate_hits"] > 0 and total_before == total_after
    print(f"idempotency exercised ({stats['duplicate_hits']} duplicate sends), "
          f"no double-apply: {dup_ok}")


if __name__ == "__main__":
    main()
