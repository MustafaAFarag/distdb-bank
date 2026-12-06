# Start a 3-node local CockroachDB v23.1 cluster on Windows (insecure, dev only).
# Windows equivalent of scripts/start_cluster.sh.
#
# `cockroach start --background` does not exist on Windows, so each node is
# launched with Start-Process (hidden window) and logs to <data>\nodeN.log /
# <data>\nodeN.log.err. The node's pid is written to <store>\cockroach.pid so
# you can also stop it by hand with:  taskkill /PID <pid> /F
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start_cluster.ps1
#         (optionally: -Data D:\crdb   or set $env:DATA)
#         -Node 1   (re)starts only node 1, e.g. after the failover demo

param(
    [string]$Data = '',
    [int]$Node = 0
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

if (-not $Data) { $Data = Get-CrdbDataDir }

$crdb = Resolve-Cockroach
$join = 'localhost:26257,localhost:26258,localhost:26259'
New-Item -ItemType Directory -Force -Path $Data | Out-Null

$nodes = @()
$which = if ($Node -gt 0) { @($Node) } else { 1..3 }
foreach ($i in $which) {
    $sqlPort  = 26256 + $i
    $httpPort = 18079 + $i
    $store    = Join-Path $Data "node$i"
    New-Item -ItemType Directory -Force -Path $store | Out-Null
    $outLog   = Join-Path $Data "node$i.log"
    $errLog   = Join-Path $Data "node$i.log.err"

    $crdbArgs = @(
        'start',
        '--insecure',
        "--store=$store",
        "--listen-addr=localhost:$sqlPort",
        "--http-addr=localhost:$httpPort",
        "--join=$join",
        '--cache=64MiB',
        '--max-sql-memory=64MiB'
    )

    # Splat so -WindowStyle is only passed on Windows (it is a Windows-only
    # parameter; PowerShell 7 on Linux/macOS rejects it).
    $startArgs = @{
        FilePath               = $crdb
        ArgumentList           = @(Format-ProcessArgs $crdbArgs)
        PassThru               = $true
        RedirectStandardOutput = $outLog
        RedirectStandardError  = $errLog
    }
    if ($env:OS -eq 'Windows_NT') { $startArgs['WindowStyle'] = 'Hidden' }
    $proc = Start-Process @startArgs
    Set-Content -Path (Join-Path $store 'cockroach.pid') -Value $proc.Id
    Write-Host ("node {0} starting (pid {1}, sql localhost:{2}, ui http://localhost:{3})" -f $i, $proc.Id, $sqlPort, $httpPort)
    $nodes += [pscustomobject]@{ Node = $i; Proc = $proc; ErrLog = $errLog }
}

# Give the nodes a few seconds, then fail loudly if one died on the spot
# (usually a port already in use).
Start-Sleep -Seconds 5
foreach ($n in $nodes) {
    if ($n.Proc.HasExited) {
        Write-Host ("node {0} exited immediately. Last lines of {1}:" -f $n.Node, $n.ErrLog) -ForegroundColor Red
        Get-Content $n.ErrLog -Tail 20 -ErrorAction SilentlyContinue
        throw ("node {0} failed to start" -f $n.Node)
    }
}

# First boot only: initialise the cluster. On a restart of an existing cluster
# this prints "cluster has already been initialized" - expected, ignore it.
if ($Node -eq 0) {
    & $crdb init --insecure --host=localhost:26257 2>&1 | Out-String | Write-Host
}
Start-Sleep -Seconds 3
& $crdb node status --insecure --host=localhost:26258
if ($LASTEXITCODE -ne 0) { throw "cockroach node status failed (exit $LASTEXITCODE)" }
