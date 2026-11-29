param([Parameter(Mandatory=$true)][string]$RunRoot, [Parameter(Mandatory=$true)][string]$WindowTitle)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$initial = Get-Content -LiteralPath (Join-Path $RunRoot 'initial.json') -Raw | ConvertFrom-Json
$form = New-Object System.Windows.Forms.Form
$form.Text = $WindowTitle
$form.Size = New-Object System.Drawing.Size(760, 550)
$form.StartPosition = 'CenterScreen'
$form.Font = New-Object System.Drawing.Font('Segoe UI', 11)
$form.BackColor = [System.Drawing.Color]::FromArgb(242,245,243)
$editors = @{}
$i = 0
foreach ($field in @('title','body','filename','folder')) {
    $label = New-Object System.Windows.Forms.Label
    $label.Text = $field
    $label.Location = New-Object System.Drawing.Point(24, (30 + $i * 85))
    $label.AutoSize = $true
    $editor = New-Object System.Windows.Forms.TextBox
    $editor.Name = $field
    $editor.AccessibleName = $field
    $editor.Text = $initial.$field
    $editor.Location = New-Object System.Drawing.Point(150, (26 + $i * 85))
    $editor.Size = New-Object System.Drawing.Size(560, 60)
    $editor.Multiline = $true
    $form.Controls.Add($label)
    $form.Controls.Add($editor)
    $editors[$field] = $editor
    $i++
}
$save = New-Object System.Windows.Forms.Button
$save.Name = 'save'
$save.AccessibleName = 'Save'
$save.Text = 'Save'
$save.Location = New-Object System.Drawing.Point(150, 390)
$save.Size = New-Object System.Drawing.Size(140, 42)
$status = New-Object System.Windows.Forms.Label
$status.Text = 'Unsaved'
$status.Location = New-Object System.Drawing.Point(310, 400)
$status.Size = New-Object System.Drawing.Size(400, 50)
$save.Add_Click({
    try {
        $state = [ordered]@{owner=$initial.owner}
        foreach ($field in @('title','body','filename','folder')) { $state[$field] = $editors[$field].Text }
        if ($state.folder -notmatch '^[A-Za-z0-9_-]+$' -or $state.filename -notmatch '^[A-Za-z0-9_.-]+\.txt$') {
            throw 'Use simple folder and .txt file names'
        }
        $workspace = Join-Path $RunRoot 'workspace'
        $directory = Join-Path $workspace $state.folder
        [System.IO.Directory]::CreateDirectory($directory) | Out-Null
        $target = Join-Path $directory $state.filename
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($target, ($state.title + "`n" + $state.body), $utf8)
        $old = Join-Path (Join-Path $workspace $initial.folder) $initial.filename
        if ($old -ne $target -and (Test-Path -LiteralPath $old)) { Remove-Item -LiteralPath $old }
        $temp = Join-Path $RunRoot 'state.json.tmp'
        [System.IO.File]::WriteAllText($temp, ($state | ConvertTo-Json), $utf8)
        Move-Item -LiteralPath $temp -Destination (Join-Path $RunRoot 'state.json') -Force
        $status.Text = 'Saved successfully'
    } catch { $status.Text = 'Save failed: ' + $_.Exception.Message }
})
$form.Controls.Add($save)
$form.Controls.Add($status)
[System.Windows.Forms.Application]::Run($form)
