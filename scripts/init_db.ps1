# Apply the schema and seed demo accounts.
# Windows equivalent of scripts/init_db.sh.
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1
#         (run start_cluster.ps1 first)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$crdb = Resolve-Cockroach
$root = Split-Path $PSScriptRoot -Parent
$schema = Join-Path $root 'schema.sql'
$seed = Join-Path $PSScriptRoot 'seed.sql'

# PowerShell has no `<` input redirection, so pass the .sql files with --file.
& $crdb sql --insecure --host=localhost:26257 --file=$schema
if ($LASTEXITCODE -ne 0) { throw "schema.sql failed (exit $LASTEXITCODE)" }

& $crdb sql --insecure --host=localhost:26257 -d bank --file=$seed
if ($LASTEXITCODE -ne 0) { throw "seed.sql failed (exit $LASTEXITCODE)" }
