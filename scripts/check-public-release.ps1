[CmdletBinding()]
param(
    [string[]]$Files = @(),
    [switch]$AllTracked,
    [string]$AllowlistPath = ".github/public-release-allowlist.txt"
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$allowlistFullPath = Join-Path $root $AllowlistPath

function Normalize-PathValue {
    param([string]$Value)
    $normalized = $Value.Replace("\", "/")
    if ($normalized.StartsWith("./")) { return $normalized.Substring(2) }
    return $normalized
}

function Test-Glob {
    param([string]$Value, [string]$Pattern)
    return $Value -like $Pattern
}

if (-not (Test-Path -LiteralPath $allowlistFullPath -PathType Leaf)) {
    throw "Public release allowlist not found: $allowlistFullPath"
}

$includePatterns = @()
$excludePatterns = @()
foreach ($line in Get-Content -LiteralPath $allowlistFullPath) {
    $value = $line.Trim()
    if (-not $value -or $value.StartsWith("#")) { continue }
    if ($value.StartsWith("include:")) {
        $includePatterns += $value.Substring(8).Trim()
    } elseif ($value.StartsWith("exclude:")) {
        $excludePatterns += $value.Substring(8).Trim()
    } else {
        throw "Invalid allowlist line: $line"
    }
}

$selected = @()
if ($AllTracked) {
    $selected = @(git -C $root ls-files)
} elseif ($Files.Count -gt 0) {
    $selected = @($Files)
} else {
    $selected = @(git -C $root diff --cached --name-only --diff-filter=ACMRT)
}

$selected = @($selected | ForEach-Object { Normalize-PathValue $_ } | Where-Object { $_ })
if ($selected.Count -eq 0) {
    Write-Output "No files selected. Use -Files or -AllTracked, or stage files for release review."
    exit 0
}

$forbiddenPatterns = @(
    "work/*",
    "internal/*",
    ".venv/*",
    ".venv-*/*",
    "build/*",
    "dist/*",
    ".pytest_cache/*",
    ".ruff_cache/*",
    "**/__pycache__/*",
    "*.db",
    "*.db-*",
    "*.sqlite",
    "*.sqlite-*",
    "*.sqlite3",
    "*.sqlite3-*",
    "*.log",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    ".env",
    ".env.*",
    "0",
    "0.0860",
    "ApprovalService",
    "ExperienceRecorder",
    "ProposalService",
    "SelfEvaluator",
    "efficiency_target"
)

$secretPatterns = [ordered]@{
    "openai_or_deepseek_key" = "\bsk-[A-Za-z0-9_-]{20,}\b"
    "github_token" = "\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
    "aws_access_key" = "\bAKIA[0-9A-Z]{16}\b"
    "private_key_block" = "-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    "bearer_token" = "(?i)\bBearer\s+[A-Za-z0-9._~-]{20,}"
    "assigned_secret" = "(?i)\b(?:api[_-]?key|secret|access[_-]?token|refresh[_-]?token|password|passwd|pwd)\b\s*[:=]\s*[^\s]+"
}

$localPathPattern = "\b[A-Za-z]:\\Users\\(?!<)[^\\\s]+|(?<!\w)/(?:home|Users)/(?!<)[^/\s]+"
$syntheticFixtures = @(
    "tests/test_evolution_patch_policy.py",
    "tests/test_evolution_secret_references.py",
    "tests/test_evolution_data_models.py",
    "tests/test_evolution_experience_recorder.py",
    "tests/test_evolution_proposal_service.py",
    "tests/test_evolution_self_evaluator.py",
    "tests/test_backup_security.py",
    "scripts/check-public-release.ps1",
    "docs/memory-quality-dataset.json",
    "docs/evolution/4b-secret-scanner-analysis.md"
)

$violations = @()
$warnings = @()

foreach ($relative in $selected) {
    $fullPath = Join-Path $root $relative
    if (-not (Test-Path -LiteralPath $fullPath -PathType Leaf)) {
        $violations += "MISSING: $relative"
        continue
    }

    $excluded = $false
    foreach ($pattern in $excludePatterns) {
        if (Test-Glob -Value $relative -Pattern $pattern) { $excluded = $true; break }
    }
    if ($excluded) {
        $violations += "EXCLUDED BY ALLOWLIST: $relative"
        continue
    }

    $included = $false
    foreach ($pattern in $includePatterns) {
        if (Test-Glob -Value $relative -Pattern $pattern) { $included = $true; break }
    }
    if (-not $included) {
        $violations += "NOT IN PUBLIC ALLOWLIST: $relative"
        continue
    }

    foreach ($pattern in $forbiddenPatterns) {
        if ((Test-Glob -Value $relative -Pattern $pattern) -and $relative -ne ".env.example") {
            $violations += "FORBIDDEN PUBLIC PATH: $relative"
            break
        }
    }

    $extension = [System.IO.Path]::GetExtension($fullPath).ToLowerInvariant()
    if ($extension -in @(".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".7z", ".woff", ".woff2", ".ttf", ".otf")) {
        continue
    }

    $text = Get-Content -LiteralPath $fullPath -Raw -ErrorAction SilentlyContinue
    if ($null -eq $text) { continue }

    foreach ($entry in $secretPatterns.GetEnumerator()) {
        if ([regex]::IsMatch($text, $entry.Value)) {
            if ($syntheticFixtures -contains $relative) {
                $warnings += "SYNTHETIC FIXTURE: $relative ($($entry.Key))"
            } else {
                $violations += "SUSPECTED SECRET: $relative ($($entry.Key))"
            }
        }
    }

    if ($relative -notin @(".env.example", "codex/config.toml.example")) {
        if ([regex]::IsMatch($text, $localPathPattern)) {
            $violations += "LOCAL USER PATH: $relative"
        }
    }
}

if ($warnings.Count -gt 0) {
    Write-Output "Warnings:"
    $warnings | Sort-Object -Unique | ForEach-Object { Write-Output "  WARN $_" }
}

if ($violations.Count -gt 0) {
    Write-Output "Release check failed:"
    $violations | Sort-Object -Unique | ForEach-Object { Write-Output "  ERROR $_" }
    exit 1
}

Write-Output "Release check passed for $($selected.Count) file(s)."
exit 0
