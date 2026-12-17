param([string]$Python)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$apps=@(Get-Process -Name geolibre-desktop | Where-Object {$_.MainWindowHandle -ne 0})
if ($apps.Count -ne 1 -or $apps[0].Path -ne (Join-Path $env:LOCALAPPDATA 'GeoLibre Desktop\geolibre-desktop.exe')) {throw 'Expected one installed GeoLibre Desktop window'}
$root=[Windows.Automation.AutomationElement]::FromHandle($apps[0].MainWindowHandle)
function Get-GeoControls {
    $root.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
}
$controls=Get-GeoControls
$menus=@($controls | Where-Object {$_.Current.Name -eq 'Processing' -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button'})
if ($menus.Count -ne 1) {throw 'Processing menu unavailable or ambiguous'}
$pattern=$menus[0].GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
$report=@{app='GeoLibre Desktop'; processing=[string]$pattern.Current.ExpandCollapseState}
if ($Python) {
    if ($report.processing -ne 'Collapsed') {throw 'Processing menu already in use'}
    try {
        $pattern.Expand()
        Start-Sleep -Milliseconds 450
        $report.opened=([string]$pattern.Current.ExpandCollapseState -eq 'Expanded')
        $report.items=@(Get-GeoControls | Where-Object {$_.Current.ControlType.ProgrammaticName -eq 'ControlType.MenuItem' -and $_.Current.Name -notin @('Project','Edit','View','Add Data','Processing','Controls','Plugins','Settings','Help') -and $_.Current.Name -match '^[a-zA-Z][a-zA-Z &().-]{1,45}$'} | ForEach-Object {$_.Current.Name})
    } finally {
        if (@(Get-GeoControls | Where-Object {$_.Current.Name -eq 'Processing' -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Menu'}).Count -eq 1) {
            & $Python (Join-Path $PSScriptRoot 'close_menu.py') $apps[0].MainWindowHandle.ToInt64()
        }
        Start-Sleep -Milliseconds 350
        $report.restored=(@(Get-GeoControls | Where-Object {$_.Current.Name -eq 'Processing' -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button'}).Count -eq 1)
    }
}
$report | ConvertTo-Json -Compress
