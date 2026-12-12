# Builds release\MG-Paint: MG-Paint-Backend.exe (PyInstaller, one folder) with the built frontend in web\.
# A rebuild keeps the release's .env and data\ (captures, triggers), so it can update an installed station.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$release = Join-Path $root "release\MG-Paint"
$python = "py"
$pythonArgs = @("-3.10")

function Invoke-Step([string]$name, [scriptblock]$block) {
    Write-Host ""
    Write-Host "==> $name" -ForegroundColor Cyan
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$name failed (exit $LASTEXITCODE)" }
}

Invoke-Step "Frontend build" { npm run build:frontend --prefix $root }

Invoke-Step "Check PyInstaller" { & $python @pythonArgs -m PyInstaller --version }

Push-Location $backend
try {
    Invoke-Step "Backend build (PyInstaller)" {
        & $python @pythonArgs -m PyInstaller --noconfirm --clean --log-level WARN `
            --distpath dist --workpath build mg_paint_backend.spec
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "==> Assemble $release" -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $release | Out-Null
Get-ChildItem $release -Force | Where-Object { $_.Name -notin @(".env", "data", "browser-profile") } | Remove-Item -Recurse -Force
Copy-Item -Path (Join-Path $backend "dist\MG-Paint-Backend\*") -Destination $release -Recurse -Force
Copy-Item -Path (Join-Path $root "frontend\dist") -Destination (Join-Path $release "web") -Recurse -Force
Copy-Item -Path (Join-Path $backend ".env.example") -Destination (Join-Path $release ".env.example") -Force

$envFile = Join-Path $release ".env"
if (-not (Test-Path $envFile)) {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = ([BitConverter]::ToString($bytes) -replace "-", "").ToLower()
    @(
        "PORT=3001",
        "MONGODB_URI=mongodb://127.0.0.1:27017/mg-paint",
        "JWT_SECRET=$secret",
        "# Login (JWT) expiry in hours; 8760 = 1 year",
        "JWT_EXPIRY_HOURS=8760",
        "# Open the UI on start: fullscreen (F11 exits) | kiosk (Alt+F4 closes) | off",
        "OPEN_BROWSER=fullscreen"
    ) | Set-Content -Path $envFile -Encoding ascii
    Write-Host "Created .env with a new JWT secret"
}

$size = (Get-ChildItem $release -Recurse -File | Where-Object { $_.FullName -notlike "$release\data\*" -and $_.FullName -notlike "$release\browser-profile\*" } | Measure-Object Length -Sum).Sum
Write-Host ""
Write-Host ("Done: {0} ({1:N0} MB)" -f $release, ($size / 1MB)) -ForegroundColor Green
Write-Host "Run: $release\MG-Paint-Backend.exe  ->  http://localhost:3001"
