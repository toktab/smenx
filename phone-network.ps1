# Makes sure a phone on your Wi-Fi can open the SmenX website (the Test call page). Called by
# "Start SmenX for phone.bat" (start.ps1 -Phone); safe to run again, changes only what is missing.
#
# What it checks and fixes (fixing needs administrator rights, so Windows asks once with a yes/no window):
#   1. a Windows Firewall rule that lets devices on your own Wi-Fi (not the internet) reach port 5173
#   2. no "block" rules for Node.js (Windows adds them when its "allow network access?" popup was closed or cancelled)
#   3. if Windows blocks ALL incoming connections on this network (it treats it as Public with "block all"),
#      asks whether this is your home Wi-Fi and, if yes, marks it Private
#
#   -Fix          do the fixes (used when it restarts itself as administrator)
#   -MakePrivate  also mark the network with this interface index Private
param([switch]$Fix, [int]$MakePrivate = 0, [int]$Port = 5173)

$RuleName = "SmenX phone test"

function Get-HomeNetwork {
    # the network that leads to the router (has a default gateway); skips VPNs and virtual adapters
    Get-NetIPConfiguration -ErrorAction SilentlyContinue |
        Where-Object { $_.IPv4DefaultGateway -and $_.IPv4Address -and $_.NetAdapter.Status -eq "Up" -and
                       $_.InterfaceAlias -notmatch "vEthernet|VirtualBox|VMware|Hyper-V|WSL|Tailscale|ZeroTier|VPN|TAP" } |
        Sort-Object { if ($_.InterfaceAlias -match "Wi-?Fi|Wireless|WLAN") { 0 } else { 1 } } |
        Select-Object -First 1
}

function Get-Problems($net) {
    $p = @()
    $rule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
    if (-not $rule -or ($rule | Where-Object { $_.Enabled -ne "True" -or $_.Action -ne "Allow" })) { $p += "rule" }
    $blocks = Get-NetFirewallRule -Direction Inbound -Action Block -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "*node*" -and $_.Enabled -eq "True" }
    if ($blocks) { $p += "nodeblock" }
    if ($net) {
        $cat = (Get-NetConnectionProfile -InterfaceIndex $net.InterfaceIndex -ErrorAction SilentlyContinue).NetworkCategory
        $profileName = if ($cat -eq "DomainAuthenticated") { "Domain" } elseif ($cat -eq "Private") { "Private" } else { "Public" }
        $fw = Get-NetFirewallProfile -Name $profileName -ErrorAction SilentlyContinue
        if ($fw -and "$($fw.Enabled)" -eq "True" -and "$($fw.AllowInboundRules)" -eq "False") { $p += "blockall" }
    }
    return ,$p
}

if ($Fix) {
    # ---- running as administrator: do the fixes ----
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName $RuleName -Description "SmenX: lets a phone on the same Wi-Fi open the Test call page" `
        -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress LocalSubnet -Action Allow -Profile Any | Out-Null
    Write-Host "Firewall: devices on your Wi-Fi may open port $Port." -ForegroundColor Green
    $blocks = Get-NetFirewallRule -Direction Inbound -Action Block -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "*node*" }
    if ($blocks) {
        $blocks | Remove-NetFirewallRule
        Write-Host "Firewall: removed $(@($blocks).Count) rule(s) that blocked Node.js." -ForegroundColor Green
    }
    if ($MakePrivate -gt 0) {
        Set-NetConnectionProfile -InterfaceIndex $MakePrivate -NetworkCategory Private
        Write-Host "This Wi-Fi is now a Private (home) network." -ForegroundColor Green
    }
    Start-Sleep -Seconds 2
    exit 0
}

# ---- normal run: check, and ask Windows for administrator rights only if something must change ----
$net = Get-HomeNetwork
$problems = Get-Problems $net
$private = 0
if ($problems -contains "blockall") {
    Write-Host ""
    Write-Host "Windows blocks every incoming connection on '$($net.InterfaceAlias)' (it is set as a Public network)," -ForegroundColor Yellow
    Write-Host "so a phone cannot open SmenX. Only answer yes if this is your own home Wi-Fi, not a cafe or office." -ForegroundColor Yellow
    $a = Read-Host "Is this your home Wi-Fi? Mark it Private? (y/n)"
    if ($a -match "^(y|yes|k|ki|კი|დიახ)") { $private = $net.InterfaceIndex }
}
$needFix = (@($problems | Where-Object { $_ -ne "blockall" }).Count -gt 0) -or ($private -gt 0)
if ($needFix) {
    Write-Host "Fixing the firewall for the phone test (Windows asks for permission once)..." -ForegroundColor Cyan
    try {
        $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Fix -Port $Port -MakePrivate $private"
        Start-Process powershell -Verb RunAs -ArgumentList $argList -Wait
    } catch {
        Write-Host "Not fixed: permission was refused. Run 'Start SmenX for phone.bat' again and answer Yes." -ForegroundColor Red
    }
    $problems = Get-Problems $net
}
if ($problems.Count -eq 0) {
    Write-Host "Firewall is ready for the phone." -ForegroundColor Green
} elseif ($problems -contains "blockall") {
    Write-Host "This network still blocks all incoming connections: the phone will not connect on this Wi-Fi." -ForegroundColor Red
} else {
    Write-Host "The firewall could not be fixed ($($problems -join ', '))." -ForegroundColor Red
}
if ($net) { $net.IPv4Address.IPAddress | Select-Object -First 1 }
