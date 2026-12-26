# Prepares N3 Font: a private Python environment, and where OpenN3Display is.
#   setup.ps1 [<unpacked OpenN3Display portable v0.6.2>]
param([string]$OpenN3Display)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not $OpenN3Display -and (Test-Path openn3display.txt)) { $OpenN3Display = (Get-Content openn3display.txt -TotalCount 1).Trim() }
if (-not $OpenN3Display) { $OpenN3Display = (Read-Host "Folder of the unpacked OpenN3Display v0.6.2").Trim(' "') }
foreach ($f in "bin\adb.exe", "source\src\openn3display\analog.py", "opendji") {
    if (-not (Test-Path (Join-Path $OpenN3Display $f))) { throw "$OpenN3Display has no $f. Pick the folder of the OpenN3Display v0.6.2 portable." }
}
$OpenN3Display = (Resolve-Path $OpenN3Display).Path
Set-Content openn3display.txt $OpenN3Display -Encoding Default
if (-not (Test-Path .venv)) { py -3.12 -m venv .venv; if ($LASTEXITCODE) { throw "Python 3.12 is needed: python.org" } }
& .venv\Scripts\python.exe -m pip install --quiet --only-binary=:all: pillow pyusb libusb-package
if ($LASTEXITCODE) { throw "The Python packages did not install." }
New-Item -ItemType Directory -Force bin | Out-Null
Copy-Item "$OpenN3Display\bin\adb.exe", "$OpenN3Display\bin\AdbWinApi.dll", "$OpenN3Display\bin\AdbWinUsbApi.dll" bin\
Write-Host "Ready. Open N3 Font.cmd."
