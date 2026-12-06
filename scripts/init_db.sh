#!/usr/bin/env bash
# Apply the schema and seed demo accounts.
set -e
. "$(dirname "$0")/_crdb.sh"
"$CRDB" sql --insecure --host=localhost:26257 --file="$ROOT/schema.sql"
"$CRDB" sql --insecure --host=localhost:26257 -d bank --file="$ROOT/scripts/seed.sql"
