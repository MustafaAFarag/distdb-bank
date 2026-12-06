"""REST API for the distributed bank (FastAPI).

Every response carries X-Serving-Node: the CockroachDB node that ran the
request's transaction (read on the same connection), so the load test can
show how requests spread over the cluster.
"""
import logging
from decimal import Decimal
from typing import Optional
from uuid import UUID

import psycopg
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import db

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Distributed Bank (CockroachDB)")


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    balance: Decimal = Field(default=Decimal("0"), ge=0, max_digits=19, decimal_places=4)


class TransferIn(BaseModel):
    from_account: UUID
    to_account: UUID
    amount: Decimal = Field(gt=0, max_digits=19, decimal_places=4)


# --- error mapping: app errors become 4xx, a dead cluster becomes 503 -------

def _error(status, message):
    return JSONResponse(status_code=status, content={"detail": message})


@app.exception_handler(db.AccountNotFound)
def _not_found(_: Request, e: Exception):
    return _error(404, str(e))


@app.exception_handler(db.InsufficientFunds)
def _no_funds(_: Request, e: Exception):
    return _error(400, str(e))


@app.exception_handler(db.IdempotencyConflict)
def _idem_conflict(_: Request, e: Exception):
    return _error(409, str(e))


@app.exception_handler(ValueError)
def _bad_value(_: Request, e: Exception):
    return _error(422, str(e))


@app.exception_handler(psycopg.IntegrityError)
def _integrity(_: Request, e: Exception):
    return _error(422, f"constraint violated: {str(e).splitlines()[0]}")


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg.InterfaceError)
def _cluster_down(_: Request, e: Exception):
    # Only reached after every retry failed: no live node could serve us.
    return _error(503, "database unavailable, retries exhausted")


def _run(response: Response, fn):
    result, attempts, node = db.run_with_retry(fn)
    response.headers["X-Serving-Node"] = str(node)
    response.headers["X-Attempts"] = str(attempts)
    return result, attempts, node


# --- endpoints ---------------------------------------------------------------

@app.get("/health")
def health(response: Response):
    _, _, node = _run(response, lambda conn: None)
    return {"status": "ok", "serving_node": node}


@app.post("/accounts", status_code=201)
def create_account(
    body: AccountIn,
    response: Response,
    idempotency_key: Optional[str] = Header(None),
):
    result, attempts, node = _run(
        response,
        lambda conn: db.create_account(conn, body.name, body.balance, idempotency_key),
    )
    if result["duplicated"]:
        response.status_code = 200
    return {**result, "retries": attempts - 1, "serving_node": node}


@app.get("/accounts")
def list_accounts(response: Response):
    accounts, _, node = _run(response, db.list_accounts)
    return {"accounts": accounts, "count": len(accounts), "serving_node": node}


@app.get("/accounts/{account_id}")
def get_account(account_id: UUID, response: Response):
    account, _, node = _run(response, lambda conn: db.get_account(conn, account_id))
    return {**account, "serving_node": node}


@app.post("/transfers", status_code=201)
def create_transfer(
    body: TransferIn,
    response: Response,
    idempotency_key: Optional[str] = Header(None),
):
    if not idempotency_key:
        raise HTTPException(400, "Idempotency-Key header is required")
    result, attempts, node = _run(
        response,
        lambda conn: db.transfer_money(
            conn, body.from_account, body.to_account, body.amount, idempotency_key
        ),
    )
    if result["duplicated"]:
        response.status_code = 200
    return {
        **result,
        "idempotency_key": idempotency_key,
        "retries": attempts - 1,  # transaction retries actually performed
        "serving_node": node,
    }


@app.get("/transfers")
def list_transfers(response: Response, limit: int = 100):
    limit = max(1, min(limit, 1000))
    (rows, total), _, node = _run(
        response, lambda conn: (db.list_transfers(conn, limit), db.count_transfers(conn))
    )
    return {"transfers": rows, "shown": len(rows), "total": total, "serving_node": node}
