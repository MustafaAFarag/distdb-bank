# Shared helpers for the Windows (PowerShell) scripts.
# Dot-source it at the top of a script:  . "$PSScriptRoot\_common.ps1"

function Resolve-Cockroach {
    # Order: $env:CRDB (path or command name) -> <repo>\cockroach\cockroach.exe
    #        -> cockroach.exe on PATH.
    if ($env:CRDB) {
        if (Test-Path $env:CRDB) { return (Resolve-Path $env:CRDB).Path }
        $c = Get-Command $env:CRDB -ErrorAction SilentlyContinue
        if ($c) { return $c.Source }
        throw "CRDB is set to '$env:CRDB' but no such executable was found."
    }
    $root = Split-Path $PSScriptRoot -Parent
    $local = Join-Path (Join-Path $root 'cockroach') 'cockroach.exe'
    if (Test-Path $local) { return (Resolve-Path $local).Path }
    $cmd = Get-Command cockroach.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw 'cockroach.exe not found. Run scripts\setup_windows.ps1 first (it downloads CockroachDB v23.1.28 into .\cockroach\), or put the CockroachDB folder on PATH.'
}

function Get-CrdbDataDir {
    # Same variable name as the bash scripts. Linux default is /tmp/crdb;
    # on Windows we default to %TEMP%\crdb.
    if ($env:DATA) { return $env:DATA }
    return (Join-Path $env:TEMP 'crdb')
}

function Format-ProcessArgs {
    # Start-Process joins -ArgumentList items with spaces and does NOT quote
    # them, so an argument containing a space (very likely: a repo or data
    # path under "C:\Users\Some Name\...") would be split in two by the
    # child process. Quote those items ourselves.
    param([string[]]$Items)
    foreach ($item in $Items) {
        if ($item -match '[\s"]') { '"{0}"' -f ($item -replace '"', '\"') }
        else { $item }
    }
}
