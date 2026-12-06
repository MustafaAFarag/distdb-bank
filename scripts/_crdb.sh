# Sourced by the bash scripts: find the cockroach binary.
# Order: $CRDB -> ./cockroach/cockroach (repo) -> cockroach on PATH.
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
if [ -z "$CRDB" ]; then
  if [ -x "$ROOT/cockroach/cockroach" ]; then CRDB="$ROOT/cockroach/cockroach"
  elif command -v cockroach >/dev/null; then CRDB=cockroach
  else echo "cockroach not found: put CockroachDB v23.1 in ./cockroach/ or on PATH" >&2; exit 1
  fi
fi
DATA=${DATA:-/tmp/crdb}
JOIN=localhost:26257,localhost:26258,localhost:26259
