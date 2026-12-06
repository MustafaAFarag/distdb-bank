# One-shot Windows setup: CockroachDB v23.1.28 binary + Python venv + packages.
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
#
# What it does:
#   1. downloads cockroach-v23.1.28.windows-6.2-amd64.zip (~140 MB) from
#      binaries.cockroachdb.com and unpacks it into .\cockroach\
#      (so you get .\cockroach\cockroach.exe and .\cockroach\lib\)
#   2. creates .venv\ and installs requirements.txt into it
#   3. prints the next commands
# Safe to re-run: each step is skipped if it is already done.

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$version = 'v23.1.28'
$zipName = "cockroach-$version.windows-6.2-amd64.zip"
$url = "https://binaries.cockroachdb.com/$zipName"
$dest = Join-Path $root 'cockroach'

if (Test-Path (Join-Path $dest 'cockroach.exe')) {
    Write-Host "cockroach.exe already present in $dest - skipping download"
} else {
    $tmp = Join-Path $env:TEMP $zipName
    Write-Host "downloading $url (~140 MB, one time)"
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
    Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
    $ex = Join-Path $env:TEMP "crdb-extract-$version"
    if (Test-Path $ex) { Remove-Item -Recurse -Force $ex }
    Expand-Archive -Path $tmp -DestinationPath $ex -Force
    $inner = Get-ChildItem $ex -Directory | Select-Object -First 1
    if (-not $inner) { throw "unexpected archive layout: no top-level folder in $zipName" }
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Copy-Item -Path (Join-Path $inner.FullName '*') -Destination $dest -Recurse -Force
    Remove-Item -Recurse -Force $ex
    Remove-Item -Force $tmp
    Write-Host "unpacked to $dest"
}

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    # 'python' if it is on PATH, otherwise the 'py' launcher that the
    # python.org installer always adds.
    $launcher = $null
    foreach ($candidate in @('python', 'py')) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd) { $launcher = $cmd.Source; break }
    }
    if (-not $launcher) {
        throw 'Python not found on PATH. Install Python 3.10+ from python.org, tick "Add python.exe to PATH", then re-run.'
    }
    Write-Host "creating .venv with $launcher"
    & $launcher -m venv (Join-Path $root '.venv')
    if (-not (Test-Path $python)) { throw 'python -m venv failed (no .venv\Scripts\python.exe). Check the Python install and re-run.' }
}
& $python -m pip install --upgrade pip --quiet
& $python -m pip install -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit $LASTEXITCODE)" }

& (Join-Path $dest 'cockroach.exe') version

Write-Host ''
Write-Host 'Setup done. Next, in this window:'
Write-Host '  .\.venv\Scripts\Activate.ps1'
Write-Host '  powershell -ExecutionPolicy Bypass -File scripts\start_cluster.ps1'
Write-Host '  powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1'
Write-Host '  uvicorn app.main:app --port 8000'
Write-Host 'and in a second window (activate .venv there too): the test commands from README.md'
