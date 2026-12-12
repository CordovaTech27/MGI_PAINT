$ErrorActionPreference = "SilentlyContinue"
$Port = 3001

Write-Host "Stopping anything on port $Port ..."

$pids = @(
    Get-NetTCPConnection -LocalPort $Port -State Listen |
        Select-Object -ExpandProperty OwningProcess -Unique
)

foreach ($processId in $pids) {
    if (-not $processId -or $processId -eq 0) { continue }
    $proc = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($proc) {
        Write-Host "Stopping $($proc.ProcessName) (PID $processId)..."
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    } else {
        Write-Host "Port $Port shows PID $processId but that process is already gone (stale socket)."
    }
}

foreach ($name in @("MG-Paint-Backend", "python")) {
    Get-Process -Name $name -ErrorAction SilentlyContinue | ForEach-Object {
        Write-Host "Stopping $($_.ProcessName) (PID $($_.Id))..."
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }
}

Start-Sleep -Seconds 1

$stillListening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($stillListening) {
    Write-Host ""
    Write-Host "Port $Port is still in use."
    Write-Host "Close the terminal running 'npm run dev:backend' or VIN Suite (Ctrl+C), then run this script again."
    exit 1
}

Write-Host ""
Write-Host "Port $Port is free."
