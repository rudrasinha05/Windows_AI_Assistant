<#
.SYNOPSIS
    Mirrors the canonical SILVI project from the current workspace into C:\Users\rudra\SILVI-Windows-AI-Assistant.
    Run this outside the sandbox if you want SILVI at C:\Users\rudra\SILVI-Windows-AI-Assistant.
#>
param(
    [string]$TargetRoot = "C:\Users\rudra\SILVI-Windows-AI-Assistant"
)
$SourceRoot = Split-Path -Parent $PSScriptRoot
if (Test-Path $TargetRoot) {
    Write-Warning "Destination already exists: $TargetRoot. Aborting overwrite."
    exit 1
}
$exclude = @("BABA_V5", ".venv", "__pycache__", "e2e_logs", "logs", "cache", "models")
New-Item -ItemType Directory -Force -Path $TargetRoot | Out-Null
robocopy $SourceRoot $TargetRoot /E /XD $exclude /NFL /NDL /NJH /NJS | Out-Null
Write-Host "SILVI mirrored cleanly to $TargetRoot (originals in $SourceRoot preserved)."
