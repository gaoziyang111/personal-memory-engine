param(
    [string]$DataDir = "$env:LOCALAPPDATA\personal-memory-engine"
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$SmokeData = Join-Path $ProjectRoot ("work\mcp-smoke-" + (Get-Date -Format "yyyyMMddHHmmssfff"))
$env:SMOKE_DATA = $SmokeData
$env:PME_DATA_DIR = $DataDir
& "$ProjectRoot\.venv\Scripts\python.exe" (Join-Path $ProjectRoot "scripts\smoke_mcp_inner.py")
