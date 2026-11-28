# Builds Buddy.exe. Run from the project folder:   .\build.ps1
# Add -OneFile for a single self-extracting exe (slower to start).
param([switch]$OneFile)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

& $python tools\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "Could not create the icon." }

$mode = if ($OneFile) { "--onefile" } else { "--onedir" }
& $python -m PyInstaller --noconfirm --clean --windowed $mode --name Buddy `
    --icon assets\buddy.ico `
    --hidden-import win32com.client --hidden-import pythoncom `
    --exclude-module tkinter --exclude-module numpy --exclude-module PIL `
    --exclude-module pytest --exclude-module PySide6.QtNetwork `
    buddy.pyw
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$exe = if ($OneFile) { "dist\Buddy.exe" } else { "dist\Buddy\Buddy.exe" }
Write-Host "`nBuilt $exe"
