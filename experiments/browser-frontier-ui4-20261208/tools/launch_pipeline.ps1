# Starts tools/pipeline.py through WMI (Win32_Process.Create), hidden, so the driver is created by WmiPrvSE.exe
# outside the Claude chat's kill-on-close job and survives the chat ending (user rule: no visible windows).
# Usage: pwsh -File launch_pipeline.ps1 [-ScreenWindows 6] [-MeasurementWindows 10]
param(
    [int]$ScreenWindows = 6,
    [int]$MeasurementWindows = 10
)
$ErrorActionPreference = 'Stop'
$tier = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$project = (Resolve-Path (Join-Path $tier '..\..')).Path
$python = Join-Path $project '.venv\Scripts\python.exe'
$driver = Join-Path $tier 'tools\pipeline.py'
$log = Join-Path $tier 'pipeline-driver.out'
$inner = '"{0}" -u "{1}" --screen-windows {2} --measurement-windows {3} >> "{4}" 2>&1' -f $python, $driver, $ScreenWindows, $MeasurementWindows, $log
$commandLine = 'cmd.exe /d /s /c "' + $inner + '"'
$startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
$result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = $commandLine; CurrentDirectory = (Join-Path $tier 'tools'); ProcessStartupInformation = $startup
}
if ($result.ReturnValue -ne 0) { throw "Win32_Process.Create returned $($result.ReturnValue)" }
"cmd pid $($result.ProcessId)"
"log $log"
