$ErrorActionPreference = 'Stop'
$vmProjectPath = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $vmProjectPath
try { & (Join-Path $vmProjectPath '.venv\Scripts\python.exe') -m ai4swe vm stop }
finally { Pop-Location }
