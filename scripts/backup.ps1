param(
    [string]$DataDir = "$env:LOCALAPPDATA\personal-memory-engine"
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$env:PME_DATA_DIR = $DataDir
& "$ProjectRoot\.venv\Scripts\personal-memory.exe" backup
