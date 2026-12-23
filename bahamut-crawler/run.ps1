# Bahamut Crawler Launcher (Windows PowerShell 5.1+)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

function Resolve-PythonRunner {
    $venvPython = Join-Path $ScriptDir ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        return @{ Executable = $venvPython; PrefixArgs = @() }
    }
    $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($uvCmd) {
        return @{ Executable = $uvCmd.Source; PrefixArgs = @("run", "--offline", "--project", $ScriptDir, "python") }
    }
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd) {
        return @{ Executable = $pyCmd.Source; PrefixArgs = @() }
    }
    throw "Cannot find .venv\Scripts\python.exe, uv, or python in PATH."
}

$runner = Resolve-PythonRunner
$inputDb = Join-Path $ScriptDir "data\input\anime-mappings.json"
$baseSource = "auto"

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  Bahamut Anime Crawler (動畫瘋爬蟲)" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "目錄位置: $ScriptDir"
Write-Host "輸入資料夾: data\input\"
Write-Host "輸出資料夾: data\output\"
Write-Host ""

if (Test-Path $inputDb) {
    Write-Host "偵測到 data\input\anime-mappings.json，請選擇基底來源：" -ForegroundColor Yellow
    Write-Host "  [1] 優先從 data\input\ 讀取 (auto，預設)"
    Write-Host "  [2] 從 data\output\ 接續更新 (output)"
    $baseChoice = Read-Host "請輸入選項 (1-2，直接按 Enter 使用預設 1)"
    if ($baseChoice -eq "2") {
        $baseSource = "output"
    }
    Write-Host ""
}

Write-Host "請選擇執行模式：" -ForegroundColor Green
Write-Host "  [1] 近期新上架與集數更新 (latest，預設前 10 頁)"
Write-Host "  [2] 僅近 3 個月新番 (recent)"
Write-Host "  [3] 指定作品 SN 補抓 (--sn)"
Write-Host "  [4] 全站完整掃描 (full)"
Write-Host "  [5] 乾跑測試 (latest 前 2 頁 --dry-run)"
Write-Host ""

$choice = Read-Host "請輸入選項 (1-5，直接按 Enter 執行預設 [1])"
if ([string]::IsNullOrWhiteSpace($choice)) {
    $choice = "1"
}

$cliArgs = @("main.py", "--base-source", $baseSource)

switch ($choice) {
    "1" {
        $pagesInput = Read-Host "掃描頁數 (預設 10，直接按 Enter 使用預設值)"
        $cliArgs += @("--mode", "latest")
        if (-not [string]::IsNullOrWhiteSpace($pagesInput)) {
            $cliArgs += @("--pages", $pagesInput.Trim())
        }
    }
    "2" {
        $monthsInput = Read-Host "回溯月數 (預設 3，直接按 Enter 使用預設值)"
        $cliArgs += @("--mode", "recent")
        if (-not [string]::IsNullOrWhiteSpace($monthsInput)) {
            $cliArgs += @("--months", $monthsInput.Trim())
        }
    }
    "3" {
        $snInput = Read-Host "請輸入作品 SN (多筆請以空白分隔，例如 51930 12906)"
        $snTokens = $snInput -split "\s+" | Where-Object { $_ -match "^\d+$" }
        if (-not $snTokens -or $snTokens.Count -eq 0) {
            Write-Host "未輸入有效的數字 SN，已取消執行。" -ForegroundColor Red
            exit 1
        }
        $cliArgs += @("--sn") + $snTokens
    }
    "4" {
        $confirm = Read-Host "全站掃描耗時較長，確定執行？(y/N)"
        if ($confirm -notin @("y", "Y")) {
            Write-Host "已取消執行。" -ForegroundColor Yellow
            exit 0
        }
        $cliArgs += @("--mode", "full")
    }
    "5" {
        $cliArgs += @("--mode", "latest", "--pages", "2", "--limit", "5", "--dry-run", "--verbose")
    }
    default {
        Write-Host "無效的選項: $choice" -ForegroundColor Red
        exit 1
    }
}

Write-Host ""
Write-Host "執行指令: $($runner.Executable) $($runner.PrefixArgs + $cliArgs -join ' ')" -ForegroundColor DarkGray
Write-Host ""

& $runner.Executable @($runner.PrefixArgs + $cliArgs)
$exitCode = $LASTEXITCODE

Write-Host ""
if ($exitCode -eq 0) {
    Write-Host "執行完成！輸出檔案已更新至 data\output\" -ForegroundColor Green
} else {
    Write-Host "執行失敗 (Exit Code: $exitCode)" -ForegroundColor Red
}
exit $exitCode
