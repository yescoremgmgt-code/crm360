<#
.SYNOPSIS
  Create a permanent Cloudflare Tunnel for CoreTeam 360 (one-time).

.DESCRIPTION
  Uses only a free Cloudflare account and a domain added to Cloudflare.
  No Zero Trust dashboard and no payment details are needed.

  1. Opens a browser so you can authorise cloudflared for your domain (first time only).
  2. Creates a tunnel called "coreteam360" (or reuses it).
  3. Points your chosen address (e.g. crm.ycecoreteam.dpdns.org) at the tunnel.
  4. Writes %USERPROFILE%\.cloudflared\config.yml, used by start-coreteam.ps1.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\setup-tunnel.ps1 -Hostname crm.ycecoreteam.dpdns.org
#>
param(
    [Parameter(Mandatory = $true)][string]$Hostname,
    [string]$TunnelName = "coreteam360"
)
$ErrorActionPreference = "Stop"

$Hostname = $Hostname.Trim().ToLower() -replace '^https?://', '' -replace '/.*$', ''

$cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
if (-not $cmd) { throw "cloudflared is not installed. Run:  winget install --id Cloudflare.cloudflared  then open a NEW window." }
$cf = $cmd.Source
$dir = Join-Path $env:USERPROFILE ".cloudflared"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

# cloudflared prints notices (like "your version is outdated") on the error stream.
# Windows PowerShell would treat those as fatal errors, so run it with errors relaxed
# and judge success only by its exit code.
function Invoke-Cf {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $cf @args 2>&1 | ForEach-Object { Write-Host "$_" } }
    finally { $ErrorActionPreference = $old }
}

# 1. Authorise (creates cert.pem) ---------------------------------------------
if (-not (Test-Path (Join-Path $dir "cert.pem"))) {
    Write-Host ""
    Write-Host "A browser window will open. Log in to Cloudflare, click your domain, then click Authorize."
    Write-Host ""
    Invoke-Cf tunnel login
    if ($LASTEXITCODE -ne 0) { throw "Cloudflare login failed." }
}

function Get-Tunnel {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $raw = (& $cf tunnel list --output json 2>$null | Out-String).Trim() }
    finally { $ErrorActionPreference = $old }
    if (-not $raw -or $raw -eq "null") { return $null }
    return ($raw | ConvertFrom-Json) | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
}

# 2. Create or reuse the tunnel ----------------------------------------------
$tunnel = Get-Tunnel
if (-not $tunnel) {
    Write-Host "Creating tunnel '$TunnelName'..."
    Invoke-Cf tunnel create $TunnelName
    if ($LASTEXITCODE -ne 0) { throw "Could not create the tunnel." }
    $tunnel = Get-Tunnel
}
if (-not $tunnel) { throw "Tunnel '$TunnelName' was not found after creation." }
$id = $tunnel.id
$cred = Join-Path $dir "$id.json"
if (-not (Test-Path $cred)) {
    throw "Credentials file $cred is missing (the tunnel was probably created on another PC). Run:  cloudflared tunnel delete $TunnelName  and then this script again."
}

# 3. DNS record for the address -------------------------------------------------
Write-Host "Pointing $Hostname at the tunnel..."
Invoke-Cf tunnel route dns --overwrite-dns $TunnelName $Hostname
if ($LASTEXITCODE -ne 0) { throw "Could not create the DNS record. Check that the domain is Active in Cloudflare." }

# 4. Config file -----------------------------------------------------------------
$config = @"
tunnel: $id
credentials-file: '$cred'
ingress:
  # Live chat updates (WebSocket) go straight to the backend.
  - hostname: $Hostname
    path: ^/api/ws
    service: http://localhost:8000
  - hostname: $Hostname
    service: http://localhost:3000
  - service: http_status:404
"@
Set-Content -Path (Join-Path $dir "config.yml") -Value $config -Encoding ascii

# 5. Allow live updates from the new address ------------------------------------
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) "backend\.env"
if (Test-Path $envFile) {
    $origin = "https://$Hostname"
    $lines = @(Get-Content $envFile)
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '^\s*WS_ALLOWED_ORIGINS\s*=(.*)$') {
            $found = $true
            $list = @($Matches[1].Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            if ($list -notcontains $origin) { $list += $origin }
            $lines[$i] = "WS_ALLOWED_ORIGINS=" + ($list -join ",")
        }
    }
    if (-not $found) {
        $lines += "WS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,$origin"
    }
    # Public address used by the Claude connection (Settings -> Claude connection).
    $lines = @($lines | Where-Object { $_ -notmatch '^\s*PUBLIC_BASE_URL\s*=' })
    $lines += "PUBLIC_BASE_URL=$origin"
    Set-Content -Path $envFile -Value $lines -Encoding ascii
    Write-Host "Updated WS_ALLOWED_ORIGINS and PUBLIC_BASE_URL in backend\.env (restart CoreTeam 360 to apply)."
}

Write-Host ""
Write-Host "Done. Your address: https://$Hostname"
Write-Host "Start everything with:  powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1"
