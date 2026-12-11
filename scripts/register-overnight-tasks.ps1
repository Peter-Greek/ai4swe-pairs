# Register only the two approved one-shot wake/stop tasks. No inference here.
$ErrorActionPreference = 'Stop'
$taskProjectPath = Split-Path $PSScriptRoot -Parent
$nightPlanPath = Join-Path $taskProjectPath 'experiments\overnight-conductor-20261116\prepared-30min\plan.json'
$nightHelperPath = Join-Path $taskProjectPath 'scripts\overnight-scheduler.py'
$nightPythonPath = Join-Path $taskProjectPath '.venv\Scripts\pythonw.exe'
$nightEvidencePath = Join-Path $taskProjectPath 'experiments\overnight-conductor-20261116'
$nightUserName = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
if (-not (Test-Path -LiteralPath $nightPythonPath)) { throw 'Prepared project Pythonw executable missing' }
$nightPrincipal = New-ScheduledTaskPrincipal -UserId $nightUserName -LogonType Interactive -RunLevel Limited
$nightSchedules = @(
    @{ Name = 'AI4SWE-20261116-Wake'; Operation = 'wake'; Time = '2026-11-16T02:58:00-05:00'; Limit = [TimeSpan]::FromMinutes(485) },
    @{ Name = 'AI4SWE-20261116-Stop'; Operation = 'stop'; Time = '2026-11-16T11:00:00-05:00'; Limit = [TimeSpan]::FromMinutes(3) }
)
$nightVerification = @()
foreach ($nightItem in $nightSchedules) {
    $nightArguments = '-I "' + $nightHelperPath + '" ' + $nightItem.Operation + ' --plan "' + $nightPlanPath + '"'
    $nightAction = New-ScheduledTaskAction -Execute $nightPythonPath -Argument $nightArguments -WorkingDirectory $taskProjectPath
    $nightTrigger = New-ScheduledTaskTrigger -Once -At ([DateTimeOffset]::Parse($nightItem.Time).LocalDateTime)
    $nightTrigger.EndBoundary = '2026-11-16T11:59:59-05:00'
    $nightSettings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit $nightItem.Limit
    $nightDefinition = New-ScheduledTask -Action $nightAction -Trigger $nightTrigger -Settings $nightSettings -Principal $nightPrincipal -Description 'AI4SWE Nov 16 single approved window. Wake/stop only; never starts models or renews an AI conductor lease.'
    Register-ScheduledTask -TaskName $nightItem.Name -TaskPath '\' -InputObject $nightDefinition -Force | Out-Null
    $nightRegistered = Get-ScheduledTask -TaskName $nightItem.Name -TaskPath '\'
    $nightInfo = Get-ScheduledTaskInfo -InputObject $nightRegistered
    Export-ScheduledTask -InputObject $nightRegistered | Set-Content -LiteralPath (Join-Path $nightEvidencePath ($nightItem.Name + '.xml')) -Encoding utf8
    $nightVerification += [pscustomobject]@{
        TaskName = $nightRegistered.TaskName
        State = [string]$nightRegistered.State
        StartBoundary = $nightRegistered.Triggers[0].StartBoundary
        NextRunTime = $nightInfo.NextRunTime.ToString('o')
        WakeToRun = $nightRegistered.Settings.WakeToRun
        ExecutionTimeLimit = $nightRegistered.Settings.ExecutionTimeLimit
        Principal = $nightRegistered.Principal.UserId
        LogonType = [string]$nightRegistered.Principal.LogonType
        RunLevel = [string]$nightRegistered.Principal.RunLevel
        Action = $nightRegistered.Actions[0].Execute
        Arguments = $nightRegistered.Actions[0].Arguments
        LastRunTime = $nightInfo.LastRunTime.ToString('o')
    }
}
$nightVerification | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $nightEvidencePath 'windows-tasks.json') -Encoding utf8
$nightVerification | ConvertTo-Json -Depth 5
