<#
.SYNOPSIS
  From the laptop: put the VPS back on the version it ran before the last update.
    powershell -ExecutionPolicy Bypass -File scripts\vps\rollback-vps.ps1
#>
param([string]$VpsHost)
. (Join-Path $PSScriptRoot "common.ps1")
$vps = Get-VpsHost $VpsHost
$a = Read-Host "Put the VPS back on the previous version? Type YES"
if ($a -ne "YES") { Write-Host "Cancelled."; return }
$code = Invoke-Vps $vps "bash $AppDir/deploy/vps/rollback.sh"
if ($code -ne 0) { throw "Rollback reported a problem (see above)." }
