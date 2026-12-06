#!/usr/bin/env python3
"""Stress test: many simultaneous insertions (accounts + hot-account transfers).

Three phases:
  1. N threads insert accounts at the same time.
  2. N threads all transfer OUT of the same hot account, forcing contention;
     the retry loop (SQLSTATE 40001) must absorb the serialization conflicts.
  3. All phase-1 inserts are sent again at the same time with the same
     idempotency keys: no duplicate accounts may appear.
Verifies balance conservation at the end.
"""
import concurrent.futures as cf
import time
import uuid
from decimal import Decimal

import httpx

API = "http://localhost:8000"
THREADS = 12
PER_THREAD = 15


def post(path, payload, key=None):
    headers = {"Idempotency-Key": key} if key else {}
    with httpx.Client(base_url=API, timeout=60) as c:
        r = c.post(path, json=payload, headers=headers)
        return r.status_code, r.json()


def main():
    client = httpx.Client(base_url=API, timeout=60)
    before = sum(
        Decimal(a["balance"]) for a in client.get("/accounts").json()["accounts"]
    )

    run = uuid.uuid4().hex[:8]

    # Phase 1: simultaneous account inserts
    t0 = time.perf_counter()
    with cf.ThreadPoolExecutor(THREADS) as ex:
        results = list(
            ex.map(
                lambda i: post(
                    "/accounts",
                    {"name": f"stress-{i}", "balance": 1000},
                    key=f"acct-{run}-{i}",
                ),
                range(THREADS * PER_THREAD),
            )
        )
    created = sum(1 for s, _ in results if s == 201)
    print(f"phase 1: {created}/{len(results)} accounts created concurrently "
          f"in {time.perf_counter()-t0:.1f}s")

    # Phase 2: hot account — everyone debits the same row at once
    hot = results[0][1]["id"]
    others = [b["id"] for s, b in results[1:] if s == 201][: THREADS * PER_THREAD]
    t0 = time.perf_counter()
    with cf.ThreadPoolExecutor(THREADS) as ex:
        res = list(
            ex.map(
                lambda i: post(
                    "/transfers",
                    {"from_account": hot, "to_account": others[i % len(others)], "amount": 1},
                    key=f"hot-{i}-{uuid.uuid4().hex[:6]}",
                ),
                range(THREADS * PER_THREAD),
            )
        )
    ok = sum(1 for s, _ in res if s == 201)
    retries = sum(b.get("retries", 0) for _, b in res if isinstance(b, dict))
    print(f"phase 2: {ok}/{len(res)} hot-account transfers succeeded, "
          f"{retries} transaction retries absorbed, {time.perf_counter()-t0:.1f}s")

    # Phase 3: replay every phase-1 insert at the same time (a client that
    # timed out and resends). Idempotency keys must stop duplicate accounts.
    n_before = client.get("/accounts").json()["count"]
    with cf.ThreadPoolExecutor(THREADS) as ex:
        replay = list(
            ex.map(
                lambda i: post(
                    "/accounts",
                    {"name": f"stress-{i}", "balance": 1000},
                    key=f"acct-{run}-{i}",
                ),
                range(THREADS * PER_THREAD),
            )
        )
    same_ids = sum(
        1 for (s1, b1), (s2, b2) in zip(results, replay)
        if s2 == 200 and b2.get("duplicated") and b2["id"] == b1["id"]
    )
    n_after = client.get("/accounts").json()["count"]
    print(f"phase 3: {same_ids}/{len(replay)} replayed inserts returned the original "
          f"account, accounts before={n_before} after={n_after} "
          f"no_duplicates={n_before == n_after}")

    total = sum(
        Decimal(a["balance"]) for a in client.get("/accounts").json()["accounts"]
    )
    # Everything inserted is funded by 1000 each; transfers only move money.
    expected = before + Decimal(1000 * created)
    print(f"money before={before} after={total} expected={expected} "
          f"conserved={total == expected}")


if __name__ == "__main__":
    main()
