# Start the system.
#   .\run.ps1          this computer only, no sign-in, http://127.0.0.1:8000
#   .\run.ps1 -Lan     office network, HTTPS with sign-in, port 8443
param([switch]$Lan, [switch]$NewCertificate, [int]$Port = 0)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Not set up yet. Run .\setup.ps1 (or double-click setup.cmd) first." -ForegroundColor Red; exit 1 }
& $py manage.py migrate -v 0
if ($Lan) {
    if (-not $Port) { $Port = 8443 }
    $options = @("serve.py", "--lan", "--port", $Port)
    if ($NewCertificate) { $options += "--new-certificate" }
    & $py @options
} else {
    $env:FORUM_REQUIRE_LOGIN = ""
    if (-not $Port) { $Port = 8000 }
    Write-Host "Open http://127.0.0.1:$Port  (Ctrl+C to stop)"
    & $py -m waitress "--listen=127.0.0.1:$Port" --max-request-body-size=4294967296 config.wsgi:application
}
