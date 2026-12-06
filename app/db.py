"""Database layer: multi-host connection failover, transaction retries,
and the idempotent write operations.

CockroachDB speaks the PostgreSQL wire protocol, so we use psycopg 3.
"""
import logging
import random
import time
from decimal import Decimal

import psycopg
from psycopg import errors

log = logging.getLogger("bank.db")

# All three cluster nodes. Every new connection walks a RANDOM order of the
# list until it finds a live node: this gives client-side connection
# failover and an even spread of connections across the nodes, so every
# node serves traffic. (HAProxy in front of the nodes is the classic
# server-side alternative; see haproxy.cfg.)
HOSTS = ["localhost:26257", "localhost:26258", "localhost:26259"]

MAX_ATTEMPTS = 10

# Errors that mean "run the whole transaction again":
#   * SerializationFailure (SQLSTATE 40001): CockroachDB's serializable
#     isolation aborted this transaction because of a conflict.
#   * OperationalError / InterfaceError: the node serving this connection
#     died or the connection broke (also covers 40003, "result is ambiguous").
#     A fresh connect() fails over to a live node. This is only safe because
#     every write below is idempotent.
RETRYABLE = (errors.SerializationFailure, psycopg.OperationalError, psycopg.InterfaceError)


class InsufficientFunds(Exception):
    pass


class AccountNotFound(Exception):
    pass


class IdempotencyConflict(Exception):
    """The same idempotency key was sent again with a different request."""


def _dsn():
    hosts = random.sample(HOSTS, len(HOSTS))
    return f"postgresql://root@{','.join(hosts)}/bank?sslmode=disable"


def connect():
    return psycopg.connect(_dsn(), autocommit=False, connect_timeout=5)


def serving_node(conn):
    """The CockroachDB node this connection is talking to (the gateway)."""
    return conn.execute("SELECT crdb_internal.node_id()").fetchone()[0]


def run_with_retry(fn):
    """Run fn(conn) as one transaction, retrying when CockroachDB asks us to.

    Returns (result, attempts, node): node is the id of the CockroachDB node
    that ran the successful attempt, read on the SAME connection.
    App errors (InsufficientFunds, AccountNotFound, constraint violations)
    are not retried.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            with connect() as conn:  # commits on clean exit, rolls back on error
                node = serving_node(conn)
                result = fn(conn)
            return result, attempt, node
        except RETRYABLE as e:
            if attempt >= MAX_ATTEMPTS:
                raise
            first_line = str(e).splitlines()[0] if str(e) else ""
            log.warning("retry %d after %s: %s", attempt, type(e).__name__, first_line)
            # exponential backoff with jitter so competing retries spread out
            time.sleep(min(0.05 * (2 ** attempt), 2.0) * (0.5 + random.random()))


def create_account(conn, name, balance, idem_key=None):
    """Insert an account. With an idempotency key, a repeated call returns
    the account created the first time instead of a second copy."""
    row = conn.execute(
        """
        INSERT INTO accounts (name, balance, idempotency_key)
        VALUES (%s, %s, %s)
        ON CONFLICT (idempotency_key) DO NOTHING
        RETURNING id
        """,
        (name, balance, idem_key),
    ).fetchone()
    if row is not None:
        return {"id": str(row[0]), "duplicated": False}
    row = conn.execute(
        "SELECT id FROM accounts WHERE idempotency_key = %s", (idem_key,)
    ).fetchone()
    return {"id": str(row[0]), "duplicated": True}


def _existing_transfer(conn, idem_key, from_id, to_id, amount):
    row = conn.execute(
        "SELECT id, from_account, to_account, amount FROM transfers "
        "WHERE idempotency_key = %s",
        (idem_key,),
    ).fetchone()
    if row is None:
        return None
    if (str(row[1]), str(row[2]), row[3]) != (str(from_id), str(to_id), amount):
        raise IdempotencyConflict("idempotency key already used for a different transfer")
    return {"id": str(row[0]), "duplicated": True}


def transfer_money(conn, from_id, to_id, amount, idem_key):
    """One atomic, idempotent money transfer.

    The idempotency_key UNIQUE constraint does the exactly-once work: the
    first commit wins; a retried or duplicated call finds the recorded
    transfer and returns it WITHOUT moving money again.
    """
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValueError("amount must be positive")
    if str(from_id) == str(to_id):
        raise ValueError("from_account and to_account must differ")

    # 1. Already applied? Return it (before any balance check, so a resend
    #    of a past transfer never fails with "insufficient funds").
    done = _existing_transfer(conn, idem_key, from_id, to_id, amount)
    if done:
        return done

    # 2. Lock both accounts in a fixed (id) order to avoid deadlocks.
    lo, hi = sorted([str(from_id), str(to_id)])
    rows = conn.execute(
        "SELECT id, balance FROM accounts WHERE id IN (%s, %s) ORDER BY id FOR UPDATE",
        (lo, hi),
    ).fetchall()
    balances = {str(r[0]): r[1] for r in rows}
    missing = [a for a in (str(from_id), str(to_id)) if a not in balances]
    if missing:
        raise AccountNotFound(f"account not found: {missing[0]}")
    if balances[str(from_id)] < amount:
        raise InsufficientFunds("insufficient funds")

    # 3. Record the transfer. If a concurrent request with the same key
    #    committed first, this is a no-op and no money moves.
    row = conn.execute(
        """
        INSERT INTO transfers (idempotency_key, from_account, to_account, amount)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (idempotency_key) DO NOTHING
        RETURNING id
        """,
        (idem_key, str(from_id), str(to_id), amount),
    ).fetchone()
    if row is None:
        return _existing_transfer(conn, idem_key, from_id, to_id, amount)

    # 4. Move the money.
    conn.execute(
        "UPDATE accounts SET balance = balance - %s WHERE id = %s", (amount, str(from_id))
    )
    conn.execute(
        "UPDATE accounts SET balance = balance + %s WHERE id = %s", (amount, str(to_id))
    )
    return {"id": str(row[0]), "duplicated": False}


def list_accounts(conn):
    rows = conn.execute("SELECT id, name, balance FROM accounts ORDER BY created_at").fetchall()
    return [{"id": str(r[0]), "name": r[1], "balance": str(r[2])} for r in rows]


def get_account(conn, account_id):
    r = conn.execute(
        "SELECT id, name, balance FROM accounts WHERE id = %s", (str(account_id),)
    ).fetchone()
    if r is None:
        raise AccountNotFound(f"account not found: {account_id}")
    return {"id": str(r[0]), "name": r[1], "balance": str(r[2])}


def list_transfers(conn, limit=100):
    rows = conn.execute(
        "SELECT id, idempotency_key, from_account, to_account, amount, status "
        "FROM transfers ORDER BY created_at DESC LIMIT %s",
        (limit,),
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "idempotency_key": r[1],
            "from_account": str(r[2]),
            "to_account": str(r[3]),
            "amount": str(r[4]),
            "status": r[5],
        }
        for r in rows
    ]


def count_transfers(conn):
    return conn.execute("SELECT count(*) FROM transfers").fetchone()[0]
