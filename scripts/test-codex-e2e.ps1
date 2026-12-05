param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = "Stop"
$stamp = Get-Date -Format "yyyyMMddHHmmssfff"
$workDir = Join-Path $ProjectRoot "work"
New-Item -ItemType Directory -Force -Path $workDir | Out-Null
$testData = Join-Path $workDir "codex-e2e-$stamp"
$logA = Join-Path $workDir "codex-e2e-$stamp-session-a.jsonl"
$logB = Join-Path $workDir "codex-e2e-$stamp-session-b.jsonl"
$finalA = Join-Path $workDir "codex-e2e-$stamp-session-a.txt"
$finalB = Join-Path $workDir "codex-e2e-$stamp-session-b.txt"
$stderrA = Join-Path $workDir "codex-e2e-$stamp-session-a.stderr.log"
$stderrB = Join-Path $workDir "codex-e2e-$stamp-session-b.stderr.log"
$logC = Join-Path $workDir "codex-e2e-$stamp-session-c.jsonl"
$finalC = Join-Path $workDir "codex-e2e-$stamp-session-c.txt"
$stderrC = Join-Path $workDir "codex-e2e-$stamp-session-c.stderr.log"
$override = "mcp_servers.personal_memory.env.PME_DATA_DIR='$testData'"
$marker = "Codex-native MCP E2E marker $stamp"

$promptA = @"
MCP end-to-end verification. Do not use shell commands. You must call the personal_memory MCP tool save_memory exactly once with content='$marker', category='episodic', tags=['codex-native-e2e'], importance=0.4, subject='codex-native-e2e-$stamp'. After the tool succeeds, reply with only the returned memory_id.
"@
$previousErrorAction = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& codex exec --ephemeral --skip-git-repo-check -C $ProjectRoot --json -c $override -o $finalA $promptA 2> $stderrA | Set-Content -LiteralPath $logA -Encoding utf8
$exitA = $LASTEXITCODE
$ErrorActionPreference = $previousErrorAction
if ($exitA -ne 0) { throw "Codex session A failed with exit code $exitA" }
$logAText = Get-Content -LiteralPath $logA -Raw
if ($logAText -notmatch '"server":"personal_memory","tool":"save_memory"') {
    throw "Codex did not invoke save_memory in session A"
}
if ($logAText -notmatch '"status":"completed"') {
    throw "save_memory did not complete in session A"
}
$memoryId = (Get-Content -LiteralPath $finalA -Raw).Trim()
if (-not $memoryId.StartsWith("mem_")) {
    throw "Session A did not return a memory_id: $memoryId"
}

$promptB = @"
You are a brand-new Codex session. Do not use shell commands. You must call the personal_memory MCP tool search_memories exactly once with query='Codex-native MCP E2E marker' and top_k=5. Reply with only the exact memory content found, or NOT_FOUND.
"@
$ErrorActionPreference = "Continue"
& codex exec --ephemeral --skip-git-repo-check -C $ProjectRoot --json -c $override -o $finalB $promptB 2> $stderrB | Set-Content -LiteralPath $logB -Encoding utf8
$exitB = $LASTEXITCODE
$ErrorActionPreference = $previousErrorAction
if ($exitB -ne 0) { throw "Codex session B failed with exit code $exitB" }
$logBText = Get-Content -LiteralPath $logB -Raw
if ($logBText -notmatch '"server":"personal_memory","tool":"search_memories"') {
    throw "Codex did not invoke search_memories in session B"
}
if ($logBText -notmatch '"status":"completed"') {
    throw "search_memories did not complete in session B"
}
$found = (Get-Content -LiteralPath $finalB -Raw).Trim()
if ($found -ne $marker) {
    throw "Cross-session content mismatch. Expected '$marker', got '$found'"
}

$promptC = @"
You are another new Codex session. Do not use shell commands. First call personal_memory.extract_memories exactly once with conversation='User: I prefer concise, example-driven explanations.\nAssistant: Noted.', source_ref='conv://codex-native-extraction', observed_at='2026-12-04T08:00:00Z'. Then call personal_memory.get_memory_stats exactly once. Reply with only extraction_status|pending_candidates|active_total.
"@
$ErrorActionPreference = "Continue"
& codex exec --ephemeral --skip-git-repo-check -C $ProjectRoot --json -c $override -o $finalC $promptC 2> $stderrC | Set-Content -LiteralPath $logC -Encoding utf8
$exitC = $LASTEXITCODE
$ErrorActionPreference = $previousErrorAction
if ($exitC -ne 0) { throw "Codex session C failed with exit code $exitC" }
$logCText = Get-Content -LiteralPath $logC -Raw
if ($logCText -notmatch '"server":"personal_memory","tool":"extract_memories"') {
    throw "Codex did not invoke extract_memories in session C"
}
if ($logCText -notmatch '"server":"personal_memory","tool":"get_memory_stats"') {
    throw "Codex did not invoke get_memory_stats in session C"
}
$extractionResult = (Get-Content -LiteralPath $finalC -Raw).Trim()
if ($extractionResult -ne "pending_review|1|1") {
    throw "Unexpected extraction result: $extractionResult"
}

Write-Output "Codex-native MCP E2E passed"
Write-Output "memory_id=$memoryId"
Write-Output "extraction_result=$extractionResult"
Write-Output "data_dir=$testData"
Write-Output "session_a_log=$logA"
Write-Output "session_b_log=$logB"
Write-Output "session_c_log=$logC"
