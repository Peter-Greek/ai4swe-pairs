# This sets a persistent stop file; it does not touch unrelated PC processes.
$ErrorActionPreference = 'Stop'
$taskProjectPath = Split-Path $PSScriptRoot -Parent
Push-Location -LiteralPath $taskProjectPath
try {
    & '.venv/Scripts/python.exe' -m ai4swe overnight stop
    if ($LASTEXITCODE -ne 0) { throw 'Could not request stop. Use Ctrl+C in the run terminal.' }
} finally { Pop-Location }
