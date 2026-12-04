# First-time setup. Run once from this folder (or double-click setup.cmd). Safe to run again.
#   .\setup.ps1        install the application
#   .\setup.ps1 -AI    also download the AI model for the Assistant (2.5 GB; Ollama must be installed first)
param([switch]$AI)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Find-Python {
    foreach ($candidate in @(@("py", "-3.12"), @("python"), @("py", "-3"))) {
        try {
            $version = & $candidate[0] $candidate[1..9] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and [version]$version -ge [version]"3.12") { return , $candidate }
        } catch { }
    }
    return $null
}

if (-not (Test-Path .venv\Scripts\python.exe)) {
    $python = Find-Python
    if (-not $python) {
        Write-Host "Python 3.12 or newer was not found." -ForegroundColor Red
        Write-Host "Install it from https://www.python.org/downloads/windows/ and tick 'Add python.exe to PATH',"
        Write-Host "then close this window, open a new one and run setup again."
        exit 1
    }
    Write-Host "Creating the Python environment..."
    & $python[0] $python[1..9] -m venv .venv
    if ($LASTEXITCODE) { throw "Could not create the Python environment." }
}
$py = ".\.venv\Scripts\python.exe"
Write-Host "Installing packages (needs internet the first time)..."
& $py -m pip install -q --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE) { throw "Package installation failed. Check the internet connection and run setup again." }
& $py manage.py migrate -v 0
if ($LASTEXITCODE) { throw "Database setup failed." }
& $py manage.py setup_forum
if ($LASTEXITCODE) { throw "Initial setup failed." }

# Optional parts: report what is missing, change nothing.
Write-Host ""
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama -and (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")) {
    $ollama = Get-Item "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
}
$model = if ($env:FORUM_AI_MODEL) { $env:FORUM_AI_MODEL } else { "qwen3:4b-instruct" }
if (-not $ollama) {
    Write-Host "Assistant: Ollama is not installed, so the Assistant page will say the AI is not running." -ForegroundColor Yellow
    Write-Host "           Everything else works. See SETUP.md, step 5, to add it."
} else {
    $exe = if ($ollama.Source) { $ollama.Source } else { $ollama.FullName }
    if ($AI) {
        Write-Host "Downloading the AI model $model (2.5 GB)..."
        & $exe pull $model
    }
    $have = (& $exe list 2>$null) -match [regex]::Escape($model)
    if ($have) { Write-Host "Assistant: ready (Ollama with $model)." -ForegroundColor Green }
    else { Write-Host "Assistant: Ollama is installed but the model is missing. Run: .\setup.ps1 -AI" -ForegroundColor Yellow }
}
Write-Host ""
Write-Host "Ready. Start with .\run.ps1 (or double-click start.cmd), then open http://127.0.0.1:8000" -ForegroundColor Green
