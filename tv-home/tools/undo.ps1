# PowerShell equivalent of tv-home/tools/undo.sh for Windows.
# Puts a TV's own home screen back (see docs/UNINSTALL.md). Switches back on exactly what apply.ps1
# or apply.sh switched off on that TV (tv-home/tvs/<TV_NAME>.disabled), then makes the home the TV
# had before (tv-home/tvs/<TV_NAME>.home, else Google TV) the home again.
#
# Usage, from the repo root (PowerShell):
#   $env:TV_IP = "<tv address>"
#   # Optional: $env:TV_ID, $env:TV_NAME, $env:ADB_PORT, $env:PY
#   .\tv-home\tools\undo.ps1

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = (Resolve-Path (Join-Path $Here "..\..")).Path
$DefaultPy = Join-Path $Root ".venv\Scripts\python.exe"
if ($env:PY) {
    $Py = $env:PY
} elseif (Test-Path $DefaultPy) {
    $Py = $DefaultPy
} else {
    $Py = "python"
}
$T = Join-Path $Here "tvadb.py"
$TvName = if ($env:TV_NAME) { $env:TV_NAME } elseif ($env:TV_ID) { $env:TV_ID } else { "living-room" }

if ([string]::IsNullOrEmpty($env:TV_IP)) {
    Write-Error "set TV_IP to the address of the TV"
    exit 1
}

function Invoke-TvAdb {
    param([string[]]$ArgsList, [switch]$IgnoreExit)
    # Windows PowerShell 5.1 turns any redirected stderr line into a stopping error under "Stop".
    $ErrorActionPreference = "Continue"
    $out = @(& $Py $T @ArgsList 2>&1)
    $code = $LASTEXITCODE
    if (-not $IgnoreExit -and $code -ne 0) {
        throw "tvadb.py failed (exit $code): $($ArgsList -join ' ')`n$($out -join "`n")"
    }
    # Output is stdout only (a warning must never be read as a setting); All has stderr too.
    return [pscustomobject]@{
        Output = @($out | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] } | ForEach-Object { $_.ToString().TrimEnd("`r") })
        All = @($out | ForEach-Object { $_.ToString().TrimEnd("`r") })
        ExitCode = $code
    }
}

$null = Invoke-TvAdb @("ping")

$TvsDir = Join-Path $Here "..\tvs"
$ListPath = Join-Path $TvsDir "$TvName.disabled"
$HomePath = Join-Path $TvsDir "$TvName.home"

$Pkgs = New-Object System.Collections.Generic.List[string]
# The TV's own homes and the setup wizard always go back on, whatever the list says.
foreach ($p in @(
    "com.google.android.apps.tv.launcherx",
    "com.google.android.tvlauncher",
    "com.google.android.leanbacklauncher",
    "com.google.android.tungsten.setupwraith"
)) {
    $Pkgs.Add($p)
}

if (Test-Path $ListPath) {
    foreach ($p in (Get-Content -Path $ListPath -Encoding UTF8)) {
        $name = $p.Trim()
        if ($name -and -not $Pkgs.Contains($name)) { $Pkgs.Add($name) }
    }
} else {
    Write-Host "No $ListPath on this computer, switching the standard Google packages back on."
    if (-not $Pkgs.Contains("com.google.android.apps.tv.dreamx")) {
        $Pkgs.Add("com.google.android.apps.tv.dreamx")
    }
}

$KeepName = if ($TvName -eq "living-room") { "keep-disabled.json" } else { "keep-disabled.$TvName.json" }
$KeepPath = Join-Path $Root "bridge\data\$KeepName"
if (Test-Path $KeepPath) {
    [System.IO.File]::WriteAllText($KeepPath, "[]`n", (New-Object System.Text.UTF8Encoding($false)))
}

$Present = @((Invoke-TvAdb @("shell", "pm list packages")).Output | ForEach-Object { $_ -replace '^package:', '' })
foreach ($p in $Pkgs) {
    if ($Present -contains $p) {
        $null = Invoke-TvAdb @("shell", "pm enable $p")
    }
}

foreach ($p in @("com.amazon.device.software.ota", "com.amazon.device.software.ota.override")) {
    if ($Present -contains $p) {
        $null = Invoke-TvAdb @("shell", "pm unsuspend $p") -IgnoreExit
        $null = Invoke-TvAdb @("shell", "cmd appops set $p RUN_ANY_IN_BACKGROUND default") -IgnoreExit
        $null = Invoke-TvAdb @("shell", "cmd appops set $p RUN_IN_BACKGROUND default") -IgnoreExit
    }
}

$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher SYSTEM_ALERT_WINDOW default") -IgnoreExit
$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher WRITE_SETTINGS default") -IgnoreExit
$null = Invoke-TvAdb @("shell", "cmd notification disallow_listener app.couchtv.launcher/app.couchtv.launcher.SpotifyMediaListener") -IgnoreExit
$null = Invoke-TvAdb @("shell", "cmd notification disallow_listener app.couchtv.launcher/app.couchtv.launcher.AppPicksListener") -IgnoreExit
$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher GET_USAGE_STATS default") -IgnoreExit

$null = Invoke-TvAdb @("shell", "pm revoke app.couchtv.launcher android.permission.WRITE_SECURE_SETTINGS") -IgnoreExit
# Private DNS (Home settings, This TV) is Android's own setting and stays after the app goes: only say so (undo.sh)
$dnsMode = (Invoke-TvAdb @("shell", "settings get global private_dns_mode") -IgnoreExit).Output
$dnsHost = (Invoke-TvAdb @("shell", "settings get global private_dns_specifier") -IgnoreExit).Output
if ($dnsMode.Count -gt 0 -and $dnsMode[0].Trim() -eq "hostname") {
    $h = if ($dnsHost.Count -gt 0) { $dnsHost[0].Trim() } else { "" }
    Write-Host "Private DNS stays on: $h. To go back to the network's own DNS:"
    Write-Host "  adb shell settings put global private_dns_mode opportunistic"
}
$curRaw = (Invoke-TvAdb @("shell", "settings get secure enabled_accessibility_services") -IgnoreExit).Output
$cur = if ($curRaw.Count -gt 0) { $curRaw[0].Trim() } else { "" }
if ($cur -like '*app.couchtv.launcher/*') {
    $newVal = @($cur -split ':' | Where-Object { $_ -and $_ -notlike 'app.couchtv.launcher/*' }) -join ':'
    if ($newVal) {
        $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $newVal") -IgnoreExit
    } else {
        $null = Invoke-TvAdb @("shell", "settings delete secure enabled_accessibility_services") -IgnoreExit
    }
    Write-Host "The Home button watch is off."
}

$HomeAct = ""
if (Test-Path $HomePath) {
    $HomeAct = "$(Get-Content -Path $HomePath -Encoding UTF8 | Select-Object -First 1)".Trim()
}
if (-not $HomeAct) {
    $homes = @((Invoke-TvAdb @("shell", "cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME") -IgnoreExit).Output |
        ForEach-Object { $_.Trim() })
    if ($Present -contains "com.google.android.apps.tv.launcherx") {
        $HomeAct = ($homes | Where-Object { $_ -like 'com.google.android.apps.tv.launcherx/*' } | Select-Object -First 1)
        if (-not $HomeAct) { $HomeAct = "com.google.android.apps.tv.launcherx/.home.HomeActivity" }
    } elseif ($Present -contains "com.google.android.tvlauncher") {
        $HomeAct = ($homes | Where-Object { $_ -like 'com.google.android.tvlauncher/*' } | Select-Object -First 1)
        if (-not $HomeAct) { $HomeAct = "com.google.android.tvlauncher/.MainActivity" }
    } elseif ($Present -contains "com.google.android.leanbacklauncher") {
        $HomeAct = ($homes | Where-Object { $_ -like 'com.google.android.leanbacklauncher/*' } | Select-Object -First 1)
        if (-not $HomeAct) { $HomeAct = "com.google.android.leanbacklauncher/.MainActivity" }
    }
}

if ($HomeAct) {
    $null = Invoke-TvAdb @("shell", "cmd package set-home-activity $HomeAct") -IgnoreExit
} else {
    Write-Host "No Google home on this TV and no saved home: the TV will ask which home to use."
}

$k = Invoke-TvAdb @("keys", "HOME") -IgnoreExit
if ($k.ExitCode -ne 0) {
    Write-Host "(could not press Home: press it on the remote)"
}
$nowLines = (Invoke-TvAdb @("shell", "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME") -IgnoreExit).Output
$now = if ($nowLines.Count -gt 0) { $nowLines[$nowLines.Count - 1].Trim() } else { "" }
Write-Host "home screen now: $now"
if ($now -like '*app.couchtv.launcher*') {
    Write-Host "The TV still picks couch-tv for Home (some Google TVs keep that choice while the app is on)."
    Write-Host "Its own home and setup app are back on for the next restart. To hand Home back fully,"
    Write-Host "remove the app: sh tv-home/tools/remove-all.sh"
}
