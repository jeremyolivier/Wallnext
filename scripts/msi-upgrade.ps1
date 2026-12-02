# Install the MSI of a release candidate, then its final release over it, and check
# that only one Wallnext is left each time. Only meant for a throwaway CI machine:
# run after `just msi` on a release candidate.
$ErrorActionPreference = 'Stop'
if ($env:CI -ne 'true') { throw 'Only meant for a throwaway CI machine.' }

$root = Split-Path $PSScriptRoot -Parent
$dist = Join-Path $root 'build\dist'
$candidate = uv version --short --color never --project $root
$final = $candidate -replace 'rc\d+$'
if ($final -eq $candidate) { throw "$candidate is not a release candidate." }

$exe = (Get-Item (Join-Path $root 'build\main.dist\wallnext.exe')).VersionInfo.FileVersion
if (-not $exe.StartsWith($final)) { throw "The exe is numbered $exe, not $final." }

just --set version $final msi
if ($LASTEXITCODE) { throw 'The final MSI did not build.' }

function Invoke-Msi([string]$action, [string]$msi) {
    $log = Join-Path $env:RUNNER_TEMP 'msi.log'
    $run = Start-Process msiexec -ArgumentList $action, "`"$msi`"", '/qn', '/l*v', "`"$log`"" -Wait -PassThru
    if ($run.ExitCode) {
        Get-Content $log -Tail 40
        throw "msiexec $action $msi exited with $($run.ExitCode)."
    }
}

# Every installed product sharing Wallnext's UpgradeCode.
function Get-WallnextCount {
    $installer = New-Object -ComObject WindowsInstaller.Installer
    @($installer.RelatedProducts('{056C9926-70BC-4E71-84D0-34A0D591C290}')).Count
}

function Assert-Count([int]$expected, [string]$after) {
    $count = Get-WallnextCount
    if ($count -ne $expected) { throw "$count Wallnext installed after $after, expected $expected." }
    Write-Host "${after}: $count installed"
}

$candidateMsi = Join-Path $dist "Wallnext-$candidate.msi"
$finalMsi = Join-Path $dist "Wallnext-$final.msi"

Invoke-Msi '/i' $candidateMsi
Assert-Count 1 "the candidate $candidate"
Invoke-Msi '/i' $finalMsi
Assert-Count 1 "the final $final over it"
Invoke-Msi '/x' $finalMsi
Assert-Count 0 'the removal'
