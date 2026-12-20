# Thin build: release\MG-Paint-Thin = the app source + the built web UI + launchers. NO Python and NO packages inside.
# The station runs it with its own Python 3.10 and the packages installed there (see backend\check_system.py),
# so the build is a few MB instead of ~600 MB. A rebuild keeps the release's backend\.env, backend\data and
# backend\browser-profile, so it can update an installed station in place.
#
#   powershell -ExecutionPolicy Bypass -File scripts/build-thin.ps1 [-SkipFrontend] [-NoSmoke] [-Zip]
# Before replacing an existing release, the older build is zipped as release\MG-Paint-Thin-<date>.zip.
#
param(
    [switch]$SkipFrontend,   # reuse frontend\dist instead of running the frontend build
    [switch]$NoSmoke,        # do not start the built app to test it
    [switch]$Zip             # also zip the new latest build (the required backup is the older build)
)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$release = Join-Path $root "release\MG-Paint-Thin"
$target = Join-Path $release "backend"
$keep = @(".env", "data", "browser-profile")  # station state that a rebuild must not touch
# Station launchers stay on 3.10. This build machine may only have 3.11 for check/smoke.
$stationPy = "3.10"
$buildPy = $null
foreach ($ver in @("3.10", "3.11")) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & py "-$ver" -c "import sys" 1>$null 2>$null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prev
    if ($ok) { $buildPy = $ver; break }
}
if (-not $buildPy) {
    # Fall back to the default `python` on PATH (this build PC may only have 3.11).
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & python -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3,10),(3,11)) else 1)" 1>$null 2>$null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prev
    if ($ok) {
        $buildPy = "path"
    } else {
        throw "Need Python 3.10 or 3.11 (py -3.10 / py -3.11 or python) to check packages and smoke-test"
    }
}
if ($buildPy -ne $stationPy) {
    Write-Host "Build Python: $buildPy (station launchers still use py -$stationPy)" -ForegroundColor Yellow
}

function Invoke-BuildPython([string[]]$PyArgs) {
    if ($buildPy -eq "path") {
        & python @PyArgs
    } else {
        & py "-$buildPy" @PyArgs
    }
}

function Write-ThinZip([string]$sourceRelease, [string]$zipFile) {
    $stage = Join-Path $env:TEMP ("mg-paint-thin-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $stage | Out-Null
    try {
        robocopy $sourceRelease (Join-Path $stage "MG-Paint-Thin") /E /XD data browser-profile __pycache__ /XF .env *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "staging the zip failed (robocopy $LASTEXITCODE)" }
        $releaseFloor = Join-Path $sourceRelease "backend\data\vehicle_reset\reference.png"
        if (Test-Path $releaseFloor) {
            $stagedFloor = Join-Path $stage "MG-Paint-Thin\backend\data\vehicle_reset"
            New-Item -ItemType Directory -Force -Path $stagedFloor | Out-Null
            Copy-Item $releaseFloor (Join-Path $stagedFloor "reference.png") -Force
        }
        Compress-Archive -Path (Join-Path $stage "MG-Paint-Thin") -DestinationPath $zipFile -Force
    } finally {
        Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-Step([string]$name, [scriptblock]$block) {
    Write-Host ""
    Write-Host "==> $name" -ForegroundColor Cyan
    & $block
    if ($LASTEXITCODE -ne 0) { throw "$name failed (exit $LASTEXITCODE)" }
}

# 1. web UI
if ($SkipFrontend) {
    Write-Host "==> Frontend build skipped (-SkipFrontend)" -ForegroundColor Yellow
} else {
    Invoke-Step "Frontend build" { npm run build:frontend --prefix $root }
}
if (-not (Test-Path (Join-Path $root "frontend\dist\index.html"))) { throw "frontend\dist\index.html is missing: run without -SkipFrontend" }

# 2. the packages of THIS machine must be good, because the build is tested with them
Invoke-Step "Check the system packages" { Push-Location $backend; try { Invoke-BuildPython @("check_system.py") } finally { Pop-Location } }

# 3. keep the older build as a zip backup before this rebuild replaces it
if (Test-Path (Join-Path $release "Start-MG-Paint.bat")) {
    $previousZip = Join-Path $root ("release\MG-Paint-Thin-{0}.zip" -f (Get-Date -Format "yyyyMMdd-HHmm"))
    Write-Host ""
    Write-Host "==> Zip the previous build" -ForegroundColor Cyan
    Write-ThinZip $release $previousZip
    Write-Host ("Previous build zip: {0} ({1:N1} MB)" -f $previousZip, ((Get-Item $previousZip).Length / 1MB))
} else {
    Write-Host "No previous thin build to zip" -ForegroundColor Yellow
}

# 4. assemble (source only)
Write-Host ""
Write-Host "==> Assemble $release" -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $target | Out-Null
Get-ChildItem $release -Force | Where-Object { $_.Name -ne "backend" } | Remove-Item -Recurse -Force
Get-ChildItem $target -Force | Where-Object { $_.Name -notin $keep } | Remove-Item -Recurse -Force

robocopy (Join-Path $backend "app") (Join-Path $target "app") /E /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "copying backend\app failed (robocopy $LASTEXITCODE)" }
foreach ($file in "run_server.py", "check_system.py", "requirements.txt", ".env.example") {
    Copy-Item (Join-Path $backend $file) (Join-Path $target $file) -Force
}
Copy-Item (Join-Path $root "frontend\dist") (Join-Path $release "web") -Recurse -Force

# The empty-floor spots live in Mongo. The picture they were placed on is this file,
# and the running app reads it from backend\data\vehicle_reset\reference.png.
$floorSrc = Join-Path $backend "data\vehicle_reset\reference.png"
if (Test-Path $floorSrc) {
    $floorDestDir = Join-Path $target "data\vehicle_reset"
    New-Item -ItemType Directory -Force -Path $floorDestDir | Out-Null
    Copy-Item $floorSrc (Join-Path $floorDestDir "reference.png") -Force
    Write-Host "Included the empty-floor reference image"
} else {
    Write-Host "No empty-floor reference image at backend\data\vehicle_reset\reference.png" -ForegroundColor Yellow
}

# 5. first install only: .env with a fresh JWT secret (an existing one is never overwritten)
$envFile = Join-Path $target ".env"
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
    Write-Host "Created backend\.env with a new JWT secret"
}

# 6. launchers (ASCII, CRLF) — prefer station 3.10, fall back to 3.11 / python
$startBat = @'
@echo off
setlocal EnableExtensions
title MG Paint
cd /d "%~dp0backend"
if errorlevel 1 (
  echo Could not open the backend folder.
  pause
  exit /b 1
)
set "PY=py"
set "PYVER=-3.10"
py -3.10 -c "import sys" >nul 2>&1
if not errorlevel 1 goto :have_python
set "PYVER=-3.11"
py -3.11 -c "import sys" >nul 2>&1
if not errorlevel 1 goto :have_python
set "PY=python"
set "PYVER="
python -c "import sys" >nul 2>&1
if not errorlevel 1 goto :have_python
echo No suitable Python runtime found (need 3.10 or 3.11).
pause
exit /b 1
:have_python
echo Using: %PY% %PYVER%
echo.
%PY% %PYVER% check_system.py
if errorlevel 1 (
  echo.
  echo MG Paint cannot start: fix the PROBLEM lines above, then start it again.
  pause
  exit /b 1
)
echo.
echo Starting MG Paint - leave this window open while it runs.
echo.
%PY% %PYVER% run_server.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (echo MG Paint exited with error code %RC%.) else (echo MG Paint stopped.)
pause
endlocal
'@
$checkBat = @'
@echo off
setlocal EnableExtensions
cd /d "%~dp0backend"
if errorlevel 1 (
  echo Could not open the backend folder.
  pause
  exit /b 1
)
set "PY=py"
set "PYVER=-3.10"
py -3.10 -c "import sys" >nul 2>&1
if not errorlevel 1 goto :have_python
set "PYVER=-3.11"
py -3.11 -c "import sys" >nul 2>&1
if not errorlevel 1 goto :have_python
set "PY=python"
set "PYVER="
python -c "import sys" >nul 2>&1
if not errorlevel 1 goto :have_python
echo No suitable Python runtime found (need 3.10 or 3.11).
pause
exit /b 1
:have_python
echo Using: %PY% %PYVER%
echo.
%PY% %PYVER% check_system.py
echo.
pause
endlocal
'@
[System.IO.File]::WriteAllText((Join-Path $release "Start-MG-Paint.bat"), ($startBat -replace "`n", "`r`n"))
[System.IO.File]::WriteAllText((Join-Path $release "Check-System.bat"), ($checkBat -replace "`n", "`r`n"))

# 7. what this build was tested with, to compare on the station
$tested = Invoke-BuildPython @("-c", "import importlib.metadata as m,sys; print('Python', sys.version.split()[0]); [print(n, m.version(n)) for n in ('fastapi','uvicorn','pydantic','pymongo','numpy','opencv-python','PyJWT','bcrypt','python-dotenv')]")
@(
    "MG Paint thin build (no Python, no packages inside)",
    "Built: $(Get-Date -Format 'yyyy-MM-dd HH:mm')",
    "Needs: Python $stationPy (py -$stationPy) and the packages in backend\requirements.txt, MongoDB running",
    "Start: Start-MG-Paint.bat   Check this machine: Check-System.bat",
    "",
    "Tested with:"
) + $tested | Set-Content -Path (Join-Path $release "BUILD-INFO.txt") -Encoding ascii

# 8. the build must really be thin
$binary = Get-ChildItem $release -Recurse -File -Include *.pyd, *.dll, *.exe, *.so -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notlike "$target\data\*" -and $_.FullName -notlike "$target\browser-profile\*" }
if ($binary) { throw ("compiled files found in the thin build: " + (($binary | Select-Object -First 5 -ExpandProperty Name) -join ", ")) }

# 9. smoke test: start the built app from the release folder with the system packages
if (-not $NoSmoke) {
    Invoke-Step "Smoke test (starts the built app on port 3099)" {
        $env:PORT = "3099"; $env:OPEN_BROWSER = "off"; $env:PYTHONDONTWRITEBYTECODE = "1"  # keep the release folder clean
        $log = Join-Path $env:TEMP "mg-paint-thin-smoke.log"
        if ($buildPy -eq "path") {
            $smokeExe = "python"
            $smokeArgs = @("run_server.py")
        } else {
            $smokeExe = "py"
            $smokeArgs = @("-$buildPy", "run_server.py")
        }
        $proc = Start-Process -FilePath $smokeExe -ArgumentList $smokeArgs -WorkingDirectory $target -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $log -RedirectStandardError "$log.err"
        $ok = $false
        try {
            for ($i = 0; $i -lt 40 -and -not $ok; $i++) {
                Start-Sleep -Milliseconds 500
                try {
                    $health = Invoke-WebRequest -Uri "http://127.0.0.1:3099/api/health" -UseBasicParsing -TimeoutSec 2
                    $page = Invoke-WebRequest -Uri "http://127.0.0.1:3099/" -UseBasicParsing -TimeoutSec 2
                    $ok = ($health.StatusCode -eq 200) -and ($page.Content -match "<div id=""root""")
                } catch { }
            }
        } finally {
            & taskkill /PID $proc.Id /T /F | Out-Null
            Remove-Item Env:PORT, Env:OPEN_BROWSER, Env:PYTHONDONTWRITEBYTECODE -ErrorAction SilentlyContinue
        }
        if (-not $ok) { Get-Content $log, "$log.err" -ErrorAction SilentlyContinue | Select-Object -Last 25; throw "the built app did not answer on /api/health and /" }
        Write-Host "The built app answered: /api/health and the web UI are served"
        $global:LASTEXITCODE = 0
    }
}

# 10. optional zip of the new latest build
if ($Zip) {
    $zipFile = Join-Path $root ("release\MG-Paint-Thin-{0}.zip" -f (Get-Date -Format "yyyyMMdd-HHmm"))
    if ($previousZip -and ($zipFile -eq $previousZip)) {
        $zipFile = Join-Path $root ("release\MG-Paint-Thin-{0}-latest.zip" -f (Get-Date -Format "yyyyMMdd-HHmm"))
    }
    Write-ThinZip $release $zipFile
    Write-Host ("Latest build zip: {0} ({1:N1} MB)" -f $zipFile, ((Get-Item $zipFile).Length / 1MB))
}

$size = (Get-ChildItem $release -Recurse -File | Where-Object {
    $_.FullName -notlike "$target\browser-profile\*" -and
    ($_.FullName -notlike "$target\data\*" -or $_.Name -eq "reference.png")
} | Measure-Object Length -Sum).Sum
Write-Host ""
Write-Host ("Done: {0} ({1:N1} MB)" -f $release, ($size / 1MB)) -ForegroundColor Green
Write-Host "Station needs Python 3.10 + backend\requirements.txt packages + MongoDB. Start: $release\Start-MG-Paint.bat"
