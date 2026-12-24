<#
.SYNOPSIS
    Compiles SHATrade Main.mq5 and all MQL5 test scripts using MetaEditor64.exe.
.DESCRIPTION
    Works both locally on Windows (auto-detecting MetaTrader 5 installation) and
    in GitHub Actions (windows-latest). Decodes MetaEditor's UTF-16LE compile logs,
    enforces 0 errors (and 0 warnings unless -AllowWarnings is passed), and verifies
    that every .ex5 binary was produced.
#>
[CmdletBinding()]
param(
    [string]$MetaEditorPath = $env:METAEDITOR_PATH,
    [string]$IncludeRoot    = $env:MQL5_INCLUDE_ROOT,
    [switch]$AllowWarnings,
    [switch]$KeepBinaries
)

$ErrorActionPreference = "Stop"

function Resolve-MetaEditor {
    param([string]$ExplicitPath)
    if ($ExplicitPath) {
        if (Test-Path -LiteralPath $ExplicitPath) {
            return (Resolve-Path -LiteralPath $ExplicitPath).Path
        }
        throw "Explicit MetaEditorPath not found: $ExplicitPath"
    }
    $candidates = @(
        "C:\Program Files\MetaTrader 5\metaeditor64.exe",
        "C:\Program Files (x86)\MetaTrader 5\metaeditor64.exe",
        "C:\Program Files\AMP Global (USA) MetaTrader 5\metaeditor64.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c) { return $c }
    }
    $found = Get-ChildItem -Path "C:\Program Files" -Filter "metaeditor64.exe" -Recurse -Depth 3 -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
    if ($found) { return $found }
    throw "metaeditor64.exe not found. Pass -MetaEditorPath or set METAEDITOR_PATH."
}

function Resolve-IncludeRoot {
    param([string]$ExplicitRoot, [string]$EditorExe)
    if ($ExplicitRoot) {
        if (Test-Path -LiteralPath (Join-Path $ExplicitRoot "Include\Trade\Trade.mqh")) {
            return (Resolve-Path -LiteralPath $ExplicitRoot).Path
        }
        throw "Explicit IncludeRoot does not contain Include\Trade\Trade.mqh: $ExplicitRoot"
    }
    $editorDir = Split-Path -Parent $EditorExe
    $portableMql5 = Join-Path $editorDir "MQL5"
    if (Test-Path -LiteralPath (Join-Path $portableMql5 "Include\Trade\Trade.mqh")) {
        return $portableMql5
    }
    $appDataRoot = Join-Path $env:APPDATA "MetaQuotes\Terminal"
    if (Test-Path -LiteralPath $appDataRoot) {
        $hit = Get-ChildItem -Path $appDataRoot -Directory -ErrorAction SilentlyContinue |
            ForEach-Object { Join-Path $_.FullName "MQL5" } |
            Where-Object { Test-Path -LiteralPath (Join-Path $_ "Include\Trade\Trade.mqh") } |
            Select-Object -First 1
        if ($hit) { return $hit }
    }
    throw "Could not locate MQL5 standard library (Include\Trade\Trade.mqh). Pass -IncludeRoot or set MQL5_INCLUDE_ROOT."
}

function Read-MetaEditorLog {
    param([string]$LogPath)
    if (-not (Test-Path -LiteralPath $LogPath)) { return "" }
    $bytes = [System.IO.File]::ReadAllBytes($LogPath)
    if ($bytes.Length -ge 2 -and $bytes[0] -eq 0xFF -and $bytes[1] -eq 0xFE) {
        return [System.Text.Encoding]::Unicode.GetString($bytes, 2, $bytes.Length - 2)
    }
    if ($bytes.Length -ge 2 -and $bytes[1] -eq 0x00) {
        return [System.Text.Encoding]::Unicode.GetString($bytes)
    }
    return [System.Text.Encoding]::UTF8.GetString($bytes)
}

$repoRoot   = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$metaEditor = Resolve-MetaEditor -ExplicitPath $MetaEditorPath
$mql5Root   = (Resolve-IncludeRoot -ExplicitRoot $IncludeRoot -EditorExe $metaEditor).TrimEnd('\')

Write-Host "MetaEditor : $metaEditor"
Write-Host "MQL5 Root  : $mql5Root"
Write-Host "Repo Root  : $repoRoot"

$targets = @(
    (Join-Path $repoRoot "SHATrade\Platform\MT5\Main.mq5")
)
$scriptFiles = Get-ChildItem -Path (Join-Path $repoRoot "SHATrade\Scripts") -Filter "*.mq5" -File -ErrorAction Stop |
    Sort-Object Name |
    Select-Object -ExpandProperty FullName
$targets += $scriptFiles

$failed = 0
$passed = 0

$logTempDir = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [System.IO.Path]::GetTempPath() }

foreach ($src in $targets) {
    $rel  = $src.Substring($repoRoot.Length + 1)
    $ex5  = [System.IO.Path]::ChangeExtension($src, ".ex5")
    $safeName = ($rel -replace '[\\/:\s]+', '_')
    $log  = Join-Path $logTempDir ("shatrade_" + $safeName + ".compile.log")

    try {
        if (Test-Path -LiteralPath $ex5) { Remove-Item -LiteralPath $ex5 -Force }
        if (Test-Path -LiteralPath $log) { Remove-Item -LiteralPath $log -Force }

        $argList = "/compile:`"$src`" /inc:`"$mql5Root`" /log:`"$log`""
        $proc = Start-Process -FilePath $metaEditor -ArgumentList $argList -PassThru -NoNewWindow
        if (-not $proc.WaitForExit(120000)) {
            try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch {}
            Write-Host "[MQL5 FAIL] $rel (MetaEditor timed out after 120s)" -ForegroundColor Red
            $failed++
            continue
        }

        $logText = Read-MetaEditorLog -LogPath $log
        $errors = -1
        $warnings = -1
        if ($logText -match "Result:\s*(\d+)\s+errors?,\s*(\d+)\s+warnings?") {
            $errors   = [int]$Matches[1]
            $warnings = [int]$Matches[2]
        }

        $ex5Exists = Test-Path -LiteralPath $ex5
        $ok = ($errors -eq 0) -and $ex5Exists -and ($AllowWarnings.IsPresent -or $warnings -eq 0)

        if ($ok) {
            Write-Host "[MQL5 PASS] $rel (0 errors, $warnings warnings)" -ForegroundColor Green
            $passed++
        } else {
            Write-Host "[MQL5 FAIL] $rel (exit=$($proc.ExitCode), errors=$errors, warnings=$warnings, ex5=$ex5Exists)" -ForegroundColor Red
            if ($logText) {
                Write-Host $logText
            }
            $failed++
        }
    } finally {
        if (Test-Path -LiteralPath $log) { Remove-Item -LiteralPath $log -Force -ErrorAction SilentlyContinue }
        if (-not $KeepBinaries.IsPresent -and (Test-Path -LiteralPath $ex5)) {
            Remove-Item -LiteralPath $ex5 -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host ""
Write-Host "MQL5 Compilation Summary: passed=$passed failed=$failed"
if ($failed -gt 0) {
    exit 1
}
exit 0
