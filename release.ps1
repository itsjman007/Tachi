# Makes a new version on this PC: raises the number, tests, builds the exe, the installer and checksums.txt. It uploads nothing.
#   .\release.ps1 1.0.1
param([Parameter(Mandatory = $true)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }
$file = Join-Path $PSScriptRoot 'crow\__init__.py'
$old = [IO.File]::ReadAllText($file)
[IO.File]::WriteAllText($file, ($old -replace '(?m)^VERSION = "[^"]*"', "VERSION = `"$Version`""))
$done = $false
try {
    & $python -m pytest tests -q
    if ($LASTEXITCODE) { throw 'A test failed. Nothing was built.' }
    & $python tools\build.py
    if ($LASTEXITCODE) { throw 'The build failed.' }
    $done = $true
} finally {
    if (-not $done) { [IO.File]::WriteAllText($file, $old) }      # the old number comes back
}
Write-Host "Ready: installer\Tachi-Setup-$Version.exe and installer\checksums.txt"
