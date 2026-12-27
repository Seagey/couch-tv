# PowerShell equivalent of tv-home/tools/apply.sh for Windows.
# Installs our Home app on a TV and makes it the home screen. The TV's own home screen and its setup
# wizard stay installed and switched ON: couch-tv is set as the chosen home, and a small Home button
# watch puts couch-tv back whenever the TV opens its own home. Only ambient mode (the idle adverts)
# and any extra packages named in EXTRA_OFF are switched off, and the list of what was switched off
# is written to tv-home/tvs/<TV_NAME>.disabled, which undo.ps1 / undo.sh reads.
#
# Usage, from the repo root (PowerShell):
#   $env:TV_IP = "<tv address>"
#   # Optional: $env:BRIDGE_URL, $env:APK, $env:TV_ID, $env:TV_NAME, $env:EXTRA_OFF,
#   #           $env:ADB_PORT, $env:PRIVACY, $env:DRY_RUN, $env:KEEP_AMBIENT,
#   #           $env:SCREEN_TIME, $env:APP_PICKS, $env:PAUSE_UPDATES, $env:PY
#   .\tv-home\tools\apply.ps1
#
# Dry run with no TV_IP prints the privacy list:
#   $env:DRY_RUN = "1"; .\tv-home\tools\apply.ps1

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
$Dry = if ($env:DRY_RUN) { $env:DRY_RUN } else { "0" }
$Privacy = if ($env:PRIVACY) { $env:PRIVACY } else { "0" }
$KeepAmbient = if ($env:KEEP_AMBIENT) { $env:KEEP_AMBIENT } else { "0" }
$PrivacyList = Join-Path $Here "privacy-list.txt"
$PkgRegex = '^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$'

function Write-Utf8NoBom {
    param([string]$Path, [string[]]$Lines)
    $content = if ($Lines.Count -gt 0) { ($Lines -join "`n") + "`n" } else { "" }
    [System.IO.File]::WriteAllText($Path, $content, (New-Object System.Text.UTF8Encoding($false)))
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

# Read privacy-list.txt: "package | brand | what it does | if it is off | source"
$PrivAll = @()
$PrivBrand = @{}
$PrivWhat = @{}
$PrivWhy = @{}
if (Test-Path $PrivacyList) {
    foreach ($line in (Get-Content -Path $PrivacyList -Encoding UTF8)) {
        if ($line -match '^\s*#') { continue }
        if ($line -notmatch '\|') { continue }
        $parts = $line -split '\|'
        $pkg = $parts[0].Trim()
        if ($pkg -match $PkgRegex) {
            $PrivAll += $pkg
            $brand = if ($parts.Count -gt 1) { $parts[1].Trim() } else { "" }
            $what = if ($parts.Count -gt 2) { $parts[2].Trim() } else { "" }
            $PrivBrand[$pkg] = $brand
            $PrivWhat[$pkg] = $what
            $PrivWhy[$pkg] = "${brand}: $what"
        }
    }
}

if ($Privacy -eq "1" -and $PrivAll.Count -eq 0) {
    Write-Host "PRIVACY=1, but no privacy list was found at $PrivacyList. Nothing was changed."
    exit 1
}

if ($Dry -eq "1" -and [string]::IsNullOrEmpty($env:TV_IP)) {
    Write-Host "Dry run with no TV_IP: the privacy list (PRIVACY=1 switches off the ones a TV has)."
    foreach ($p in $PrivAll) {
        Write-Host "  $($PrivBrand[$p]): $p ($($PrivWhat[$p]))"
    }
    Write-Host "Set TV_IP to see which of these a TV has and which apply.ps1 would leave on."
    exit 0
}

if ([string]::IsNullOrEmpty($env:TV_IP)) {
    Write-Error "set TV_IP to the address of the TV"
    exit 1
}

$Apk = if ($env:APK) { $env:APK } else { Join-Path $Root "dist\couch-tv-home.apk" }
if (-not (Test-Path $Apk)) {
    $Apk = Join-Path $Here "..\android\app\build\outputs\apk\release\app-release.apk"
}
if (-not (Test-Path $Apk) -and $Dry -ne "1") {
    Write-Host "No app found (looked for dist/couch-tv-home.apk and the build output)."
    Write-Host "Download couch-tv-home.apk from the GitHub Releases page and run again with `$env:APK=<that file>,"
    Write-Host "or build it with: sh scripts/build-apk.sh"
    exit 1
}

$null = Invoke-TvAdb @("ping")
$TvsDir = Join-Path $Here "..\tvs"
New-Item -ItemType Directory -Force -Path $TvsDir | Out-Null
$ListPath = Join-Path $TvsDir "$TvName.disabled"
$HomePath = Join-Path $TvsDir "$TvName.home"

$Wizard = "com.google.android.tungsten.setupwraith"
# Never switched off, and switched back on if an older couch-tv (0.10 and before) switched them off:
# the TV's own home screens and the setup wizard. Without them some Google TVs crash at every start.
$NeverOff = @(
    "com.google.android.apps.tv.launcherx",
    "com.google.android.tvlauncher",
    "com.google.android.leanbacklauncher",
    "com.quickplay.android.bellmediaplayer",
    "np.com.geniussystems.android.atv.launcher",
    $Wizard
)

$Want = New-Object System.Collections.Generic.List[string]
if ($KeepAmbient -ne "1") {
    $Want.Add("com.google.android.apps.tv.dreamx")
}
if ($env:EXTRA_OFF) {
    foreach ($p in ($env:EXTRA_OFF -split '\s+')) {
        if ($p -and -not $Want.Contains($p)) { $Want.Add($p) }
    }
}
if ($Privacy -eq "1") {
    foreach ($p in $PrivAll) {
        if (-not $Want.Contains($p)) { $Want.Add($p) }
    }
}

$HomeAct = "app.couchtv.launcher/.MainActivity"
$Watch = "app.couchtv.launcher/.FireWatch"
$Ota = "com.amazon.device.software.ota"
$ResolveCmd = "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME"
$StockHomesRegex = '^(com\.google\.android\.apps\.tv\.launcherx|com\.google\.android\.tvlauncher|com\.google\.android\.leanbacklauncher|com\.amazon\.tv\.launcher|com\.quickplay\.android\.bellmediaplayer|np\.com\.geniussystems\.android\.atv\.launcher)$'

# Core Android / remote / input / setup / TV provider patterns that must never be switched off.
$NeededPatterns = @(
    '^android$',
    '^app\.couchtv\.',
    '^com\.android\.',
    '^com\.google\.android\.gms$',
    '^com\.google\.android\.gsf$',
    'webview',
    '^com\.google\.android\.trichromelibrary$',
    '^com\.google\.android\.tv\.remote\.service$',
    '^com\.google\.android\.katniss$',
    '^com\.google\.android\.permissioncontroller$',
    '^com\.google\.android\.packageinstaller$',
    '^com\.google\.android\.networkstack',
    '^com\.google\.android\.ext\.',
    '^com\.google\.android\.providers\.',
    '^com\.sony\.dtv\.sonysystemservice$',
    '^com\.sony\.dtv\.tvx$',
    '^com\.vewd\.',
    'setupwizard',
    '\.setup$',
    'provision',
    'bluetooth',
    'pair',
    '\.ble',
    'remote',
    'rcu',
    'voice',
    'assistant',
    'katniss',
    'vizzini',
    'cec',
    'inputmethod',
    '\.ime$',
    'inputdevice',
    'providers\.tv',
    'tvinput',
    'tvprovider',
    'listings',
    'watchnext'
)

function Test-Needed {
    param([string]$Pkg, [string[]]$Homes)
    if ($NeverOff -contains $Pkg) { return $true }
    foreach ($pat in $NeededPatterns) {
        if ($Pkg -match $pat) { return $true }
    }
    if ($Homes -contains $Pkg) { return $true }
    $dump = (Invoke-TvAdb @("shell", "dumpsys package $Pkg") -IgnoreExit).Output -join "`n"
    if ($dump -match '(pkgFlags|flags)=\[.*PERSISTENT') { return $true }
    return $false
}

function Invoke-SwitchOff {
    param(
        [string[]]$Present,
        [string[]]$Disabled,
        [string[]]$Homes,
        [string[]]$Old,
        [System.Collections.Generic.List[string]]$NewList
    )
    $would = if ($Dry -eq "1") { "would leave" } else { "leaving" }
    $missing = 0
    $donePriv = 0

    foreach ($p in $Want) {
        $isPriv = $PrivAll -contains $p
        if ($Present -notcontains $p) {
            if ($isPriv) { $missing++ }
            continue
        }
        if (Test-Needed -Pkg $p -Homes $Homes) {
            if ($Disabled -contains $p) {
                if ($Dry -ne "1" -and -not $NewList.Contains($p)) { $NewList.Add($p) }
                Write-Host "     $p is refused as something the TV may need, but it is already switched off from an earlier run: it stays on the undo list so undo.ps1 switches it back on"
            } else {
                Write-Host "     $would $p on: the TV may need it to start"
            }
        } elseif ($isPriv -and ($Disabled -contains $p) -and ($Old -notcontains $p)) {
            Write-Host "     privacy: $p was already off before couch-tv, so it is left as it is and not put on the undo list"
        } elseif ($Dry -eq "1") {
            if ($isPriv) {
                Write-Host "     privacy: would switch off $p ($($PrivWhy[$p]))"
                $donePriv++
            } else {
                Write-Host "     would switch off $p"
            }
        } else {
            $null = Invoke-TvAdb @("shell", "pm disable-user --user 0 $p")
            if (-not $NewList.Contains($p)) { $NewList.Add($p) }
            if ($isPriv) {
                Write-Host "     privacy: switched off $p ($($PrivWhy[$p]))"
                $donePriv++
            }
        }
    }

    foreach ($p in $Old) {
        if (($PrivAll -contains $p) -and (-not $Want.Contains($p)) -and ($Disabled -contains $p)) {
            if ($Dry -ne "1" -and -not $NewList.Contains($p)) { $NewList.Add($p) }
            Write-Host "     privacy: $p stays off from an earlier PRIVACY=1 run, and stays on the undo list"
        }
    }

    if ($Privacy -eq "1") {
        Write-Host "     privacy: $missing apps on the privacy list are not on this TV (nothing to do for them)"
        if ($Dry -eq "1") {
            Write-Host "     privacy: $donePriv would be switched off"
        } else {
            Write-Host "     privacy: $donePriv switched off (undo.ps1 switches them back on)"
        }
    }
}

$Old = @()
if (Test-Path $ListPath) {
    $Old = @(Get-Content -Path $ListPath -Encoding UTF8 | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

if ($Dry -eq "1") {
    Write-Host "Dry run: nothing is installed, switched off or written. This is what apply.ps1 would do."
    $Present = @((Invoke-TvAdb @("shell", "pm list packages")).Output | ForEach-Object { $_ -replace '^package:', '' })
    $Disabled = @((Invoke-TvAdb @("shell", "pm list packages -d")).Output | ForEach-Object { $_ -replace '^package:', '' })
    $Homes = @((Invoke-TvAdb @("shell", "pm query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME")).Output |
        Where-Object { $_ -match '/' } | ForEach-Object { ($_ -replace '^\s*', '') -replace '/.*$', '' } | Sort-Object -Unique)
    foreach ($p in $NeverOff) {
        if ($Disabled -contains $p) {
            Write-Host "     would switch $p back on (an older couch-tv had switched it off)"
        }
    }
    $TmpList = New-Object System.Collections.Generic.List[string]
    Invoke-SwitchOff -Present $Present -Disabled $Disabled -Homes $Homes -Old $Old -NewList $TmpList
    if ($env:PAUSE_UPDATES -eq "1") {
        if ($Present -contains $Ota) {
            Write-Host "     would pause Fire OS updates (PAUSE_UPDATES=1)"
        } else {
            Write-Host "     PAUSE_UPDATES=1 skipped: no Fire OS update package on this TV"
        }
    }
    exit 0
}

# Remember the home the TV had, so undo.ps1 / undo.sh puts that one back.
if (-not (Test-Path $HomePath)) {
    $prevLines = (Invoke-TvAdb @("shell", $ResolveCmd)).Output
    $prev = if ($prevLines.Count -gt 0) { $prevLines[$prevLines.Count - 1].Trim() } else { "" }
    if ($prev -match '/' -and $prev -notlike 'app.couchtv.launcher/*' -and $prev -notlike "$Wizard/*") {
        Write-Utf8NoBom -Path $HomePath -Lines @($prev)
    }
}

Write-Host "1/4  Installing the app"
$null = Invoke-TvAdb @("install", $Apk)
$Now = ""
foreach ($try in 1..5) {
    $null = Invoke-TvAdb @("shell", "cmd package set-home-activity $HomeAct") -IgnoreExit
    $dl = (Invoke-TvAdb @("shell", "cmd shortcut get-default-launcher") -IgnoreExit).Output
    $Now = ($dl | Where-Object { $_ -match 'Launcher' } | Select-Object -First 1)
    if ($Now -like '*app.couchtv.launcher/*') { break }
    Start-Sleep -Seconds 2
}
if ($Now -notlike '*app.couchtv.launcher/*') {
    Write-Host "The TV did not take couch-tv as its home (it says: $Now). Nothing was switched off."
    exit 1
}

$null = Invoke-TvAdb @("shell", "pm grant app.couchtv.launcher android.permission.READ_TV_LISTINGS") -IgnoreExit
$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher WRITE_SETTINGS allow") -IgnoreExit
$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher AUTO_START allow") -IgnoreExit
$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher APP_AUTO_START allow") -IgnoreExit
$null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher ACCESS_RESTRICTED_SETTINGS allow") -IgnoreExit
$null = Invoke-TvAdb @("shell", "cmd notification allow_listener app.couchtv.launcher/app.couchtv.launcher.SpotifyMediaListener") -IgnoreExit
if ($env:APP_PICKS -eq "1") {
    $null = Invoke-TvAdb @("shell", "cmd notification allow_listener app.couchtv.launcher/app.couchtv.launcher.AppPicksListener") -IgnoreExit
}
if ($env:SCREEN_TIME -eq "1") {
    $null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher GET_USAGE_STATS allow") -IgnoreExit
}

Write-Host "2/4  Keeping the TV's own home and setup on"
$Present = @((Invoke-TvAdb @("shell", "pm list packages")).Output | ForEach-Object { $_ -replace '^package:', '' })
$Disabled = @((Invoke-TvAdb @("shell", "pm list packages -d")).Output | ForEach-Object { $_ -replace '^package:', '' })
foreach ($p in $NeverOff) {
    if ($Disabled -contains $p) {
        $null = Invoke-TvAdb @("shell", "pm enable $p")
        Write-Host "     switched $p back on (an older couch-tv had switched it off)"
    }
}
$Homes = @((Invoke-TvAdb @("shell", "pm query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME")).Output |
    Where-Object { $_ -match '/' } | ForEach-Object { ($_ -replace '^\s*', '') -replace '/.*$', '' } | Sort-Object -Unique)

$NewList = New-Object System.Collections.Generic.List[string]
Invoke-SwitchOff -Present $Present -Disabled $Disabled -Homes $Homes -Old $Old -NewList $NewList
Write-Utf8NoBom -Path $ListPath -Lines $NewList.ToArray()

if ($env:PAUSE_UPDATES -eq "1") {
    $paused = 0
    foreach ($p in @($Ota, "$Ota.override")) {
        if ($Present -notcontains $p) { continue }
        $res = (Invoke-TvAdb @("shell", "pm suspend $p") -IgnoreExit).All -join "`n"
        if ($res -match 'suspended state: true') { $paused++ }
        $null = Invoke-TvAdb @("shell", "cmd appops set $p RUN_ANY_IN_BACKGROUND ignore") -IgnoreExit
        $null = Invoke-TvAdb @("shell", "cmd appops set $p RUN_IN_BACKGROUND ignore") -IgnoreExit
    }
    if ($paused -gt 0) {
        Write-Host "     Fire OS updates are paused (no security updates until you run undo.ps1)"
    } elseif ($Present -contains $Ota) {
        Write-Host "     PAUSE_UPDATES=1: Fire OS refused to suspend its update packages, so updates are NOT paused"
    } else {
        Write-Host "     PAUSE_UPDATES=1 skipped: no Fire OS update package on this TV"
    }
}

Write-Host "3/4  Making couch-tv the home and sending your settings"
$null = Invoke-TvAdb @("shell", "cmd package set-home-activity $HomeAct")
$resLines = (Invoke-TvAdb @("shell", $ResolveCmd)).Output
$Resolved = if ($resLines.Count -gt 0) { $resLines[$resLines.Count - 1].Trim() } else { "" }
if ($Resolved -like 'app.couchtv.launcher/*') {
    Write-Host "     the TV's Home key opens couch-tv itself"
} else {
    Write-Host "     this TV kept its own home ($Resolved) as the one the Home key opens."
    Write-Host "     That is normal on some Google TVs: the Home button watch brings couch-tv back instead."
}

$HomeCfgPy = Join-Path $Here "home-config.py"
$Cfg64 = (& $Py $HomeCfgPy | Out-String).Trim()
$PairingKey = (& $Py $HomeCfgPy --key | Out-String).Trim()
$Ha64 = (& $Py $HomeCfgPy --ha | Out-String).Trim()
$SmartLines = @(& $Py $HomeCfgPy --ha --check | ForEach-Object { $_.ToString().Trim() })
$Tw64 = (& $Py $HomeCfgPy --twitch | Out-String).Trim()
if ($SmartLines.Count -gt 0) { Write-Host "     $($SmartLines[0])" }

if ($SmartLines -contains "doorbell") {
    $null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher SYSTEM_ALERT_WINDOW allow") -IgnoreExit
} else {
    $saw = (Invoke-TvAdb @("shell", "appops get app.couchtv.launcher SYSTEM_ALERT_WINDOW") -IgnoreExit).Output -join "`n"
    if ($saw -match 'allow') {
        $null = Invoke-TvAdb @("shell", "appops set app.couchtv.launcher SYSTEM_ALERT_WINDOW default") -IgnoreExit
    }
}

$BridgeDir = Join-Path $Root "bridge"
function Test-HomeKey {
    param([string]$Key)
    $ErrorActionPreference = "Continue"
    & $Py -c "import sys; sys.path.insert(0, r'$BridgeDir'); import config; sys.exit(0 if config._home(config.CONFIG.get('home') or {}).get('$Key') else 1)" 2>$null
    return ($LASTEXITCODE -eq 0)
}
$AerialsOn = Test-HomeKey "aerials"
if ($AerialsOn) {
    $null = Invoke-TvAdb @("shell", "pm grant app.couchtv.launcher android.permission.READ_EXTERNAL_STORAGE") -IgnoreExit
    $null = Invoke-TvAdb @("shell", "pm grant app.couchtv.launcher android.permission.READ_MEDIA_VIDEO") -IgnoreExit
    Write-Host "     aerial backgrounds: on (storage read access granted)"
} else {
    $null = Invoke-TvAdb @("shell", "pm revoke app.couchtv.launcher android.permission.READ_EXTERNAL_STORAGE") -IgnoreExit
    $null = Invoke-TvAdb @("shell", "pm revoke app.couchtv.launcher android.permission.READ_MEDIA_VIDEO") -IgnoreExit
}

if ($AerialsOn) {
    $saverRaw = (Invoke-TvAdb @("shell", "settings get secure screensaver_components") -IgnoreExit).Output
    $saver = if ($saverRaw.Count -gt 0) { (($saverRaw[0].Trim() -split ',')[0] -split '/')[0] } else { "" }
    if ($saver -match $PkgRegex -and $saver -ne "android" -and $saver -notlike "com.android.*" -and $saver -notlike "com.google.*") {
        $null = Invoke-TvAdb @("shell", "appops set $saver AUTO_REVOKE_PERMISSIONS_IF_UNUSED ignore") -IgnoreExit
        $saverPerms = (Invoke-TvAdb @("shell", "dumpsys package $saver") -IgnoreExit).Output | Where-Object { $_ -match 'granted=false' -and $_ -match 'AUTO_REVOKED' }
        foreach ($perm in @("READ_EXTERNAL_STORAGE", "READ_MEDIA_VIDEO", "READ_MEDIA_IMAGES")) {
            if ($saverPerms -match "android\.permission\.$perm`:") {
                $r = Invoke-TvAdb @("shell", "pm grant $saver android.permission.$perm") -IgnoreExit
                if ($r.ExitCode -eq 0) {
                    Write-Host "     screensaver ($saver): $perm given back (Android had taken it away as unused)"
                }
            }
        }
    }
}

$BridgeUrl = if ($env:BRIDGE_URL) { $env:BRIDGE_URL } else { "none" }
$TvArg = if ($env:TV_ID) { "--es tv $($env:TV_ID)" } else { "" }
$Sets = "--es bridge $BridgeUrl --es config_b64 $Cfg64 --es ha_b64 $Ha64 --es twitch_b64 $Tw64 $TvArg --es key '$PairingKey'"
$Started = (Invoke-TvAdb @("shell", "am force-stop app.couchtv.launcher; am start -n app.couchtv.launcher/.FromComputer $Sets") -IgnoreExit).All -join "`n"
if ([string]::IsNullOrWhiteSpace($Started) -or $Started -match 'Error|Exception|does not exist') {
    $null = Invoke-TvAdb @("shell", "am force-stop app.couchtv.launcher; am start -n $HomeAct $Sets") -IgnoreExit
}

$HasStockHome = @($Present | Where-Object { $_ -match $StockHomesRegex }).Count -gt 0
if ($HasStockHome) {
    $null = Invoke-TvAdb @("shell", "pm grant app.couchtv.launcher android.permission.WRITE_SECURE_SETTINGS") -IgnoreExit
    $curRaw = (Invoke-TvAdb @("shell", "settings get secure enabled_accessibility_services") -IgnoreExit).Output
    $cur = if ($curRaw.Count -gt 0) { $curRaw[0].Trim() } else { "" }
    if (":${cur}:" -like "*:${Watch}:*" -or ":${cur}:" -like "*:app.couchtv.launcher/app.couchtv.launcher.FireWatch:*") {
        $rest = @($cur -split ':' | Where-Object { $_ -and $_ -ne 'null' -and $_ -notmatch 'FireWatch' }) -join ':'
        if ($rest) {
            $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $rest") -IgnoreExit
            $newVal = "$rest`:$Watch"
        } else {
            $null = Invoke-TvAdb @("shell", "settings delete secure enabled_accessibility_services") -IgnoreExit
            $newVal = $Watch
        }
        Start-Sleep -Seconds 2
        $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $newVal") -IgnoreExit
    } else {
        $newVal = if ($cur -and $cur -ne 'null') { "$cur`:$Watch" } else { $Watch }
        $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $newVal") -IgnoreExit
    }
    $null = Invoke-TvAdb @("shell", "settings put secure accessibility_enabled 1") -IgnoreExit
    Write-Host "     the Home button watch is on (the TV's own home may flash up, then couch-tv comes back)"
}

if (Test-HomeKey "app_keys") {
    $KeyWatch = "app.couchtv.launcher/.KeyWatch"
    $null = Invoke-TvAdb @("shell", "pm grant app.couchtv.launcher android.permission.WRITE_SECURE_SETTINGS") -IgnoreExit
    $curRaw = (Invoke-TvAdb @("shell", "settings get secure enabled_accessibility_services") -IgnoreExit).Output
    $cur = if ($curRaw.Count -gt 0) { $curRaw[0].Trim() } else { "" }
    $rest = @($cur -split ':' | Where-Object { $_ -and $_ -ne 'null' -and $_ -notmatch 'KeyWatch' }) -join ':'
    if ($rest) {
        $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $rest") -IgnoreExit
        $newVal = "$rest`:$KeyWatch"
    } else {
        $null = Invoke-TvAdb @("shell", "settings delete secure enabled_accessibility_services") -IgnoreExit
        $newVal = $KeyWatch
    }
    Start-Sleep -Seconds 2
    $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $newVal") -IgnoreExit
    $null = Invoke-TvAdb @("shell", "settings put secure accessibility_enabled 1") -IgnoreExit
    Write-Host "     the remote's app buttons are on (home.app_keys)"
}

$KeepName = if ($TvName -eq "living-room") { "keep-disabled.json" } else { "keep-disabled.$TvName.json" }
$KeepPath = Join-Path $Root "bridge\data\$KeepName"
if ($env:BRIDGE_URL) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $KeepPath) | Out-Null
    $json = ConvertTo-Json -InputObject @($NewList.ToArray()) -Compress
    Write-Utf8NoBom -Path $KeepPath -Lines @($json)
}

foreach ($try in 1..3) {
    $null = Invoke-TvAdb @("shell", "cmd package set-home-activity $HomeAct") -IgnoreExit
    $dl = (Invoke-TvAdb @("shell", "cmd shortcut get-default-launcher") -IgnoreExit).Output
    $Now = ($dl | Where-Object { $_ -match 'Launcher' } | Select-Object -First 1)
    if ($Now -like '*app.couchtv.launcher/*') { break }
    Start-Sleep -Seconds 1
}

Write-Host "4/4  Pressing Home"
$null = Invoke-TvAdb @("keys", "HOME") -IgnoreExit
Start-Sleep -Seconds 3

if ($HasStockHome) {
    foreach ($try in 1..3) {
        Start-Sleep -Seconds 5
        $curRaw = (Invoke-TvAdb @("shell", "settings get secure enabled_accessibility_services") -IgnoreExit).Output
        $onRaw = (Invoke-TvAdb @("shell", "settings get secure accessibility_enabled") -IgnoreExit).Output
        $cur = if ($curRaw.Count -gt 0) { $curRaw[0].Trim() } else { "" }
        $on = if ($onRaw.Count -gt 0) { $onRaw[0].Trim() } else { "" }
        if ((":${cur}:" -like "*:${Watch}:*" -or ":${cur}:" -like "*:app.couchtv.launcher/app.couchtv.launcher.FireWatch:*") -and $on -eq "1") {
            break
        }
        Write-Host "     the Home button watch had dropped off again (try $try): switching it back on"
        $rest = @($cur -split ':' | Where-Object { $_ -and $_ -ne 'null' -and $_ -notmatch 'FireWatch' }) -join ':'
        $newVal = if ($rest) { "$rest`:$Watch" } else { $Watch }
        $null = Invoke-TvAdb @("shell", "settings put secure enabled_accessibility_services $newVal; settings put secure accessibility_enabled 1") -IgnoreExit
    }
}

Write-Host "switched off (undo list): $ListPath"
if (Test-Path $ListPath) { Get-Content -Path $ListPath -Encoding UTF8 }

$ping = Invoke-TvAdb @("ping") -IgnoreExit
if ($ping.ExitCode -eq 0) {
    $frontLines = (Invoke-TvAdb @("shell", "dumpsys window | grep -m1 mCurrentFocus") -IgnoreExit).Output
    $front = if ($frontLines.Count -gt 0) { $frontLines[0] } else { "" }
    if ($front -like '*app.couchtv.launcher*') {
        Write-Host "home screen now: couch-tv"
    } else {
        $short = ($front -replace '\s+', ' ').Trim()
        if ($short.Length -gt 120) { $short = $short.Substring(0, 120) }
        Write-Host "home screen now: $short"
        Write-Host "couch-tv is not in front yet. Press Home on the remote. If the TV's own home stays, open"
        Write-Host "Settings, Accessibility (under System or Device Preferences) and check Home button watch is on."
    }
    Write-Host "Done. The TV is still reachable. Its own home screen and setup wizard are still on, so the"
    Write-Host "TV has them when it next starts."
} else {
    Write-Host ""
    Write-Host "Done on the TV, but this computer can no longer reach it. Check the TV is on and on the"
    Write-Host "Wi-Fi, then run this same command again: it is safe to repeat. See `"If something is stuck`""
    Write-Host "in docs/UNINSTALL.md."
    exit 2
}
