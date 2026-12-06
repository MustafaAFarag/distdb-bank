#!/usr/bin/env bash
# Stop all local cockroach nodes (graceful SIGTERM, then wait up to 20 s).
pkill -f '[c]ockroach start' || { echo "no cockroach nodes running"; exit 0; }
for _ in $(seq 20); do
  pgrep -f '[c]ockroach start' >/dev/null || { echo "cluster stopped"; exit 0; }
  sleep 1
done
echo "nodes still draining after 20 s; force-killing" >&2
pkill -9 -f '[c]ockroach start' || true
