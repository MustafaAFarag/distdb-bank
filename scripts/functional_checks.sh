#!/usr/bin/env bash
# Functional checks of the REST API with curl (API on localhost:8000).
# Output of the reported run: results/functional_checks.txt

A=http://localhost:8000
ACC=$(curl -s $A/accounts)
F=$(echo "$ACC" | python3 -c "import sys,json;print(json.load(sys.stdin)['accounts'][0]['id'])")
T=$(echo "$ACC" | python3 -c "import sys,json;print(json.load(sys.stdin)['accounts'][1]['id'])")
H='Content-Type: application/json'
t() { echo "\$ $1"; shift; curl -s -w '  -> HTTP %{http_code}\n' "$@"; echo; }
echo "accounts: from=$F to=$T"; echo
t "GET /accounts/{from} (before)" $A/accounts/$F
t "POST /transfers 250, key demo-1" -X POST $A/transfers -H "$H" -H 'Idempotency-Key: demo-1' -d "{\"from_account\":\"$F\",\"to_account\":\"$T\",\"amount\":250}"
t "POST /transfers same request again, key demo-1 (client retry)" -X POST $A/transfers -H "$H" -H 'Idempotency-Key: demo-1' -d "{\"from_account\":\"$F\",\"to_account\":\"$T\",\"amount\":250}"
t "GET /accounts/{from} (after: moved once)" $A/accounts/$F
t "GET /accounts/{to} (after: moved once)" $A/accounts/$T
t "POST /transfers key demo-1 reused with a different amount" -X POST $A/transfers -H "$H" -H 'Idempotency-Key: demo-1' -d "{\"from_account\":\"$F\",\"to_account\":\"$T\",\"amount\":99}"
t "POST /transfers without Idempotency-Key" -X POST $A/transfers -H "$H" -d "{\"from_account\":\"$F\",\"to_account\":\"$T\",\"amount\":1}"
t "POST /transfers more than the balance" -X POST $A/transfers -H "$H" -H 'Idempotency-Key: c-1' -d "{\"from_account\":\"$F\",\"to_account\":\"$T\",\"amount\":999999}"
t "POST /transfers to an unknown account" -X POST $A/transfers -H "$H" -H 'Idempotency-Key: c-2' -d "{\"from_account\":\"$F\",\"to_account\":\"00000000-0000-0000-0000-000000000001\",\"amount\":1}"
t "POST /transfers to the same account" -X POST $A/transfers -H "$H" -H 'Idempotency-Key: c-3' -d "{\"from_account\":\"$F\",\"to_account\":\"$F\",\"amount\":1}"
t "POST /transfers with an invalid id" -o /dev/null -X POST $A/transfers -H "$H" -H 'Idempotency-Key: c-4' -d "{\"from_account\":\"abc\",\"to_account\":\"$T\",\"amount\":1}"
t "POST /accounts negative balance" -o /dev/null -X POST $A/accounts -H "$H" -d '{"name":"x","balance":-5}'
