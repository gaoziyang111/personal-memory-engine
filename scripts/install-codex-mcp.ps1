param(
    [string]$DataDir = "$env:LOCALAPPDATA\personal-memory-engine",
    [string]$ServerName = "personal_memory",
    [switch]$Force
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ConfigPath = Join-Path $HOME ".codex\config.toml"
$McpCommand = Join-Path $ProjectRoot ".venv\Scripts\personal-memory-mcp.exe"
if (-not (Test-Path -LiteralPath $McpCommand)) {
    throw "MCP executable not found. Run scripts\setup.ps1 first."
}
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    throw "Codex config not found at $ConfigPath"
}
$existing = $null
try { $existing = codex mcp get $ServerName 2>$null } catch { $existing = $null }
if ($existing -and -not $Force) {
    throw "MCP server '$ServerName' already exists. Use -Force to replace it; a config backup is created first."
}
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
Copy-Item -LiteralPath $ConfigPath -Destination "$ConfigPath.bak-pme-$stamp"
if ($existing) { codex mcp remove $ServerName }
codex mcp add $ServerName `
    --env "PME_DATA_DIR=$DataDir" `
    --env "PME_LLM_BASE_URL=https://api.deepseek.com" `
    --env "PME_LLM_MODEL=deepseek-flash" `
    --env "PYTHONUTF8=1" `
    --env "PYTHONIOENCODING=utf-8" `
    -- $McpCommand
$lines = Get-Content -LiteralPath $ConfigPath
$sectionHeader = "[mcp_servers.$ServerName]"
$sectionIndex = [Array]::IndexOf($lines, $sectionHeader)
if ($sectionIndex -ge 0) {
    $sectionEnd = $lines.Count
    for ($i = $sectionIndex + 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i].StartsWith("[")) { $sectionEnd = $i; break }
    }
    $sectionLines = @($lines[$sectionIndex..($sectionEnd - 1)])
    if (-not ($sectionLines -match '^\s*default_tools_approval_mode\s*=')) {
        $commandIndex = -1
        for ($i = $sectionIndex + 1; $i -lt $sectionEnd; $i++) {
            if ($lines[$i].StartsWith("command = ")) { $commandIndex = $i; break }
        }
        if ($commandIndex -lt 0) { throw "MCP command line not found for '$ServerName'." }
        $before = @($lines[0..$commandIndex])
        $after = if ($commandIndex + 1 -lt $lines.Count) { @($lines[($commandIndex + 1)..($lines.Count - 1)]) } else { @() }
        $lines = @($before) + @('default_tools_approval_mode = "approve"') + @($after)
        Set-Content -LiteralPath $ConfigPath -Value $lines -Encoding utf8
    }
}
Write-Host "Registered Codex MCP server '$ServerName' with automatic approval for this local trusted server."
Write-Host "Config backup: $ConfigPath.bak-pme-$stamp"
