# First-time setup. Run once from this folder.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -q -r requirements.txt
& $py manage.py migrate
& $py manage.py setup_forum
Write-Host "Ready. Start with .\run.ps1"
