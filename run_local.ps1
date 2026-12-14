param(
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python est introuvable. Installe Python 3.11+ puis relance ce script."
}

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Pip = Join-Path $ProjectRoot ".venv\Scripts\pip.exe"

if (-not $SkipInstall) {
    & $Pip install --upgrade pip
    & $Pip install -r requirements.txt -r requirements-dev.txt
}

$env:APP_ENV = "development"
& $Python -m streamlit run (Join-Path $ProjectRoot "app.py")
