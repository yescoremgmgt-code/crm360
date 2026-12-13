<#
.SYNOPSIS
  Make CoreTeam 360 start automatically when you sign in to Windows,
  restart anything that stops, and back up the database every day at 9 pm.

.DESCRIPTION
  Creates two Windows Task Scheduler tasks for the current user:
    "CoreTeam360 Start"   - runs start-coreteam.ps1 30 seconds after sign-in
    "CoreTeam360 Backup"  - runs backup.ps1 daily at 21:00 (if the PC is on)
    "CoreTeam360 Watchdog"- re-runs start-coreteam.ps1 every 10 minutes; it only
                            starts the parts (backend, website, tunnel) that stopped
  Run once from an Administrator window. Remove with -Remove.

  -AtBoot (recommended for the office server PC):
    Starts everything when Windows boots, even if nobody signs in, after a
    restart, a power cut or Windows updates. The tasks run as your Windows user
    ("run whether user is logged on or not", no password stored). It also
    turns off Windows "Fast startup", because with it on, Shut down -> power on
    is not a real boot and the boot task would not run.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1 -AtBoot
  powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1 -Remove
#>
param([switch]$Remove, [switch]$AtBoot)
$ErrorActionPreference = "Stop"

$names = @("CoreTeam360 Start", "CoreTeam360 Backup", "CoreTeam360 Watchdog")
if ($Remove) {
    foreach ($n in $names) { Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue }
    Write-Host "Automatic start and backup removed."
    return
}

$user = "$env:USERDOMAIN\$env:USERNAME"
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($AtBoot) {
    if (-not $isAdmin) { throw "Open PowerShell or cmd with 'Run as administrator' and run this again." }
    # At boot nobody is signed in, so save where python, npm and cloudflared are now.
    $paths = [ordered]@{}
    foreach ($n in @("python", "npm.cmd", "cloudflared")) {
        $c = Get-Command $n -ErrorAction SilentlyContinue
        if ($c) { $paths[$n] = $c.Source } elseif ($n -ne "cloudflared") { throw "'$n' was not found. Is it installed?" }
    }
    $cfg = Join-Path $env:USERPROFILE ".cloudflared\config.yml"
    if (Test-Path $cfg) { $paths["cloudflared_config"] = $cfg } else { Write-Warning "No tunnel config found at $cfg (run setup-tunnel.ps1 first)." }
    $paths | ConvertTo-Json | Set-Content -Path (Join-Path $PSScriptRoot "autostart-paths.json") -Encoding ascii
    # Turn off Fast startup so Shut down -> power on is a real boot.
    Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power" -Name HiberbootEnabled -Value 0 -Type DWord
}
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)

function Get-Action([string]$Script) {
    $path = Join-Path $PSScriptRoot $Script
    return New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$path`""
}

if ($AtBoot) {
    # Runs as you, whether or not you are signed in (S4U: no password is stored).
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Highest
    $boot = New-ScheduledTaskTrigger -AtStartup
    $boot.Delay = "PT1M"
    Register-ScheduledTask -TaskName $names[0] -Action (Get-Action "start-coreteam.ps1") -Trigger $boot `
        -Settings $settings -Principal $principal -Force | Out-Null
} else {
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $user
    $logon.Delay = "PT30S"
    Register-ScheduledTask -TaskName $names[0] -Action (Get-Action "start-coreteam.ps1") -Trigger $logon `
        -Settings $settings -User $user -Force | Out-Null
}

$daily = New-ScheduledTaskTrigger -Daily -At "21:00"
if ($AtBoot) {
    Register-ScheduledTask -TaskName $names[1] -Action (Get-Action "backup.ps1") -Trigger $daily `
        -Settings $settings -Principal $principal -Force | Out-Null
} else {
    Register-ScheduledTask -TaskName $names[1] -Action (Get-Action "backup.ps1") -Trigger $daily `
        -Settings $settings -User $user -Force | Out-Null
}

$every = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(5)) `
    -RepetitionInterval (New-TimeSpan -Minutes 10)
$watchSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
if ($AtBoot) {
    Register-ScheduledTask -TaskName $names[2] -Action (Get-Action "start-coreteam.ps1") -Trigger $every `
        -Settings $watchSettings -Principal $principal -Force | Out-Null
} else {
    Register-ScheduledTask -TaskName $names[2] -Action (Get-Action "start-coreteam.ps1") -Trigger $every `
        -Settings $watchSettings -User $user -Force | Out-Null
}

Write-Host "Done:"
if ($AtBoot) {
    Write-Host "  - Yes Print CRM 360 (backend, website and Cloudflare tunnel) starts 1 minute after Windows boots."
    Write-Host "    Nobody needs to sign in. Windows 'Fast startup' is now off."
} else {
    Write-Host "  - Yes Print CRM 360 will start 30 seconds after $user signs in to Windows."
}
Write-Host "  - Every 10 minutes anything that stopped is started again."
Write-Host "  - The database will be backed up daily at 9 pm into the backups folder."
