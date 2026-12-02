# Install Wallnext with Scoop on a fresh Windows VM, as `scoop install` from a
# release does, then schedule, update and remove it. It changes the account it
# runs in.
#
#   scripts/smoke-scoop.ps1 <folder holding the zip and wallnext.json>
param([Parameter(Mandatory)][string]$Dist)
$ErrorActionPreference = 'Stop'
if ($env:CI -ne 'true') { throw 'Only meant for a throwaway CI machine.' }

$Dist = (Resolve-Path $Dist).Path
$history = Join-Path $env:APPDATA 'wallnext\history.jsonl'
$log = Join-Path $env:APPDATA 'wallnext\wallnext.log'
$scoop = "$env:USERPROFILE\scoop"
$app = "$scoop\apps\wallnext\current"
$server = $null

# Names the failing line in the run's summary.
trap {
    $tail = 'no log'
    if (Test-Path $log) {
        Get-Content $log -Tail 30
        $tail = (Get-Content $log -Tail 3) -join ' | '
    }
    Write-Host "::error title=Scoop test::line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message) | $tail"
    if ($server) { Stop-Process -Id $server.Id -ErrorAction SilentlyContinue }
    break
}

function Wait-Until([string]$what, [scriptblock]$condition, [int]$seconds = 120) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        $found = & $condition
        if ($found) { return $found }
        Start-Sleep -Seconds 2
    }
    throw "Timed out after $seconds s waiting for $what."
}

# In a process of its own: Scoop is not written for our $ErrorActionPreference.
function Invoke-Scoop {
    & "$scoop\shims\scoop.cmd" @args
    if ($LASTEXITCODE) { throw "scoop $args exited with $LASTEXITCODE." }
}

function Invoke-Wallnext {
    $run = Start-Process "$app\wallnext.exe" -ArgumentList $args -PassThru
    if (-not $run.WaitForExit(180000)) { throw "wallnext $args did not finish." }
    if ($run.ExitCode) { throw "wallnext $args exited with $($run.ExitCode)." }
    Write-Host "wallnext $args : ok"
}

function Get-Changes {
    if (Test-Path $history) { @(Get-Content $history).Count } else { 0 }
}

function Assert-Task([string]$when) {
    $program = (Get-ScheduledTask -TaskName wallnext).Actions[0].Execute
    # Through `current`, so that updates keep the schedule working.
    if ($program -ne "$app\wallnext.exe") { throw "$when, the task runs '$program'." }
    $null = Wait-Until 'the end of the task' { (Get-ScheduledTask -TaskName wallnext).State -ne 'Running' }
    $before = Get-Changes
    Invoke-Wallnext schedule start
    $null = Wait-Until "a wallpaper from the task $when" { (Get-Changes) -gt $before } 180
    $null = Wait-Until 'the end of the task' { (Get-ScheduledTask -TaskName wallnext).State -ne 'Running' }
    $result = (Get-ScheduledTaskInfo -TaskName wallnext).LastTaskResult
    if ($result) { throw "$when, the task ended with $result." }
    Write-Host "$when, the scheduled task changes the wallpaper."
}

# Scoop's own installer refuses an administrator unless told: runners are.
$installer = Join-Path $env:RUNNER_TEMP 'install-scoop.ps1'
Invoke-RestMethod https://get.scoop.sh -OutFile $installer
& pwsh -NoProfile -File $installer -RunAsAdmin
if ($LASTEXITCODE) { throw "Scoop did not install." }

# The zip served over HTTP, and the release's manifest pointing there.
$server = Start-Process python -ArgumentList '-m', 'http.server', '8123', '--bind', '127.0.0.1', '--directory', "`"$Dist`"" -PassThru
$work = (New-Item -ItemType Directory -Force (Join-Path $env:RUNNER_TEMP 'scoop-manifest')).FullName
$path = Join-Path $work 'wallnext.json'
$manifest = Get-Content (Join-Path $Dist 'wallnext.json') -Raw | ConvertFrom-Json
$zip = ([uri]$manifest.architecture.'64bit'.url).Segments[-1]
$manifest.architecture.'64bit'.url = "http://127.0.0.1:8123/$zip"
$manifest | ConvertTo-Json -Depth 10 | Set-Content $path
$null = Wait-Until 'the local server' {
    try { Invoke-WebRequest "http://127.0.0.1:8123/wallnext.json" -UseBasicParsing } catch { $null }
} 30

# --- install --------------------------------------------------------------
Invoke-Scoop install $path
foreach ($file in "$app\wallnext.exe", "$app\wallnext.scr", "$scoop\shims\wallnext.exe",
    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Scoop Apps\Wallnext.lnk") {
    if (-not (Test-Path $file)) { throw "$file is missing after scoop install." }
}

# As typed in a terminal: through Scoop's shim.
& "$scoop\shims\wallnext.exe" schedule install
$null = Wait-Until 'the scheduled task' { Get-ScheduledTask -TaskName wallnext -ErrorAction SilentlyContinue } 60
Assert-Task 'after scoop install'

$window = Start-Process "$app\wallnext.exe" -PassThru
Start-Sleep -Seconds 15
if ($window.HasExited) { throw "The window closed with $($window.ExitCode)." }
$window.Kill($true)
$window.WaitForExit()

# --- update ---------------------------------------------------------------
Copy-Item (Join-Path $Dist $zip) (Join-Path $Dist 'wallnext-99.0.0-win64.zip')
$manifest.version = '99.0.0'
$manifest.architecture.'64bit'.url = 'http://127.0.0.1:8123/wallnext-99.0.0-win64.zip'
$manifest | ConvertTo-Json -Depth 10 | Set-Content $path
Invoke-Scoop update wallnext
# `current` is a junction to the folder of the installed version.
$installed = Split-Path (@((Get-Item $app).Target)[0]) -Leaf
if ($installed -ne '99.0.0') { throw "scoop update left version $installed." }
Assert-Task 'after scoop update'

# --- removal --------------------------------------------------------------
Invoke-Scoop uninstall wallnext
if (Test-Path "$app\wallnext.exe") { throw 'wallnext.exe is still there after removal.' }
if (Get-ScheduledTask -TaskName wallnext -ErrorAction SilentlyContinue) {
    throw 'The scheduled task is still there after removal.'
}
Stop-Process -Id $server.Id
Write-Host '::notice title=Scoop test::all steps passed'
