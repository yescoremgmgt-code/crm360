# =============================================================================
# Yes Print CRM 360 - Desktop alerts for Windows (v2.72)
#
# A box in the bottom-right corner of the screen, always on top of other programs:
#   - Designers: each new order's client call with a live countdown (office hours 10 AM - 7 PM).
#     It stays until the call is logged (here or in the CRM).
#   - Lallan Sir / the Boss: every missed client call, until the designer logs it.
#   - Lallan Sir (v2.94): every final copy waiting for his approval, until he approves or sends it back.
# Free; uses only what comes with Windows 10/11 (PowerShell 5.1 + WPF). Installed by Install-CRM360-Alerts.cmd.
# Settings: %LOCALAPPDATA%\CRM360Alerts\config.json (the link code is encrypted for this Windows user only).
# =============================================================================
$ErrorActionPreference = "Stop"
$global:Version = "2.72.0"
$global:Dir = Join-Path $env:LOCALAPPDATA "CRM360Alerts"
$global:ConfigPath = Join-Path $global:Dir "config.json"
$global:LogPath = Join-Path $global:Dir "alerts.log"
$global:DefaultServer = "https://yescore.dpdns.org"
New-Item -ItemType Directory -Force -Path $global:Dir | Out-Null

function global:Write-Log([string]$msg) {
    try {
        if ((Test-Path $global:LogPath) -and ((Get-Item $global:LogPath).Length -gt 512KB)) { Remove-Item $global:LogPath -Force }
        Add-Content -Path $global:LogPath -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg)
    } catch { }
}

# --- one copy only ------------------------------------------------------------
$created = $false
$mutex = New-Object System.Threading.Mutex($true, "Local\CRM360DesktopAlerts", [ref]$created)
if (-not $created) { exit 0 }

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms, System.Drawing, System.Security
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# --- settings -----------------------------------------------------------------
function global:Save-Config([string]$server, [string]$code) {
    $bytes = [Text.Encoding]::UTF8.GetBytes($code)
    $enc = [Security.Cryptography.ProtectedData]::Protect($bytes, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    @{ server = $server.TrimEnd("/"); token = [Convert]::ToBase64String($enc) } | ConvertTo-Json | Set-Content -Path $global:ConfigPath -Encoding UTF8
}

function global:Load-Config {
    if (-not (Test-Path $global:ConfigPath)) { return $null }
    try {
        $c = Get-Content $global:ConfigPath -Raw | ConvertFrom-Json
        $plain = [Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($c.token), $null,
            [Security.Cryptography.DataProtectionScope]::CurrentUser)
        return @{ server = $c.server; token = [Text.Encoding]::UTF8.GetString($plain) }
    } catch { return $null }
}

function global:Call-Api([string]$method, [string]$path, $body) {
    $headers = @{ "X-Desktop-Token" = $global:Cfg.token }
    $uri = $global:Cfg.server + "/api" + $path
    if ($null -ne $body) {
        $json = $body | ConvertTo-Json -Compress
        return Invoke-RestMethod -Method $method -Uri $uri -Headers $headers -Body ([Text.Encoding]::UTF8.GetBytes($json)) `
            -ContentType "application/json; charset=utf-8" -TimeoutSec 10 -UseBasicParsing
    }
    return Invoke-RestMethod -Method $method -Uri $uri -Headers $headers -TimeoutSec 10 -UseBasicParsing
}

function global:Get-ErrorText($err) {
    try {
        $r = $err.ErrorDetails.Message | ConvertFrom-Json
        if ($r.error.message) { return [string]$r.error.message }
    } catch { }
    return [string]$err.Exception.Message
}

function global:Brush([string]$hex) { return (New-Object System.Windows.Media.BrushConverter).ConvertFromString($hex) }

# --- first run: link this PC --------------------------------------------------
function global:Show-LinkDialog {
    $w = New-Object System.Windows.Window
    $w.Title = "Yes Print CRM 360 - Desktop alerts"
    $w.Width = 460; $w.SizeToContent = "Height"; $w.WindowStartupLocation = "CenterScreen"; $w.ResizeMode = "NoResize"
    $w.Topmost = $true
    $p = New-Object System.Windows.Controls.StackPanel; $p.Margin = "18"
    $t = New-Object System.Windows.Controls.TextBlock
    $t.Text = "Link this PC to your CRM login`n`n1. Open the CRM -> My Profile (Boss: Settings) -> Desktop alerts.`n2. Click 'Make link code', copy it, and paste it below."
    $t.TextWrapping = "Wrap"; $t.Margin = "0,0,0,12"; $t.FontSize = 13
    $p.Children.Add($t) | Out-Null
    $l1 = New-Object System.Windows.Controls.TextBlock; $l1.Text = "CRM address"; $l1.FontWeight = "SemiBold"
    $s = New-Object System.Windows.Controls.TextBox; $s.Text = $global:DefaultServer; $s.Margin = "0,2,0,10"; $s.Padding = "4"
    $l2 = New-Object System.Windows.Controls.TextBlock; $l2.Text = "Link code"; $l2.FontWeight = "SemiBold"
    $c = New-Object System.Windows.Controls.TextBox; $c.Margin = "0,2,0,10"; $c.Padding = "4"
    $msg = New-Object System.Windows.Controls.TextBlock; $msg.Foreground = Brush "#B91C1C"; $msg.TextWrapping = "Wrap"
    $b = New-Object System.Windows.Controls.Button; $b.Content = "Link this PC"; $b.Padding = "14,6"; $b.Margin = "0,10,0,0"
    $b.HorizontalAlignment = "Right"
    foreach ($x in @($l1, $s, $l2, $c, $msg, $b)) { $p.Children.Add($x) | Out-Null }
    $w.Content = $p
    $b.Add_Click({
        $code = $c.Text.Trim(); $server = $s.Text.Trim().TrimEnd("/")
        if (-not $code.StartsWith("ct360d_")) { $msg.Text = "Paste the whole link code (it starts with ct360d_)."; return }
        $global:Cfg = @{ server = $server; token = $code }
        try {
            $r = Call-Api "GET" "/desktop/alerts" $null
            Save-Config $server $code
            [System.Windows.MessageBox]::Show("Linked to $($r.name). The alerts box will appear at the bottom right when needed.",
                "CRM 360 Desktop alerts") | Out-Null
            $w.DialogResult = $true
        } catch { $msg.Text = "Couldn't link: " + (Get-ErrorText $_) }
    })
    return $w.ShowDialog()
}

$global:Cfg = Load-Config
if ($null -eq $global:Cfg) {
    $ok = Show-LinkDialog
    if (-not $ok) { exit 0 }
    $global:Cfg = Load-Config
    if ($null -eq $global:Cfg) { exit 1 }
}

# --- the alerts box -----------------------------------------------------------
$global:win = New-Object System.Windows.Window
$global:win.WindowStyle = "None"; $global:win.AllowsTransparency = $true; $global:win.Background = [System.Windows.Media.Brushes]::Transparent
$global:win.Topmost = $true; $global:win.ShowInTaskbar = $false; $global:win.ResizeMode = "NoResize"; $global:win.Width = 390
$global:win.SizeToContent = "Height"; $global:win.ShowActivated = $false
$global:scroll = New-Object System.Windows.Controls.ScrollViewer
$global:scroll.VerticalScrollBarVisibility = "Auto"
$global:scroll.MaxHeight = [System.Windows.SystemParameters]::WorkArea.Height - 40
$global:stack = New-Object System.Windows.Controls.StackPanel
$global:scroll.Content = $global:stack
$global:win.Content = $global:scroll

function global:Place-Window {
    $wa = [System.Windows.SystemParameters]::WorkArea
    $global:win.Left = $wa.Right - $global:win.Width - 12
    $global:win.Top = $wa.Bottom - $global:win.ActualHeight - 12
}
$global:win.Add_SizeChanged({ Place-Window })
# the box can't be closed with Alt+F4 while alerts are showing
$global:win.Add_Closing({ param($s, $e) if (-not $global:Quitting) { $e.Cancel = $true } })

$global:Timers = @{}       # order id -> @{ label; paused; base; fetched } for the live countdowns
$global:Remarks = @{}      # order id -> remark being typed (kept when the box is redrawn)
$global:Shown = ""         # which alerts are on screen now
$global:Known = @{}        # alert ids already seen (to play a sound for new ones)
$global:OfficeOpen = $true
$global:Fails = 0
$global:Quitting = $false

function global:Format-Left([int]$secs) {
    if ($secs -lt 0) {
        $a = -$secs
        return ("LATE +{0:00}:{1:00}" -f [math]::Floor($a / 60), ($a % 60))
    }
    return ("{0:00}:{1:00}" -f [math]::Floor($secs / 60), ($secs % 60))
}

function global:New-Text([string]$text, [double]$size, [string]$color, [string]$weight) {
    $t = New-Object System.Windows.Controls.TextBlock
    $t.Text = $text; $t.FontSize = $size; $t.Foreground = Brush $color; $t.TextWrapping = "Wrap"
    if ($weight) { $t.FontWeight = $weight }
    return $t
}

function global:New-Btn([string]$text, [string]$bg, [string]$fg) {
    $b = New-Object System.Windows.Controls.Button
    $b.Content = $text; $b.Padding = "10,5"; $b.Margin = "0,0,6,0"; $b.FontSize = 12; $b.FontWeight = "SemiBold"
    $b.Background = Brush $bg; $b.Foreground = Brush $fg; $b.BorderThickness = "0"; $b.Cursor = "Hand"
    return $b
}

function global:Open-Link([string]$path) {
    try { Start-Process ($global:Cfg.server + $path) } catch { }
}

function global:New-Card([string]$border, [string]$bg) {
    $card = New-Object System.Windows.Controls.Border
    $card.CornerRadius = "10"; $card.Padding = "14,12"; $card.Margin = "0,8,0,0"
    $card.Background = Brush $bg; $card.BorderBrush = Brush $border; $card.BorderThickness = "2"
    $card.Effect = New-Object System.Windows.Media.Effects.DropShadowEffect -Property @{ BlurRadius = 14; ShadowDepth = 2; Opacity = 0.35 }
    $inner = New-Object System.Windows.Controls.StackPanel
    $card.Child = $inner
    return @($card, $inner)
}

function global:Add-CallCard($a) {
    $parts = New-Card "#EA580C" "#FFFFFF"; $card = $parts[0]; $p = $parts[1]
    $p.Children.Add((New-Text "CALL THE CLIENT" 11 "#EA580C" "Bold")) | Out-Null
    $who = $a.customer
    if ($a.company) { $who = "$($a.customer) - $($a.company)" }
    $p.Children.Add((New-Text "$($a.order_code)  |  $who" 13 "#0F172A" "SemiBold")) | Out-Null
    $p.Children.Add((New-Text ("Phone: " + $a.phone) 16 "#0F172A" "Bold")) | Out-Null
    $timer = New-Text (Format-Left ([int]$a.seconds_left)) 34 "#EA580C" "Bold"
    $timer.Margin = "0,4,0,0"
    $p.Children.Add($timer) | Out-Null
    $paused = New-Text "" 11 "#64748B" $null
    $p.Children.Add($paused) | Out-Null
    $global:Timers[[string]$a.order_id] = @{ label = $timer; paused = $paused; base = [int]$a.seconds_left; fetched = [DateTime]::UtcNow }

    $remark = New-Object System.Windows.Controls.TextBox
    $remark.Margin = "0,8,0,6"; $remark.Padding = "4"; $remark.FontSize = 12
    $remark.ToolTip = "Write a short remark about the call"
    $rid = [string]$a.order_id
    if ($global:Remarks.ContainsKey($rid)) { $remark.Text = $global:Remarks[$rid] }
    $remark.Add_TextChanged({ $global:Remarks[$rid] = $remark.Text }.GetNewClosure())
    $hint = New-Text "Call remark (required):" 11 "#475569" $null
    $p.Children.Add($hint) | Out-Null
    $p.Children.Add($remark) | Out-Null
    $msg = New-Text "" 11 "#B91C1C" $null
    $row = New-Object System.Windows.Controls.WrapPanel
    $b1 = New-Btn "Connected" "#059669" "#FFFFFF"
    $b2 = New-Btn "Not connected" "#475569" "#FFFFFF"
    $b3 = New-Btn "Open order" "#E2E8F0" "#0F172A"
    $orderId = [int]$a.order_id; $link = [string]$a.link
    $send = {
        param($outcome)
        $text = $remark.Text.Trim()
        if ($text.Length -lt 2) { $msg.Text = "Write a short remark first."; return }
        try {
            Call-Api "POST" "/desktop/orders/$orderId/call" @{ outcome = $outcome; remarks = $text } | Out-Null
            Refresh-Alerts
        } catch { $msg.Text = Get-ErrorText $_ }
    }.GetNewClosure()
    $b1.Add_Click({ & $send "connected" }.GetNewClosure())
    $b2.Add_Click({ & $send "not_connected" }.GetNewClosure())
    $b3.Add_Click({ Open-Link $link }.GetNewClosure())
    foreach ($b in @($b1, $b2, $b3)) { $row.Children.Add($b) | Out-Null }
    $p.Children.Add($row) | Out-Null
    $p.Children.Add($msg) | Out-Null
    $p.Children.Add((New-Text "Call back later? Open the order and log 'Callback required'." 10 "#94A3B8" $null)) | Out-Null
    $global:stack.Children.Add($card) | Out-Null
}

function global:Add-EscalationCard($a) {
    $parts = New-Card "#B91C1C" "#FEF2F2"; $card = $parts[0]; $p = $parts[1]
    $p.Children.Add((New-Text ("MISSED CLIENT CALL - " + $a.late_minutes + " min late") 12 "#B91C1C" "Bold")) | Out-Null
    $p.Children.Add((New-Text "$($a.order_code)  |  $($a.customer)  ($($a.phone))" 13 "#0F172A" "SemiBold")) | Out-Null
    $d = "Designer: " + $a.designer
    if ($a.designer_phone) { $d = $d + "  -  " + $a.designer_phone }
    $p.Children.Add((New-Text $d 15 "#0F172A" "Bold")) | Out-Null
    $p.Children.Add((New-Text "Ask the designer to call now. This stays until they log the call." 11 "#7F1D1D" $null)) | Out-Null
    $row = New-Object System.Windows.Controls.WrapPanel; $row.Margin = "0,8,0,0"
    $b = New-Btn "Open order" "#B91C1C" "#FFFFFF"
    $link = [string]$a.link
    $b.Add_Click({ Open-Link $link }.GetNewClosure())
    $row.Children.Add($b) | Out-Null
    $p.Children.Add($row) | Out-Null
    $global:stack.Children.Add($card) | Out-Null
}

# v2.94: Lallan Sir - a final copy is waiting for his approval
function global:Add-ApprovalCard($a) {
    $parts = New-Card "#4F46E5" "#EEF2FF"; $card = $parts[0]; $p = $parts[1]
    $w = [int]$a.waiting_minutes
    $wt = if ($w -ge 60) { "" + [math]::Floor($w / 60) + " h " + ($w % 60) + " min" } else { "" + $w + " min" }
    $p.Children.Add((New-Text ("FINAL COPY TO APPROVE - waiting " + $wt) 12 "#4338CA" "Bold")) | Out-Null
    $p.Children.Add((New-Text "$($a.order_code)  |  $($a.customer)" 15 "#0F172A" "Bold")) | Out-Null
    $p.Children.Add((New-Text ("Designer: " + $a.designer + "  -  " + $a.images + " image(s)") 12 "#334155" $null)) | Out-Null
    $row = New-Object System.Windows.Controls.WrapPanel; $row.Margin = "0,8,0,0"
    $b = New-Btn "Review now" "#4F46E5" "#FFFFFF"
    $link = [string]$a.link
    $b.Add_Click({ Open-Link $link }.GetNewClosure())
    $row.Children.Add($b) | Out-Null
    $p.Children.Add($row) | Out-Null
    $global:stack.Children.Add($card) | Out-Null
}

function global:Add-InfoCard([string]$text) {
    $parts = New-Card "#94A3B8" "#F8FAFC"; $card = $parts[0]; $p = $parts[1]
    $p.Children.Add((New-Text $text 12 "#334155" $null)) | Out-Null
    $global:stack.Children.Add($card) | Out-Null
}

function global:Refresh-Alerts {
    try {
        $r = Call-Api "GET" "/desktop/alerts" $null
        $global:Fails = 0
    } catch {
        $code = 0
        try { $code = [int]$_.Exception.Response.StatusCode } catch { }
        $global:Fails++
        Write-Log ("poll failed: " + (Get-ErrorText $_))
        if ($code -eq 403) {
            $global:stack.Children.Clear(); $global:Timers = @{}; $global:Shown = "unlinked"
            Add-InfoCard "This PC's link was removed. Right-click the CRM 360 icon near the clock -> 'Link this PC again'."
            $global:win.Show(); Place-Window
        } elseif ($global:Fails -ge 6 -and $global:stack.Children.Count -eq 0) {
            $global:Shown = "offline"
            Add-InfoCard "Can't reach the CRM right now - check the internet. Trying again..."
            $global:win.Show(); Place-Window
        }
        return
    }
    $global:OfficeOpen = [bool]$r.office_open
    $calls = @($r.calls | Where-Object { $null -ne $_ })
    $escs = @($r.escalations | Where-Object { $null -ne $_ })
    $apps = @($r.approvals | Where-Object { $null -ne $_ })
    $sig = (@($apps | ForEach-Object { "a$($_.order_id):$([math]::Floor([int]$_.waiting_minutes / 10))" }) + @($escs | ForEach-Object { "e$($_.order_id):$($_.late_minutes)" }) + @($calls | ForEach-Object { "c$($_.order_id)" })) -join ","
    $new = $false
    if ($sig -eq $global:Shown) {
        # same alerts: just re-sync the countdowns (keeps what is being typed)
        foreach ($a in $calls) {
            $t = $global:Timers[[string]$a.order_id]
            if ($t) { $t.base = [int]$a.seconds_left; $t.fetched = [DateTime]::UtcNow }
        }
    } else {
        $global:Shown = $sig
        $global:stack.Children.Clear(); $global:Timers = @{}
        foreach ($a in $apps) {
            Add-ApprovalCard $a
            $k = "a" + $a.order_id
            if (-not $global:Known.ContainsKey($k)) { $global:Known[$k] = 1; $new = $true }
        }
        foreach ($a in $escs) {
            Add-EscalationCard $a
            $k = "e" + $a.order_id
            if (-not $global:Known.ContainsKey($k)) { $global:Known[$k] = 1; $new = $true }
        }
        foreach ($a in $calls) {
            Add-CallCard $a
            $k = "c" + $a.order_id
            if (-not $global:Known.ContainsKey($k)) { $global:Known[$k] = 1; $new = $true }
        }
    }
    if ($global:stack.Children.Count -gt 0) {
        if (-not $global:win.IsVisible) { $global:win.Show() }
        $global:win.Topmost = $false; $global:win.Topmost = $true
        Place-Window
        if ($new) { [System.Media.SystemSounds]::Exclamation.Play() }
    } elseif ($global:win.IsVisible) {
        $global:win.Hide()
    }
}

# live countdown (every second) and re-check with the CRM (every 20 seconds)
$tick = New-Object System.Windows.Threading.DispatcherTimer
$tick.Interval = [TimeSpan]::FromSeconds(1)
$tick.Add_Tick({
    foreach ($t in $global:Timers.Values) {
        $left = $t.base
        if ($global:OfficeOpen) { $left = $t.base - [int]([DateTime]::UtcNow - $t.fetched).TotalSeconds }
        $t.label.Text = Format-Left $left
        if ($left -lt 0) { $t.label.Foreground = Brush "#B91C1C" }
        elseif ($left -lt 300) { $t.label.Foreground = Brush "#DC2626" }
        if ($global:OfficeOpen) { $t.paused.Text = "" } else { $t.paused.Text = "Timer paused - office closed (runs 10 AM - 7 PM)" }
    }
})
$tick.Start()

$poll = New-Object System.Windows.Threading.DispatcherTimer
$poll.Interval = [TimeSpan]::FromSeconds(20)
$poll.Add_Tick({ Refresh-Alerts })
$poll.Start()

# --- icon near the clock ------------------------------------------------------
$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Icon = [System.Drawing.SystemIcons]::Information
$tray.Text = "CRM 360 Desktop alerts v$global:Version"
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$mOpen = $menu.Items.Add("Open the CRM")
$mOpen.Add_Click({ Open-Link "/" })
$mNow = $menu.Items.Add("Check now")
$mNow.Add_Click({ Refresh-Alerts })
$mRelink = $menu.Items.Add("Link this PC again")
$mRelink.Add_Click({
    if (Show-LinkDialog) { $global:Cfg = Load-Config; Refresh-Alerts }
})
$mLog = $menu.Items.Add("Show log")
$mLog.Add_Click({ if (Test-Path $global:LogPath) { Start-Process notepad.exe $global:LogPath } })
$tray.ContextMenuStrip = $menu
$tray.Visible = $true

Write-Log "started v$global:Version for $($global:Cfg.server)"
$app = New-Object System.Windows.Application
$app.ShutdownMode = "OnExplicitShutdown"
$global:win.Add_Loaded({ Place-Window })
$global:win.Show(); $global:win.Hide()
Refresh-Alerts
try {
    $app.Run() | Out-Null
} finally {
    $tray.Visible = $false
    $tray.Dispose()
}
