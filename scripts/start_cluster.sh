#!/usr/bin/env bash
# Start the local 3-node CockroachDB v23.1 cluster (insecure, for development).
#   bash scripts/start_cluster.sh      # all 3 nodes + first-time init
#   bash scripts/start_cluster.sh 1    # (re)start only node 1, e.g. after the failover demo
set -e
. "$(dirname "$0")/_crdb.sh"

start_node() {
  local i=$1
  mkdir -p "$DATA/node$i"
  "$CRDB" start --insecure \
    --store="$DATA/node$i" \
    --listen-addr=localhost:$((26256 + i)) \
    --http-addr=localhost:$((18079 + i)) \
    --join=$JOIN \
    --cache=64MiB --max-sql-memory=64MiB \
    --background
  echo "node $i up: sql localhost:$((26256 + i)), DB Console http://localhost:$((18079 + i))"
}

if [ -n "$1" ]; then
  start_node "$1"
else
  # --background returns only once a node is ready, and on a brand-new
  # cluster that needs `cockroach init`: so start the three in parallel,
  # then init, then wait for them.
  for i in 1 2 3; do start_node "$i" & done
  sleep 2
  # First boot only; on a restart this says "already initialized" (harmless).
  "$CRDB" init --insecure --host=localhost:26257 2>/dev/null || true
  wait
fi
sleep 3
"$CRDB" node status --insecure --host=localhost:26258
