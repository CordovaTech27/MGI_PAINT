# Thin build

The thin build is the small MG Paint release for a station. It contains the app source, the built web UI, and launchers. It does **not** include Python, pip packages, a virtual environment, or compiled files, so the folder is a few MB instead of about 600 MB.

The station runs it with its own Python and the packages from `backend/requirements.txt`. `Check-System.bat` verifies that machine before start.

The older PyInstaller build (`npm run build` → `release/MG-Paint/`) is separate. Use that only when a single `.exe` is required.

All commands below run from the `MGI_Paint` folder on Windows, in PowerShell.

## What the station needs

- Windows
- Python 3.10 (`py -3.10`). The launcher falls back to 3.11 or `python` if 3.10 is missing, but 3.10 is the tested runtime.
- Packages from `backend/requirements.txt`
- MongoDB on the URI in `backend/.env` (default `mongodb://127.0.0.1:27017/mg-paint`)
- Basler pylon and `pypylon`, if the camera is used
- `pylogix`, if the PLC is used

`pypylon` and `pylogix` are optional. Without them the app still starts, and the camera or PLC shows as unavailable.

## What the build machine needs

- Python 3.10 or 3.11
- Node.js and npm
- Frontend dependencies installed (`npm install --prefix frontend`)
- Backend packages installed (`py -3.10 -m pip install -r backend/requirements.txt`)
- MongoDB running, because the smoke test starts the built app

Stop `npm run dev:backend` first if port 3001 or the camera is in use. The smoke test itself uses port **3099**.

First-time setup:

```powershell
npm run install:all
```

## Create the thin build

Every new thin build must first zip the existing older build. This is an absolute condition. That previous zip is the backup if the new build has to be rolled back. Do not zip the new latest build as that backup.

Full build: frontend build, package check, zip the current `release/MG-Paint-Thin` if it already exists, then assemble the new release and smoke-test it.

```powershell
npm run build:thin
```

The same steps without npm:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-thin.ps1
```

Options:

```powershell
npm run build:thin -- -SkipFrontend    # reuse frontend\dist when the UI did not change
npm run build:thin -- -NoSmoke         # skip starting the built app
npm run build:thin -- -Zip             # also zip the new latest build, only if a station copy of the new build is needed
```

A successful rebuild ends with lines like:

```text
Previous build zip: ...\release\MG-Paint-Thin-<yyyyMMdd-HHmm>.zip (N.N MB)
Done: ...\release\MG-Paint-Thin (N.N MB)
Station needs Python 3.10 + backend\requirements.txt packages + MongoDB. Start: ...\Start-MG-Paint.bat
```

The first thin build has no older folder yet, so it writes only `release/MG-Paint-Thin`.

## What the build does

1. Builds the frontend into `frontend/dist`, unless `-SkipFrontend` is set.
2. Runs `backend/check_system.py` against **this** machine. Missing required packages or a failed import stop the build.
3. If `release/MG-Paint-Thin` already exists, zips that older build to `release/MG-Paint-Thin-<yyyyMMdd-HHmm>.zip` before replacing it. The zip excludes `.env`, capture data, and `browser-profile`. The empty-floor reference image is included when it exists. Every rebuild must keep this previous zip.
4. Copies `backend/app`, `run_server.py`, `check_system.py`, `requirements.txt`, and `.env.example` into the release.
5. Copies the built UI to `web/`.
6. Copies `backend/data/vehicle_reset/reference.png` into the release when that empty-floor photo exists.
7. Creates `backend/.env` with a new JWT secret on the first build only. Later builds keep the existing `.env`.
8. Writes `Start-MG-Paint.bat`, `Check-System.bat`, and `BUILD-INFO.txt`.
9. Fails if a `.pyd`, `.dll`, `.exe`, or `.so` is found in the release.
10. Starts the built app on port 3099 and checks `/api/health` and `/`, unless `-NoSmoke` is set.
11. With `-Zip`, also writes a zip of the new latest build. The required backup zip is still the older build from step 3.

## Output

```text
release/MG-Paint-Thin/
  Start-MG-Paint.bat
  Check-System.bat
  BUILD-INFO.txt
  web/                  built React UI
  backend/
    app/                Python source
    run_server.py
    check_system.py
    requirements.txt
    .env.example
    .env                created on first build, kept on later builds
    data/               kept on rebuild; zip leaves this out except the floor photo
    browser-profile/    kept on rebuild; zip leaves this out
```

A rebuild can update an installed station in place. It keeps:

- `backend/.env`
- `backend/data`
- `backend/browser-profile`

Do not commit or share `.env`. It contains the JWT secret.

The previous-build zip is the backup of the older release. After unzipping, the station still needs Python, the pip packages, and MongoDB.

## Install and start on a station

1. Copy `release/MG-Paint-Thin` or unzip `MG-Paint-Thin-<date>.zip` onto the station.
2. Install Python 3.10 and put it on PATH so `py -3.10` works.
3. Install the packages:

```powershell
cd <MG-Paint-Thin>\backend
py -3.10 -m pip install -r requirements.txt
```

4. Start MongoDB.
5. Edit `backend/.env` if the MongoDB URI, port, or browser mode must change.
6. Check the machine:

```powershell
.\Check-System.bat
```

7. Start the app:

```powershell
.\Start-MG-Paint.bat
```

Leave that window open while MG Paint runs. The UI opens at http://localhost:3001 unless `OPEN_BROWSER=off`.

`OPEN_BROWSER` values:

- `fullscreen` — F11 exits fullscreen
- `kiosk` — Alt+F4 closes the window
- `off` — do not open a browser

## Reading Check-System output

| Output | Meaning |
|--------|---------|
| `READY` | The machine can start MG Paint. Warnings are allowed. |
| `NOT READY` / `PROBLEM` | Start is blocked. Install the package named on that line, then run the check again. |
| `WARNING: ... several OpenCV wheels` | `opencv-python`, `opencv-python-headless`, and the contrib wheels all provide `cv2` and overwrite each other. Uninstall the extras and keep one. |
| `pypylon` or `pylogix` missing | Camera or PLC is unavailable. The app still starts. |
| `MongoDB is not reachable` | Start the MongoDB service before opening MG Paint. |
| Different package version | Warning only. A missing package or a failed import blocks start. |

## Build failures

| Failure | What to do |
|---------|------------|
| Frontend build failed | Run `npm run build:frontend` and fix the TypeScript or Vite error. |
| `frontend\dist\index.html is missing` | Build without `-SkipFrontend`. |
| Need Python 3.10 or 3.11 | Install Python so `py -3.10`, `py -3.11`, or `python` works. |
| `check_system.py` failed | Install the missing packages from the `PROBLEM` lines, then build again. |
| compiled files found | Something binary was copied into the release. Remove it and rebuild. The thin build must stay source-only. |
| built app did not answer | Read `%TEMP%\mg-paint-thin-smoke.log` and `%TEMP%\mg-paint-thin-smoke.log.err`. Confirm MongoDB is running and port 3099 is free. Use `-NoSmoke` only if the smoke test cannot run on this machine. |
| Port 3099 busy | Stop the process using that port, or build with `-NoSmoke`. |

## Rules

- Every new thin build must first zip the existing older `release/MG-Paint-Thin` folder. Keep that previous zip as the backup. Do not treat a zip of the new latest build as that backup.
- Do not bundle packages. No PyInstaller, no `pip install --target`, and no copying `site-packages` or a venv into `release/MG-Paint-Thin`.
- Add a new Python dependency to `backend/requirements.txt` with a pinned version. If its import name differs from the pip name, add it to `MODULES` in `backend/check_system.py`. If the app can run without it, add it to `OPTIONAL` instead.
- Keep the empty-floor reference photo at `backend/data/vehicle_reset/reference.png` in the source tree when the station needs that image.
