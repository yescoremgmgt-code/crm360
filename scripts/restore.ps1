<#
.SYNOPSIS
  Restore a CoreTeam 360 backup created by backup.ps1.

.DESCRIPTION
  WARNING: replaces ALL current data in the database (and storage folder if
  -IncludeFiles is given). Stop the backend first.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -Backup .\backups\2026-11-07_210000
  powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -Backup .\backups\2026-11-07_210000 -IncludeFiles
#>
param(
    [Parameter(Mandatory = $true)][string]$Backup,
    [switch]$IncludeFiles
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$dump = Join-Path $Backup "coreteam360.dump"
if (-not (Test-Path $dump)) { throw "No coreteam360.dump in $Backup" }

$envFile = Join-Path $Root "backend\.env"
$line = Get-Content $envFile | Where-Object { $_ -match '^\s*DATABASE_URL\s*=' } | Select-Object -First 1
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
$pgRestore = Find-PgTool "pg_restore"

$answer = Read-Host "This will REPLACE all data in database '$pgDb'. Type YES to continue"
if ($answer -ne "YES") { Write-Host "Cancelled."; exit 1 }

$env:PGPASSWORD = $pgPass
try {
    # --clean drops existing objects first; --if-exists avoids errors on a fresh DB.
    & $pgRestore --host $pgHost --port $pgPort --username $pgUser --dbname $pgDb `
        --clean --if-exists --no-owner --single-transaction $dump
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed with exit code $LASTEXITCODE" }
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
Write-Host "Database restored from $dump"

if ($IncludeFiles) {
    $zip = Join-Path $Backup "storage.zip"
    if (Test-Path $zip) {
        $storage = Join-Path $Root "storage"
        Get-ChildItem $storage -Exclude ".gitkeep" | Remove-Item -Recurse -Force
        Expand-Archive -Path $zip -DestinationPath $storage -Force
        Write-Host "Files restored to $storage"
    } else {
        Write-Host "No storage.zip in this backup (no files had been uploaded)."
    }
}
