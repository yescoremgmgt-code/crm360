<#
.SYNOPSIS
  Start CoreTeam 360 in the background: backend, frontend and (if set up) the Cloudflare tunnel.

.DESCRIPTION
  Safe to run more than once: anything already running is left alone.
  Logs are written to the logs\ folder of the project.
  Run automatically at Windows sign-in by install-autostart.ps1.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\start-coreteam.ps1
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Logs = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

function Test-Port([int]$Port) {
    return $null -ne (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

# Saved by install-autostart.ps1 -AtBoot: at boot nobody is signed in, so PATH may not have these.
$Saved = @{}
$savedFile = Join-Path $PSScriptRoot "autostart-paths.json"
if (Test-Path $savedFile) {
    try { (Get-Content $savedFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $Saved[$_.Name] = $_.Value } } catch {}
}

function Find-Exe([string]$Name) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    if ($Saved[$Name] -and (Test-Path $Saved[$Name])) { return $Saved[$Name] }
    throw "'$Name' was not found. Is it installed and on PATH?"
}

function Start-Logged([string]$Name, [string]$File, [string[]]$Arguments, [string]$WorkDir) {
    $out = Join-Path $Logs "$Name.log"
    $err = Join-Path $Logs "$Name-error.log"
    foreach ($f in @($out, $err)) {
        if (Test-Path $f) { Move-Item $f "$f.old" -Force }
    }
    Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $WorkDir `
        -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err | Out-Null
    Write-Host "Started $Name (logs: $out)"
}

# 1. Wait for PostgreSQL (its Windows service starts with the PC) -------------
$deadline = (Get-Date).AddMinutes(3)
while (-not (Test-Port 5432) -and (Get-Date) -lt $deadline) {
    Write-Host "Waiting for PostgreSQL..."
    Start-Sleep -Seconds 5
}
if (-not (Test-Port 5432)) { Write-Warning "PostgreSQL is not running on port 5432. The backend will fail until it is." }


# 2. Backend ------------------------------------------------------------------
if (Test-Port 8000) {
    Write-Host "Backend already running."
} else {
    Start-Logged "backend" (Find-Exe "python") `
        @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") `
        (Join-Path $Root "backend")
}

# 3. Frontend (production build, reachable only from this PC / the tunnel) ----
$frontend = Join-Path $Root "frontend"
if (Test-Port 3000) {
    Write-Host "Frontend already running."
} else {
    $npm = Find-Exe "npm.cmd"
    $nodeDir = Split-Path $npm -Parent
    if ($env:Path -notlike "*$nodeDir*") { $env:Path = "$nodeDir;$env:Path" }
    if (-not (Test-Path (Join-Path $frontend ".next\BUILD_ID"))) {
        Write-Host "No production build found - building the frontend (takes a minute)..."
        Push-Location $frontend
        try { & $npm run build; if ($LASTEXITCODE -ne 0) { throw "npm run build failed" } }
        finally { Pop-Location }
    }
    Start-Logged "frontend" $npm @("start", "--", "-H", "127.0.0.1") $frontend
}

# 4. Cloudflare tunnel (only if setup-tunnel.ps1 has been run) ------------------
$config = Join-Path $env:USERPROFILE ".cloudflared\config.yml"
if (-not (Test-Path $config) -and $Saved["cloudflared_config"]) { $config = $Saved["cloudflared_config"] }
if (Test-Path $config) {
    if (Get-Process cloudflared -ErrorAction SilentlyContinue) {
        Write-Host "Tunnel already running."
    } else {
        Start-Logged "tunnel" (Find-Exe "cloudflared") @("tunnel", "--config", "`"$config`"", "run") $Root
    }
} else {
    Write-Host "No tunnel configured yet (run scripts\setup-tunnel.ps1). Local access only: http://localhost:3000"
}
