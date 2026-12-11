# Explicit foreground launch only. Python verifies the frozen plan and clock
# before creating a permit or starting any model process. No auto-start/wait.
$ErrorActionPreference = 'Stop'
$taskProjectPath = Split-Path $PSScriptRoot -Parent
Push-Location -LiteralPath $taskProjectPath
try {
    & '.venv/Scripts/python.exe' -m ai4swe overnight run --plan 'experiments/overnight-conductor-20261116/prepared-30min/plan.json' --confirm START_OVERNIGHT
    if ($LASTEXITCODE -ne 0) { throw 'Overnight run refused or stopped with an error. Read the message above; no fallback was attempted.' }
} finally { Pop-Location }
