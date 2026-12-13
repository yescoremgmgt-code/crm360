<#
.SYNOPSIS
  Copy the newest VPS backup (database + uploaded files) down to this laptop.
  Keeps the newest 14 in D:\CRM-Backups (change with -Destination).

    powershell -ExecutionPolicy Bypass -File scripts\vps\pull-backup.ps1
    powershell -ExecutionPolicy Bypass -File scripts\vps\pull-backup.ps1 -Install    (every day at 10 pm, and at sign-in if missed)
#>
param([string]$VpsHost, [string]$Destination = "D:\CRM-Backups", [int]$Keep = 14, [switch]$Install)
. (Join-Path $PSScriptRoot "common.ps1")
$vps = Get-VpsHost $VpsHost

if ($Install) {
    $name = "CoreTeam360 Pull VPS Backup"
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    $action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Destination `"$Destination`""
    $triggers = @((New-ScheduledTaskTrigger -Daily -At "22:00"), (New-ScheduledTaskTrigger -AtLogOn))
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Settings $settings | Out-Null
    Write-Host "Done. The laptop copies the newest VPS backup every day at 10 pm (or when you sign in, if it was off)." -ForegroundColor Green
    return
}

New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$ErrorActionPreference = "Continue"
$latest = (& ssh -o ConnectTimeout=20 "crm@$vps" "ls -1 $AppDir/backups | grep -E '^[0-9]{4}-' | sort | tail -1" 2>$null | Out-String).Trim()
$ErrorActionPreference = "Stop"
if (-not $latest) { throw "Could not reach the VPS or no backup there yet." }
$target = Join-Path $Destination $latest
if (Test-Path (Join-Path $target "coreteam360.dump")) { Write-Host "Newest backup $latest is already on this laptop."; return }
Write-Host "Copying backup $latest from the VPS..."
$code = Invoke-Native "scp" @("-r", "-q", "crm@${vps}:$AppDir/backups/$latest", $Destination)
if ($code -ne 0) { throw "Copy failed." }
Get-ChildItem $Destination -Directory | Where-Object { $_.Name -match '^\d{4}-' } | Sort-Object Name -Descending |
    Select-Object -Skip $Keep | ForEach-Object { Remove-Item -Recurse -Force $_.FullName }
Write-Host "Saved to $target" -ForegroundColor Green
