<#
.SYNOPSIS
  Stop the CoreTeam 360 backend, frontend and Cloudflare tunnel started by start-coreteam.ps1.
  PostgreSQL keeps running (it is a Windows service).
#>
foreach ($port in 3000, 8000) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
        Write-Host "Stopped process on port $port"
    }
}
Get-Process cloudflared -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.Id -Force
    Write-Host "Stopped Cloudflare tunnel"
}
