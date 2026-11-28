# Velluma macOS-style prototype launcher (Windows).
# Standalone local HTML preview: no backend, Vite, Electron, or network required.
[CmdletBinding()]
param(
    [ValidateSet("writing", "library", "world", "style", "review", "binding", "export")]
    [string]$View = "writing",

    [ValidateSet("light", "dark")]
    [string]$Mode = "light",

    [switch]$ReduceMotion,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
# ValidateSet is case-insensitive; the prototype's URL parser is not.
$View = $View.ToLowerInvariant()
$Mode = $Mode.ToLowerInvariant()
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\.."))
$Prototype = Join-Path $ProjectRoot "docs\design\velluma-one\prototype-macos.html"

if (-not (Test-Path -LiteralPath $Prototype -PathType Leaf)) {
    throw "Prototype not found: $Prototype"
}

$Query = "view=$View&mode=$Mode"
if ($ReduceMotion) {
    $Query += "&motion=reduce"
}
$Uri = ([System.Uri]$Prototype).AbsoluteUri + "?" + $Query

Write-Host "Velluma macOS-style prototype" -ForegroundColor Cyan
Write-Host "  View:  $View"
Write-Host "  Mode:  $Mode"
Write-Host "  Motion: $(if ($ReduceMotion) { 'reduce' } else { 'standard' })"
Write-Host "  URL:   $Uri"

if ($DryRun) {
    Write-Host "DryRun complete; no browser was opened." -ForegroundColor Yellow
    return
}

Start-Process $Uri
Write-Host "Opened in the default browser. This is a local demo, not the production app." -ForegroundColor Green
