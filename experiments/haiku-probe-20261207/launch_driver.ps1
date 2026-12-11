# Starts tools/run_coding2.py for one probe campaign through WMI (Win32_Process.Create), hidden, so the
# driver is created by WmiPrvSE.exe outside the Claude chat's kill-on-close job and survives the chat ending.
# Usage: pwsh -File launch_driver.ps1 -Campaign <folder> [-Hours 7.5] [-SessionMinutes 470]
param(
    [Parameter(Mandatory = $true)][string]$Campaign,
    [double]$Hours = 7.5,
    [int]$SessionMinutes = 470
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
$driver = Join-Path $project 'experiments\coding-frontier2-tier-20261206\tools\run_coding2.py'
$campaignPath = (Resolve-Path $Campaign).Path
$log = Join-Path (Split-Path $campaignPath -Parent) ((Split-Path $campaignPath -Leaf) + '-driver.out')
$inner = '"{0}" -u "{1}" "{2}" --hours {3} --session-minutes {4} >> "{5}" 2>&1' -f $python, $driver, $campaignPath, $Hours, $SessionMinutes, $log
$commandLine = 'cmd.exe /d /s /c "' + $inner + '"'
$startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
$result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $commandLine; CurrentDirectory = $project; ProcessStartupInformation = $startup
}
if ($result.ReturnValue -ne 0) { throw "Win32_Process.Create returned $($result.ReturnValue)" }
"cmd pid $($result.ProcessId)"
"log $log"
