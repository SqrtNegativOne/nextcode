param(
    [switch]$Rebuild,
    [switch]$Dev,
    [int]$Port = 8765
)

$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$DistIndex = Join-Path $FrontendDir "dist\index.html"
$ApiUrl = "http://127.0.0.1:$Port"

if ($Dev) {
    $DevUrl = "http://localhost:5173"
    Write-Host "Starting NextCode in dev mode (FastAPI on $ApiUrl, Vite on $DevUrl)..." -ForegroundColor Cyan

    $backendProc = Start-Process -FilePath "uv" `
        -ArgumentList @("run", "--directory", $BackendDir, "python", "-m", "nextcode.server", "--host", "127.0.0.1", "--port", "$Port", "--reload") `
        -PassThru -NoNewWindow

    $opener = Start-Job -ScriptBlock {
        param($url)
        for ($i = 0; $i -lt 40; $i++) {
            try {
                $null = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 1
                Start-Process $url
                return
            } catch {
                Start-Sleep -Milliseconds 300
            }
        }
    } -ArgumentList $DevUrl

    try {
        Push-Location $FrontendDir
        npm run dev
    } finally {
        Pop-Location
        Remove-Job -Job $opener -Force -ErrorAction SilentlyContinue
        if ($backendProc -and -not $backendProc.HasExited) {
            Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue
        }
    }
    return
}

# Build frontend bundle if missing or -Rebuild requested
if ($Rebuild -or -not (Test-Path $DistIndex)) {
    Write-Host "Building frontend bundle..." -ForegroundColor Cyan
    Push-Location $FrontendDir
    try {
        if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
            npm install
        }
        npm run build
    } finally {
        Pop-Location
    }
}

Write-Host "Launching NextCode at $ApiUrl (Ctrl+C to stop)..." -ForegroundColor Cyan

# Wait until /api/health responds, then open the default browser
$opener = Start-Job -ScriptBlock {
    param($baseUrl)
    $healthUrl = "$baseUrl/api/health"
    for ($i = 0; $i -lt 50; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 1
            if ($resp.StatusCode -eq 200) {
                Start-Process $baseUrl
                return
            }
        } catch {
            Start-Sleep -Milliseconds 250
        }
    }
} -ArgumentList $ApiUrl

try {
    uv run --directory $BackendDir python -m nextcode.server --host 127.0.0.1 --port $Port
} finally {
    Remove-Job -Job $opener -Force -ErrorAction SilentlyContinue
}
