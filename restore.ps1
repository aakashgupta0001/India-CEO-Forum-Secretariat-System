# Put a backup in place: moves your data to this computer, or rolls back after a problem.
#   .\restore.ps1 "D:\forum-backup-20261204-154213.zip"
# Stop the application first (Ctrl+C in its window). The current data folder is kept, renamed, not deleted.
#   -Force skips the check that the application is stopped (use only when you are sure it is).
param([Parameter(Mandatory = $true)][string]$Backup, [switch]$Force)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path $Backup)) { throw "Backup file not found: $Backup" }
if (-not (Test-Path .venv\Scripts\python.exe)) { throw "Run .\setup.ps1 first." }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path $Backup))
$hasDatabase = $zip.Entries.FullName -contains "forum.sqlite3"
$zip.Dispose()
if (-not $hasDatabase) { throw "This is not a Forum backup (no forum.sqlite3 inside)." }
if (-not $Force -and (Get-NetTCPConnection -LocalPort 8000, 8443 -State Listen -ErrorAction SilentlyContinue)) {
    throw "The application seems to be running (port 8000 or 8443 is in use). Stop it first, then run this again."
}

$staging = "data-restoring"
if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
Expand-Archive -Path $Backup -DestinationPath $staging
if (Test-Path data) {
    $kept = "data-before-restore-$(Get-Date -Format yyyyMMdd-HHmmss)"
    Rename-Item data $kept
    if (Test-Path "$kept\secret_key") { Copy-Item "$kept\secret_key" "$staging\secret_key" }
    Write-Host "Previous data kept in the folder $kept"
}
Rename-Item $staging data
& .\.venv\Scripts\python.exe manage.py migrate -v 0
if ($LASTEXITCODE) { throw "The restored database could not be updated." }
Write-Host "Restored from $Backup. Start with .\run.ps1" -ForegroundColor Green
