# Explicit one-time host setup. Only HypervisorPlatform is requested; never reboot.
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$vmAccelerationResult = [ordered]@{
    feature = 'HypervisorPlatform'
    apply_requested = [bool]$Apply
    host_restarted = $false
    created_utc = [DateTime]::UtcNow.ToString('o')
}
$vmAccelerationResultPath = Join-Path $PSScriptRoot 'whpx-enable-result.json'
$vmAccelerationExitCode = 0
try {
    $vmAccelerationIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $vmAccelerationPrincipal = New-Object Security.Principal.WindowsPrincipal($vmAccelerationIdentity)
    if (-not $vmAccelerationPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Administrator elevation is required for Windows feature servicing.'
    }
    $vmAccelerationBefore = Get-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform
    $vmAccelerationResult.before = [string]$vmAccelerationBefore.State
    $vmAccelerationResult.restart_needed = $false
    if ($Apply -and $vmAccelerationBefore.State -ne 'Enabled') {
        $vmAccelerationChange = Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart
        $vmAccelerationResult.restart_needed = [bool]$vmAccelerationChange.RestartNeeded
    }
    $vmAccelerationAfter = Get-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform
    $vmAccelerationResult.after = [string]$vmAccelerationAfter.State
    $vmAccelerationResult.success = $vmAccelerationAfter.State -in @('Enabled','EnablePending')
    if ($vmAccelerationAfter.State -eq 'EnablePending') { $vmAccelerationResult.restart_needed = $true }
}
catch {
    $vmAccelerationResult.success = $false
    $vmAccelerationResult.error = $_.Exception.Message
    $vmAccelerationExitCode = 1
}
finally {
    $vmAccelerationJson = $vmAccelerationResult | ConvertTo-Json -Depth 5
    $vmAccelerationJson | Set-Content -LiteralPath $vmAccelerationResultPath -Encoding UTF8
    Write-Output $vmAccelerationJson
}
exit $vmAccelerationExitCode
