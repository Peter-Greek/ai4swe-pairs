param(
    [Parameter(Mandatory = $true)][string]$Output,
    [Parameter(Mandatory = $true)][string]$Calibration
)
# Finite local research job. This does not schedule a supervising AI conversation.
$ErrorActionPreference = 'Stop'
$compactProjectPath = Split-Path $PSScriptRoot -Parent
$compactOutputPath = (Resolve-Path -LiteralPath $Output).Path
$compactCalibrationPath = (Resolve-Path -LiteralPath $Calibration).Path
$compactPlan = Get-Content -Raw -LiteralPath (Join-Path $compactOutputPath 'plan.json') | ConvertFrom-Json
if ($compactPlan.version -ne 'compact-coding-campaign-2') { throw 'Unsupported frozen campaign' }
$compactPythonPath = Join-Path $compactProjectPath '.venv\Scripts\pythonw.exe'
$compactUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$compactTaskName = 'AI4SWE-Compact-' + (Split-Path $compactOutputPath -Leaf)
$compactArguments = '-m ai4swe compact daemon --output "' + $compactOutputPath + '" --calibration-output "' + $compactCalibrationPath + '"'
$compactAction = New-ScheduledTaskAction -Execute $compactPythonPath -Argument $compactArguments -WorkingDirectory $compactProjectPath
$compactTriggers = @(
    (New-ScheduledTaskTrigger -Daily -At '03:00'),
    (New-ScheduledTaskTrigger -AtLogOn -User $compactUser)
)
$compactDeadline = [DateTimeOffset]::Parse($compactPlan.deadline).ToOffset([TimeSpan]::FromHours(-5)).ToString('yyyy-MM-ddTHH:mm:sszzz')
foreach ($compactTrigger in $compactTriggers) { $compactTrigger.EndBoundary = $compactDeadline }
$compactSettings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::FromDays(9))
$compactPrincipal = New-ScheduledTaskPrincipal -UserId $compactUser -LogonType Interactive -RunLevel Limited
$compactDefinition = New-ScheduledTask -Action $compactAction -Trigger $compactTriggers -Settings $compactSettings -Principal $compactPrincipal -Description 'AI4SWE finite coding study. Local deterministic queue; subscription only; no AI supervisor. Ends December 2, 11 AM Eastern. STOP file and frozen-source guard enforced.'
Register-ScheduledTask -TaskName $compactTaskName -TaskPath '\' -InputObject $compactDefinition -Force | Out-Null
$compactRegistered = Get-ScheduledTask -TaskName $compactTaskName -TaskPath '\'
$compactInfo = Get-ScheduledTaskInfo -InputObject $compactRegistered
Export-ScheduledTask -InputObject $compactRegistered | Set-Content -LiteralPath (Join-Path $compactOutputPath 'windows-task.xml') -Encoding utf8
$compactReceipt = [ordered]@{
    task = $compactRegistered.TaskName
    state = [string]$compactRegistered.State
    next_run = $compactInfo.NextRunTime.ToString('o')
    daily_start_eastern = '03:00'
    end_boundary = $compactDeadline
    wake_to_run = $compactRegistered.Settings.WakeToRun
    logon_type = [string]$compactRegistered.Principal.LogonType
    run_level = [string]$compactRegistered.Principal.RunLevel
    executable = $compactPythonPath
    arguments = $compactArguments
    supervising_llm_calls = 0
}
$compactReceipt | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $compactOutputPath 'windows-task.json') -Encoding utf8
$compactReceipt | ConvertTo-Json -Depth 5
