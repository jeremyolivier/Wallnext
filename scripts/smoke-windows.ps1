# Install the MSI on a fresh Windows VM and use Wallnext for real: wallpaper
# change, window, scheduled task, screensaver, removal. It changes the account it
# runs in. Screenshots go to $env:RUNNER_TEMP\screenshots.
#
#   scripts/smoke-windows.ps1 <folder holding the MSI>
param([Parameter(Mandatory)][string]$Dist)
$ErrorActionPreference = 'Stop'
if ($env:CI -ne 'true') { throw 'Only meant for a throwaway CI machine.' }

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
Add-Type -Namespace Wallnext -Name Mouse -MemberDefinition @'
[DllImport("user32.dll")]
public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, System.UIntPtr extra);
'@

$shots = (New-Item -ItemType Directory -Force (Join-Path $env:RUNNER_TEMP 'screenshots')).FullName
$data = Join-Path $env:APPDATA 'wallnext'
$history = Join-Path $data 'history.jsonl'
$log = Join-Path $data 'wallnext.log'
$desktopKey = 'HKCU:\Control Panel\Desktop'

function Save-Screenshot([string]$name) {
    try {
        $area = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $image = [System.Drawing.Bitmap]::new($area.Width, $area.Height)
        $graphics = [System.Drawing.Graphics]::FromImage($image)
        $graphics.CopyFromScreen($area.Location, [System.Drawing.Point]::Empty, $area.Size)
        $image.Save((Join-Path $shots "$name.png"))
        $graphics.Dispose()
        $image.Dispose()
    } catch {
        Write-Host "::warning title=Screenshot $name::$($_.Exception.Message)"
    }
}

# Names the failing line in the run's summary.
trap {
    Save-Screenshot 'failure'
    $tail = 'no log'
    if (Test-Path $log) {
        Get-Content $log -Tail 30
        $tail = (Get-Content $log -Tail 3) -join ' | '
    }
    Write-Host "::error title=Windows smoke test::line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message) | $tail"
    if ($window) {
        $seen = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.Condition]::TrueCondition) |
            Where-Object { $_.Current.Name } |
            ForEach-Object { "$($_.Current.ControlType.ProgrammaticName -replace '^ControlType\.') '$($_.Current.Name)'$(if ($_.Current.IsOffscreen) { ' (hidden)' })" }
        Write-Host "::notice title=Elements of the window::$($seen -join '; ')"
    }
    break
}

function Wait-Until([string]$what, [scriptblock]$condition, [int]$seconds = 60) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        $found = & $condition
        if ($found) { return $found }
        Start-Sleep -Seconds 2
    }
    throw "Timed out after $seconds s waiting for $what."
}

# CreateProcess, never the shell: the shell has its own idea of what a .scr does.
function Start-App([string]$path, [string[]]$arguments = @()) {
    $info = [System.Diagnostics.ProcessStartInfo]::new($path)
    foreach ($argument in $arguments) { $info.ArgumentList.Add($argument) }
    $info.UseShellExecute = $false
    [System.Diagnostics.Process]::Start($info)
}

function Invoke-Wallnext {
    $process = Start-App $exe $args
    if (-not $process.WaitForExit(180000)) {
        $process.Kill($true)
        throw "wallnext $args did not finish."
    }
    if ($process.ExitCode) { throw "wallnext $args exited with $($process.ExitCode)." }
    Write-Host "wallnext $args : ok"
}

function Get-Changes {
    if (Test-Path $history) { @(Get-Content $history).Count } else { 0 }
}

# The window through UI Automation, as a screen reader sees it.
function Wait-Window($process) {
    Wait-Until "the window of $($process.ProcessName)" {
        if ($process.HasExited) { throw "Wallnext closed with $($process.ExitCode)." }
        $mine = [System.Windows.Automation.PropertyCondition]::new(
            [System.Windows.Automation.AutomationElement]::ProcessIdProperty, $process.Id)
        [System.Windows.Automation.AutomationElement]::RootElement.FindFirst(
            [System.Windows.Automation.TreeScope]::Children, $mine)
    }
}

function Find-Visible($window, [System.Windows.Automation.ControlType]$type, [string]$name) {
    $ofType = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, $type)
    $window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $ofType) |
        Where-Object { -not $_.Current.IsOffscreen -and (-not $name -or $_.Current.Name -eq $name) }
}

# A real click: selecting a list entry through UI Automation does not open it.
function Invoke-Click($window, $element) {
    $window.SetFocus()
    $box = $element.Current.BoundingRectangle
    [System.Windows.Forms.Cursor]::Position = [System.Drawing.Point]::new(
        [int]($box.X + $box.Width / 2), [int]($box.Y + $box.Height / 2))
    Start-Sleep -Milliseconds 500
    [Wallnext.Mouse]::mouse_event(2, 0, 0, 0, [System.UIntPtr]::Zero)  # left down
    [Wallnext.Mouse]::mouse_event(4, 0, 0, 0, [System.UIntPtr]::Zero)  # left up
}

function Close-App($process) {
    if (-not $process.HasExited) {
        $null = $process.CloseMainWindow()
        if (-not $process.WaitForExit(10000)) { $process.Kill($true) }
    }
}

# --- install --------------------------------------------------------------
$msi = Get-ChildItem $Dist -Filter 'Wallnext-*.msi' |
    Sort-Object { $_.Name -notmatch 'rc\d' } | Select-Object -First 1
if (-not $msi) { throw "No MSI in $Dist." }

function Invoke-Msi([string]$action) {
    $msiLog = Join-Path $env:RUNNER_TEMP 'msi.log'
    $run = Start-Process msiexec -ArgumentList $action, "`"$($msi.FullName)`"", '/qn', '/l*v', "`"$msiLog`"" -Wait -PassThru
    if ($run.ExitCode) {
        Get-Content $msiLog -Tail 40
        throw "msiexec $action exited with $($run.ExitCode)."
    }
}

Invoke-Msi '/i'
$exe = @("$env:LOCALAPPDATA\Programs\Wallnext\wallnext.exe", "$env:ProgramFiles\Wallnext\wallnext.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) { throw 'wallnext.exe is not where the MSI should put it.' }
$scr = [System.IO.Path]::ChangeExtension($exe, '.scr')
if (-not (Test-Path $scr)) { throw 'wallnext.scr is missing.' }
Write-Host "Installed $($msi.Name) in $(Split-Path $exe)"

# --- wallpaper ------------------------------------------------------------
$before = Get-Changes
Invoke-Wallnext set-random
if ((Get-Changes) -ne $before + 1) { throw 'set-random did not record a wallpaper.' }
$picture = (Get-ItemProperty $desktopKey).WallPaper
if ($picture -notlike '*\wallnext\wallpapers\*' -or -not (Test-Path $picture)) {
    throw "Windows shows '$picture', not a Wallnext picture."
}
(New-Object -ComObject Shell.Application).MinimizeAll()
Start-Sleep -Seconds 5
Save-Screenshot '1-desktop'

# How far the screen is from the picture, filling it: told, not enforced, as the
# VM's desktop is not a real screen.
try {
    $shown = [System.Drawing.Bitmap]::new((Join-Path $shots '1-desktop.png'))
    $source = [System.Drawing.Image]::FromFile($picture)
    $expected = [System.Drawing.Bitmap]::new($shown.Width, $shown.Height)
    $scale = [Math]::Max($shown.Width / $source.Width, $shown.Height / $source.Height)
    $graphics = [System.Drawing.Graphics]::FromImage($expected)
    $graphics.DrawImage($source,
        [single](($shown.Width - $source.Width * $scale) / 2),
        [single](($shown.Height - $source.Height * $scale) / 2),
        [single]($source.Width * $scale), [single]($source.Height * $scale))
    $total = 0; $points = 0
    foreach ($x in 1..19) {
        foreach ($y in 1..14) {
            $a = $shown.GetPixel([int]($shown.Width * $x / 20), [int]($shown.Height * $y / 16))
            $b = $expected.GetPixel([int]($shown.Width * $x / 20), [int]($shown.Height * $y / 16))
            $total += [Math]::Abs($a.R - $b.R) + [Math]::Abs($a.G - $b.G) + [Math]::Abs($a.B - $b.B)
            $points += 3
        }
    }
    $difference = [Math]::Round($total / $points, 1)
    $level = if ($difference -gt 40) { 'warning' } else { 'notice' }
    Write-Host "::$level title=Wallpaper on screen::mean difference with the picture: $difference / 255"
    $graphics.Dispose(); $expected.Dispose(); $source.Dispose(); $shown.Dispose()
} catch {
    Write-Host "::warning title=Wallpaper on screen::not measured: $($_.Exception.Message)"
}

# --- window ---------------------------------------------------------------
$app = Start-App $exe
$window = Wait-Window $app
Start-Sleep -Seconds 5
Save-Screenshot '2-window'
$page = Wait-Until 'the Wallpaper page entry' {
    Find-Visible $window ([System.Windows.Automation.ControlType]::ListItem) 'Wallpaper'
}
Invoke-Click $window $page
$next = Wait-Until 'the Next wallpaper button' {
    Find-Visible $window ([System.Windows.Automation.ControlType]::Button) 'Next wallpaper'
}
$before = Get-Changes
$next.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
$null = Wait-Until 'a new wallpaper from the window' { (Get-Changes) -gt $before } 120
Start-Sleep -Seconds 5
Save-Screenshot '3-next-wallpaper'
Close-App $app
Write-Host 'The window opens, and Next wallpaper changes the wallpaper.'

# --- scheduled task -------------------------------------------------------
Invoke-Wallnext schedule install
$task = Get-ScheduledTask -TaskName wallnext
$action = $task.Actions[0]
if ($action.Execute -ne $exe -or $action.Arguments -ne 'set-random') {
    throw "The task runs '$($action.Execute) $($action.Arguments)'."
}
if (@($task.Triggers).Count -ne 2) { throw 'The task should have a time and a logon trigger.' }
Invoke-Wallnext schedule status

function Wait-TaskIdle {
    $null = Wait-Until 'the end of the task' { (Get-ScheduledTask -TaskName wallnext).State -ne 'Running' } 180
}

Wait-TaskIdle
$before = Get-Changes
Invoke-Wallnext schedule start
$null = Wait-Until 'a wallpaper from the task' { (Get-Changes) -gt $before } 180
Wait-TaskIdle
$result = (Get-ScheduledTaskInfo -TaskName wallnext).LastTaskResult
if ($result) { throw "The task ended with $result." }

# The task fires on its own, at the shortest interval.
New-Item -ItemType Directory -Force $data | Out-Null
Set-Content (Join-Path $data 'config.toml') 'interval_seconds = 60'
Invoke-Wallnext schedule install
$before = Get-Changes
$null = Wait-Until 'two timed changes' { (Get-Changes) -ge $before + 2 } 240

Invoke-Wallnext schedule stop
if ((Get-ScheduledTask -TaskName wallnext).State -notin 'Disabled', 'Running') {
    throw 'schedule stop left the task enabled.'
}
Wait-TaskIdle
$before = Get-Changes
Start-Sleep -Seconds 90
if ((Get-Changes) -ne $before) { throw 'The wallpaper still changes after schedule stop.' }
Invoke-Wallnext schedule start
Wait-TaskIdle
Write-Host 'The scheduled task runs on demand and on time, stops and resumes.'
Invoke-Wallnext schedule stop
Wait-TaskIdle

# --- screensaver ----------------------------------------------------------
function Switch-Screensaver {
    $process = Start-App $scr '/c'
    $window = Wait-Window $process
    $box = Wait-Until 'the screensaver check box' {
        $boxes = @(Find-Visible $window ([System.Windows.Automation.ControlType]::CheckBox))
        if ($boxes.Count -eq 1) { $boxes[0] }
    }
    $box.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle()
    return $process
}

function Get-Screensaver { (Get-ItemProperty $desktopKey).'SCRNSAVE.EXE' }

$settings = Switch-Screensaver
$null = Wait-Until 'the screensaver to be registered' { (Get-Screensaver) -like '*wallnext.scr' }
$null = Wait-Until 'screensaver pictures' {
    @(Get-ChildItem (Join-Path $data 'screensaver') -ErrorAction SilentlyContinue).Count -ge 3
} 240
Save-Screenshot '4-screensaver-page'
Close-App $settings

$saver = Start-App $scr '/s'
Start-Sleep -Seconds 20
if ($saver.HasExited) { throw "The screensaver closed by itself, with $($saver.ExitCode)." }
Save-Screenshot '5-screensaver'
$saver.Kill($true)

$settings = Switch-Screensaver
$null = Wait-Until 'the screensaver to be removed' { -not (Get-Screensaver) }
Close-App $settings
Write-Host 'The screensaver turns on, plays and turns off.'

# --- removal --------------------------------------------------------------
Invoke-Msi '/x'
if (Test-Path $exe) { throw 'wallnext.exe is still there after removal.' }
if (Get-ScheduledTask -TaskName wallnext -ErrorAction SilentlyContinue) {
    throw 'The scheduled task is still there after removal.'
}
Write-Host '::notice title=Windows smoke test::all steps passed'
