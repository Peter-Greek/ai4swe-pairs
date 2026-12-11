# Starts tools/handoff.py through WMI (Win32_Process.Create), hidden, outside the Claude chat's job, so it outlives
# the chat (user rule: no visible windows). Usage: pwsh -File launch_handoff.ps1 -Pids 70728,38820,59848
param([Parameter(Mandatory = $true)][int[]]$Pids)
$ErrorActionPreference = 'Stop'
$tier = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$project = (Resolve-Path (Join-Path $tier '..\..')).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
$script = Join-Path $tier 'tools\handoff.py'
$log = Join-Path $tier 'handoff.out'
$inner = '"{0}" -u "{1}" --pids {2} >> "{3}" 2>&1' -f $python, $script, ($Pids -join ' '), $log
$commandLine = 'cmd.exe /d /s /c "' + $inner + '"'
$startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
$result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $commandLine; CurrentDirectory = (Join-Path $tier 'tools'); ProcessStartupInformation = $startup
}
if ($result.ReturnValue -ne 0) { throw "Win32_Process.Create returned $($result.ReturnValue)" }
"cmd pid $($result.ProcessId)"
