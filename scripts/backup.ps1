<#
.SYNOPSIS
  Back up the CoreTeam 360 database and uploaded files.

.DESCRIPTION
  Creates backups\<timestamp>\ containing:
    coreteam360.dump   PostgreSQL custom-format dump (restore with restore.ps1)
    storage.zip        all uploaded task files
  Keeps the newest -Keep backups (default 14) and deletes older ones.

  Reads the connection from backend\.env (DATABASE_URL). Requires pg_dump on PATH
  (installed with PostgreSQL: C:\Program Files\PostgreSQL\16\bin).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1
#>
param(
    [int]$Keep = 14,
    [string]$Destination = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Destination) { $Destination = Join-Path $Root "backups" }

# --- Read DATABASE_URL from backend\.env ------------------------------------
$envFile = Join-Path $Root "backend\.env"
if (-not (Test-Path $envFile)) { throw "backend\.env not found" }
$line = Get-Content $envFile | Where-Object { $_ -match '^\s*DATABASE_URL\s*=' } | Select-Object -First 1
if (-not $line) { throw "DATABASE_URL missing in backend\.env" }
$url = ($line -split '=', 2)[1].Trim()
if ($url -notmatch '^postgresql(\+\w+)?://(?<user>[^:]+):(?<pass>[^@]*)@(?<host>[^:/]+)(:(?<port>\d+))?/(?<db>[^?]+)') {
    throw "Could not parse DATABASE_URL"
}
$pgUser = [uri]::UnescapeDataString($Matches.user)
$pgPass = [uri]::UnescapeDataString($Matches.pass)
$pgHost = $Matches.host
$pgPort = if ($Matches.port) { $Matches.port } else { "5432" }
$pgDb   = $Matches.db

function Find-PgTool([string]$Name) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\$Name.exe" -ErrorAction SilentlyContinue |
        Sort-Object { [int]($_.Directory.Parent.Name -replace '\D', '') } -Descending | Select-Object -First 1
    if ($found) { return $found.FullName }
    throw "$Name not found. Is PostgreSQL installed in C:\Program Files\PostgreSQL?"
}
$pgDump = Find-PgTool "pg_dump"

# --- Create backup -----------------------------------------------------------
$stamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$target = Join-Path $Destination $stamp
New-Item -ItemType Directory -Force -Path $target | Out-Null

$env:PGPASSWORD = $pgPass
try {
    & $pgDump --host $pgHost --port $pgPort --username $pgUser --format custom `
        --no-owner --file (Join-Path $target "coreteam360.dump") $pgDb
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

$storage = Join-Path $Root "storage"
$files = Get-ChildItem -Path $storage -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne ".gitkeep" }
if ($files) {
    Compress-Archive -Path (Join-Path $storage "*") -DestinationPath (Join-Path $target "storage.zip") -Force
}

Write-Host "Backup created: $target"

# --- Rotate ------------------------------------------------------------------
Get-ChildItem -Path $Destination -Directory |
    Sort-Object Name -Descending |
    Select-Object -Skip $Keep |
    ForEach-Object { Remove-Item $_.FullName -Recurse -Force; Write-Host "Removed old backup $($_.Name)" }
