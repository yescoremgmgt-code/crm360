<#
.SYNOPSIS
  From the laptop: put a new CRM version on GitHub and install it on the VPS. One command.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\vps\update-vps.ps1 -Zip "%USERPROFILE%\Downloads\coreteam360-v2.62.0.zip"
      unpacks the zip into this folder, saves it to GitHub, then updates the VPS
  powershell -ExecutionPolicy Bypass -File scripts\vps\update-vps.ps1
      no zip: just makes the VPS install whatever is newest on GitHub
  First time only, add:  -VpsHost <VPS IP address>
#>
param([string]$Zip, [string]$VpsHost)
. (Join-Path $PSScriptRoot "common.ps1")
$vps = Get-VpsHost $VpsHost

if ($Zip) {
    if (-not (Test-Path $Zip)) { throw "Zip not found: $Zip" }
    $tmp = Join-Path $env:TEMP ("ct360-" + (Get-Date -Format "yyyyMMddHHmmss"))
    Write-Host "1/3  Unpacking $(Split-Path -Leaf $Zip)..." -ForegroundColor Cyan
    Expand-Archive -Path $Zip -DestinationPath $tmp -Force
    $src = Get-ChildItem -Path $tmp -Directory -Recurse -Filter "coreteam360" |
        Where-Object { Test-Path (Join-Path $_.FullName "backend\app") } | Select-Object -First 1
    if (-not $src) { throw "This zip does not contain a coreteam360 folder." }
    $ErrorActionPreference = "Continue"
    & robocopy $src.FullName $Root /MIR /NFL /NDL /NJH /NJS /NP /XF ".env" "vps.json" "autostart-paths.json" "next-env.d.ts" "*.keystore" "*.jks" "*.apk" "assetlinks.json" `
        /XD "node_modules" ".next" "storage" "backups" "logs" ".venv" "__pycache__" ".git" "signing"  | Out-Null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    if ($rc -ge 8) { throw "Copying files failed (robocopy code $rc)." }

    Write-Host "2/3  Saving to GitHub..." -ForegroundColor Cyan
    $ver = (Get-Content (Join-Path $Root "frontend\package.json") -Raw | ConvertFrom-Json).version
    Push-Location $Root
    try {
        Invoke-Native "git" @("add", "-A") | Out-Null
        $ErrorActionPreference = "Continue"
        & git diff --cached --quiet
        $nothing = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = "Stop"
        if ($nothing) {
            Write-Host "  (no file changes - already on GitHub)"
        } else {
            if ((Invoke-Native "git" @("commit", "-q", "-m", "v$ver")) -ne 0) { throw "git commit failed." }
        }
        if ((Invoke-Native "git" @("push", "-q")) -ne 0) { throw "git push failed. Check your internet / GitHub login." }
    } finally { Pop-Location }
} else {
    Write-Host "(no -Zip: installing what is already on GitHub)"
}

Write-Host "3/3  Installing on the VPS ($vps)..." -ForegroundColor Cyan
$code = Invoke-Vps $vps "bash $AppDir/deploy/vps/update.sh"
if ($code -ne 0) { throw "The VPS update reported a problem (see above)." }
Write-Host "Open the CRM, press Ctrl+F5 and check Settings." -ForegroundColor Green
