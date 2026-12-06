"""Cluster helpers shared by the test scripts.

Two things differ between Linux/macOS and Windows, and both live here:
  * where the node data directories are (the scripts must agree with the
    start script: /tmp/crdb on Linux, %TEMP%\\crdb on Windows, or $DATA);
  * how to kill one node without a graceful shutdown.
"""
import os
import subprocess
from pathlib import Path

IS_WINDOWS = os.name == "nt"

# Default data directory, matching scripts/start_cluster.sh and
# scripts/start_cluster.ps1 (both honour the DATA environment variable).
if IS_WINDOWS:
    _default_data = Path(os.environ.get("TEMP", ".")) / "crdb"
else:
    _default_data = Path("/tmp/crdb")
DATA = Path(os.environ.get("DATA") or _default_data)

SQL_PORTS = {1: 26257, 2: 26258, 3: 26259}
HTTP_PORTS = {1: 18080, 2: 18081, 3: 18082}


def node_store(n):
    """Data directory of node n (also how we recognise its process)."""
    return DATA / f"node{n}"


def kill_node(n, quiet=False):
    """Kill node n hard, no graceful drain - that is the point of the demo.

    Linux/macOS: SIGKILL via pkill on the node's --store path.
    Windows:     Stop-Process -Force on the cockroach process whose command
                 line contains the node's --store path.

    Returns True when at least one process was killed.
    """
    store = str(node_store(n))
    if IS_WINDOWS:
        # Single-quoted PS string: only ' needs escaping (doubled).
        store_q = store.replace("'", "''")
        ps = (
            "$p = @(Get-CimInstance Win32_Process | "
            "Where-Object { $_.Name -like 'cockroach*' -and "
            f"$_.CommandLine -like '*{store_q}*' }}); "
            "foreach ($procId in $p) { Stop-Process -Id $procId.ProcessId -Force "
            "-ErrorAction SilentlyContinue }; "
            "if ($p.Count -gt 0) { Write-Output ('killed ' + $p.Count + ' process(es)') }"
        )
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True,
            text=True,
        )
        killed = bool(r.stdout.strip())
        if not quiet:
            detail = r.stdout.strip() or r.stderr.strip() or "no matching process"
            print(f"    kill node {n}: {detail}")
        return killed

    r = subprocess.run(["pkill", "-9", "-f", f"store={store}"], check=False)
    return r.returncode == 0


ROOT = Path(__file__).resolve().parent.parent


def restart_node(n):
    """Start node n again with the same start script (it rejoins the cluster)."""
    if IS_WINDOWS:
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "scripts" / "start_cluster.ps1"), "-Node", str(n)]
    else:
        cmd = ["bash", str(ROOT / "scripts" / "start_cluster.sh"), str(n)]
    # Output goes to a file, not a pipe: the node runs on in the background
    # and would hold a pipe open forever.
    with open(DATA / f"restart-node{n}.log", "w") as out:
        return subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT)


def node_liveness():
    """{node_id: is_live} for every node, as the cluster itself sees it."""
    import psycopg

    hosts = ",".join(f"localhost:{p}" for p in SQL_PORTS.values())
    dsn = f"postgresql://root@{hosts}/bank?sslmode=disable"
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        rows = conn.execute(
            "SELECT node_id, is_live FROM crdb_internal.gossip_nodes ORDER BY node_id"
        ).fetchall()
    return {r[0]: r[1] for r in rows}


def leaseholders_per_node():
    """How many ranges of the bank database each node is leaseholder for."""
    import psycopg

    hosts = ",".join(f"localhost:{p}" for p in SQL_PORTS.values())
    dsn = f"postgresql://root@{hosts}/bank?sslmode=disable"
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        rows = conn.execute(
            "SELECT lease_holder, count(*) FROM "
            "[SHOW RANGES FROM DATABASE bank WITH DETAILS] GROUP BY 1 ORDER BY 1"
        ).fetchall()
    return {r[0]: r[1] for r in rows}


def under_replicated_ranges():
    """Ranges that do not yet have a replica on all 3 nodes."""
    import psycopg

    hosts = ",".join(f"localhost:{p}" for p in SQL_PORTS.values())
    dsn = f"postgresql://root@{hosts}/bank?sslmode=disable"
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        return conn.execute(
            "SELECT count(*) FROM crdb_internal.ranges_no_leases "
            "WHERE array_length(replicas, 1) < 3"
        ).fetchone()[0]


def wait_fully_replicated(timeout_s=300):
    """Block until every range has 3 replicas.

    Right after `cockroach init` the cluster is still copying ranges to the
    other nodes. A range whose only replica sits on the node we kill becomes
    unavailable, so the failover demo must wait for this first.
    """
    import time

    deadline = time.time() + timeout_s
    while True:
        n = under_replicated_ranges()
        if n == 0:
            return
        if time.time() > deadline:
            raise RuntimeError(f"{n} ranges still under-replicated after {timeout_s}s")
        print(f"(waiting: {n} ranges not yet on all 3 nodes)", flush=True)
        time.sleep(5)
