# Stop all local cockroach nodes started by start_cluster.ps1.
# Windows equivalent of scripts/stop_cluster.sh (which is `pkill -f 'cockroach start'`).
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\stop_cluster.ps1
#         (optionally: -Data D:\crdb   or set $env:DATA)

param(
    [string]$Data = ''
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

if (-not $Data) { $Data = Get-CrdbDataDir }

# Preferred: the pid files start_cluster.ps1 wrote. Precise, and works even if
# several cockroach clusters are running on the machine.
$stopped = 0
foreach ($i in 1..3) {
    $pidFile = Join-Path (Join-Path $Data "node$i") 'cockroach.pid'
    if (-not (Test-Path $pidFile)) { continue }
    $nodePid = (Get-Content $pidFile -TotalCount 1)
    if ($nodePid) { $nodePid = $nodePid.Trim() }
    if (-not $nodePid) { continue }
    $proc = Get-Process -Id $nodePid -ErrorAction SilentlyContinue
    if ($proc) {
        Stop-Process -Id $nodePid -Force -ErrorAction SilentlyContinue
        Write-Host ("stopped node {0} (pid {1})" -f $i, $nodePid)
        $stopped++
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

if ($stopped -eq 0) {
    # No usable pid files (cluster started some other way): find the nodes by
    # their command line instead.
    $procs = @(Get-CimInstance Win32_Process |
        Where-Object { $_.Name -like 'cockroach*' -and $_.CommandLine -like '*--store=*' })
    if ($procs.Count -eq 0) {
        Write-Host 'No cockroach nodes are running.'
        return
    }
    foreach ($p in $procs) {
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host ("stopped cockroach pid {0}" -f $p.ProcessId)
    }
}
