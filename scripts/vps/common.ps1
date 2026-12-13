# Shared by the laptop -> VPS scripts. Windows PowerShell 5.1.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)    # ...\coreteam360 (this file is in scripts\vps)
$CfgFile = Join-Path $PSScriptRoot "vps.json"
$AppDir = "/opt/coreteam360"

function Get-VpsHost([string]$NewHost) {
    if ($NewHost) {
        @{ Host = $NewHost } | ConvertTo-Json | Set-Content -Path $CfgFile -Encoding ascii
        return $NewHost
    }
    if (Test-Path $CfgFile) { return (Get-Content $CfgFile -Raw | ConvertFrom-Json).Host }
    throw "First time: add -VpsHost <VPS IP address>, e.g.  -VpsHost 72.61.10.20"
}

# Run a native program; its stderr is shown but does not stop the script. Returns the exit code.
function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    $ErrorActionPreference = "Continue"
    & $Exe @Arguments 2>&1 | ForEach-Object { Write-Host "  $_" }
    return $LASTEXITCODE
}

function Invoke-Vps([string]$VpsHost, [string]$Command) {
    return (Invoke-Native "ssh" @("-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=20", "crm@$VpsHost", $Command))
}
