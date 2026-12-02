param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$backendPy = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"
$backendDir = Join-Path $PSScriptRoot "backend"
$frontendDir = Join-Path $PSScriptRoot "frontend"
$logDir = Join-Path $PSScriptRoot "data\logs"
$backendLog = Join-Path $logDir "backend.log"
$frontendLog = Join-Path $logDir "frontend.log"

if (-not (Test-Path $backendPy)) {
    Write-Error "Backend virtual environment not found at $backendPy"
    exit 1
}

# Check required ports 8000 (backend) and 5173 (frontend) are free without killing anything
$portsToCheck = @(8000, 5173)
$busyListeners = @(Get-NetTCPConnection -LocalPort $portsToCheck -State Listen -ErrorAction SilentlyContinue)
if ($busyListeners.Count -gt 0) {
    $busyPorts = ($busyListeners | Select-Object -ExpandProperty LocalPort -Unique | Sort-Object) -join ", "
    Write-Output "Error: Port(s) $busyPorts already in use. Stop the existing process and try again."
    exit 1
}

New-Item -ItemType Directory -Force -Path $logDir | Out-Null
if (Test-Path $backendLog) { Remove-Item $backendLog -Force -ErrorAction SilentlyContinue }
if (Test-Path $frontendLog) { Remove-Item $frontendLog -Force -ErrorAction SilentlyContinue }

$backendProc = $null
$frontendProc = $null

function Stop-ProcessTree([System.Diagnostics.Process]$Proc) {
    if ($null -eq $Proc) { return }
    try {
        if (-not $Proc.HasExited) {
            & taskkill /PID $Proc.Id /T /F 2>$null | Out-Null
        }
    } catch {
        # Best effort cleanup
    }
}

function Show-LogTail([string]$Label, [string]$Path) {
    Write-Output "--- Last 20 lines of $Label ($Path) ---"
    if (Test-Path $Path) {
        Get-Content -Path $Path -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Output $_ }
    } else {
        Write-Output "(log file not created)"
    }
}

function Test-HttpOk([string]$Url) {
    try {
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        return ($resp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

try {
    $backendCmd = "`"$backendPy`" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > `"$backendLog`" 2>&1"
    $frontendCmd = "npm run dev > `"$frontendLog`" 2>&1"

    $backendProc = Start-Process -FilePath "cmd.exe" -ArgumentList "/d /s /c `"$backendCmd`"" -WorkingDirectory $backendDir -WindowStyle Hidden -PassThru
    $frontendProc = Start-Process -FilePath "cmd.exe" -ArgumentList "/d /s /c `"$frontendCmd`"" -WorkingDirectory $frontendDir -WindowStyle Hidden -PassThru

    $deadline = (Get-Date).AddSeconds(120)
    $backendReady = $false
    $frontendReady = $false

    while ((Get-Date) -lt $deadline) {
        if ($backendProc.HasExited) {
            Write-Output "Backend exited early with code $($backendProc.ExitCode)."
            Show-LogTail "backend.log" $backendLog
            exit 1
        }
        if ($frontendProc.HasExited) {
            Write-Output "Frontend exited early with code $($frontendProc.ExitCode)."
            Show-LogTail "frontend.log" $frontendLog
            exit 1
        }

        if (-not $backendReady) {
            $backendReady = Test-HttpOk "http://127.0.0.1:8000/api/health"
        }
        if (-not $frontendReady) {
            $frontendReady = Test-HttpOk "http://127.0.0.1:5173"
        }
        if ($backendReady -and $frontendReady) {
            break
        }
        Start-Sleep -Milliseconds 500
    }

    if (-not ($backendReady -and $frontendReady)) {
        Write-Output "Timed out waiting 120 s for GodsEyE services (backendReady=$backendReady, frontendReady=$frontendReady)."
        if (-not $backendReady) { Show-LogTail "backend.log" $backendLog }
        if (-not $frontendReady) { Show-LogTail "frontend.log" $frontendLog }
        exit 1
    }

    if (-not $NoBrowser) {
        Start-Process "http://127.0.0.1:5173" | Out-Null
    }

    Write-Output "GodsEyE is running at http://127.0.0.1:5173 - press Ctrl+C to stop"

    while ((-not $backendProc.HasExited) -and (-not $frontendProc.HasExited)) {
        Start-Sleep -Milliseconds 500
    }

    if ($backendProc.HasExited) {
        Write-Output "Backend stopped unexpectedly (code $($backendProc.ExitCode))."
        Show-LogTail "backend.log" $backendLog
        exit 1
    }
    if ($frontendProc.HasExited) {
        Write-Output "Frontend stopped unexpectedly (code $($frontendProc.ExitCode))."
        Show-LogTail "frontend.log" $frontendLog
        exit 1
    }
}
finally {
    $ErrorActionPreference = "Continue"
    Stop-ProcessTree $backendProc
    Stop-ProcessTree $frontendProc
    Write-Output "Stopped"
}
