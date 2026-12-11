param(
    [ValidateSet('login','offline')][string]$Mode = 'login',
    [ValidateRange(1,240)][int]$Minutes = 120,
    [ValidateSet('baseline','interactive','power')][string]$PerformanceProfile,
    [ValidateSet('auto','tcg','whpx')][string]$Accelerator,
    [switch]$Headless
)
$ErrorActionPreference = 'Stop'
$vmProjectPath = Split-Path -Parent $PSScriptRoot
$vmInterpreterPath = Join-Path $vmProjectPath '.venv\Scripts\python.exe'
$vmArguments = @('-m','ai4swe','vm','start','--mode',$Mode,'--minutes',"$Minutes")
if (-not $Headless) { $vmArguments += '--visible' }
if ($PerformanceProfile) { $vmArguments += @('--profile',$PerformanceProfile) }
if ($Accelerator) { $vmArguments += @('--accelerator',$Accelerator) }
Push-Location -LiteralPath $vmProjectPath
try { & $vmInterpreterPath @vmArguments; if ($LASTEXITCODE -ne 0) { throw 'VM did not start; inspect vm status.' } }
finally { Pop-Location }
