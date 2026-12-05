param(
    [string]$DataDir = "$env:LOCALAPPDATA\personal-memory-engine",
    [string]$IndexUrl = "https://pypi.org/simple"
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --index-url $IndexUrl --upgrade pip
& .\.venv\Scripts\python.exe -m pip install --index-url $IndexUrl setuptools wheel
& .\.venv\Scripts\python.exe -m pip install --index-url $IndexUrl -e ".[dev]"
$env:PME_DATA_DIR = $DataDir
& .\.venv\Scripts\personal-memory.exe init
Write-Host "Installed. MCP command: $ProjectRoot\.venv\Scripts\personal-memory-mcp.exe"
Write-Host "Data directory: $DataDir"
