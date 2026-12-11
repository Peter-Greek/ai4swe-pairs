param([string]$Python = 'python', [switch]$SkipBrowser)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    & $Python -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ is required'"
    if ($LASTEXITCODE -ne 0) { throw 'Select Python 3.11+ with -Python path/to/python.exe' }
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
    & '.venv/Scripts/python.exe' -m pip install -e '.[tools,dev,sandbox]'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
    & '.venv/Scripts/python.exe' -m ai4swe sandbox prepare
    if ($LASTEXITCODE -ne 0) { throw 'Sandbox preparation failed; no host execution fallback' }
    if (-not $SkipBrowser) {
        & '.venv/Scripts/python.exe' -m playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw 'Browser installation failed' }
    }
    & '.venv/Scripts/python.exe' -m pip freeze | Set-Content -LiteralPath requirements-lock.txt -Encoding utf8
} finally { Pop-Location }
