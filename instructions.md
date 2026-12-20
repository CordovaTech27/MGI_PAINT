# Run Locally

All commands run from the `MGI_Paint` folder (Windows, PowerShell).

## Prerequisites

- Python 3.10 (`py -3.10`)
- Node.js + npm
- MongoDB on `localhost:27017`
- Basler pylon 26.10 (only needed for the camera)

## 1. Start MongoDB

Use a local install, or Docker:

```powershell
docker compose up -d mongodb
```

## 2. Configure the backend (first time only)

```powershell
Copy-Item backend\.env.example backend\.env
```

## 3. Install dependencies (first time only)

```powershell
npm run install:all
```

This installs `backend/requirements.txt` and the frontend `node_modules`.

## 4. Start the backend (terminal 1)

```powershell
npm run dev:backend
```

API at http://localhost:3001 (auto-reloads on changes).

Equivalent command:

```powershell
py -3.10 -m uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 3001
```

To stop it if the port is stuck:

```powershell
npm run stop:backend
```

## 5. Start the frontend (terminal 2)

```powershell
npm run dev:frontend
```

UI at http://localhost:5173. Vite proxies API calls to the backend.

Equivalent command:

```powershell
cd frontend
npm run dev
```

## Production-style run (optional)

Runs the API with the built frontend, without reload:

```powershell
npm run start
```

Then open http://localhost:3001.

## Thin build

Every new thin build must first zip the existing older build. This is an absolute condition. Keep that previous zip as the backup. Do not zip the new latest build as that backup.

Follow `thin-build.md`. Stop the backend first if port 3001 or the camera is in use, then run:

```powershell
npm run build:thin
```

A rebuild writes `release/MG-Paint-Thin-<yyyyMMdd-HHmm>.zip` from the older folder, then replaces `release/MG-Paint-Thin/`.

## Colour & Pearl

Setup: Settings → **Colour & Pearl → Open setup** (admin). Load a test image or use the live frame, place the
circle, tune the thresholds, pick colours into master colours. Settings and masters are saved in MongoDB and
used by the live camera from the next trigger. Every trigger (PLC, manual, MES) is checked and the result shows on
Home and Reports. Design and log: `implementation.md`.

Tests (from `backend`, no MongoDB or camera needed):

```powershell
py -3.10 -m unittest discover -s tests -v
```

End-to-end check with the real MongoDB and a sample image instead of the camera (cleans up after itself):

```powershell
py -3.10 tests/integration_colour_flow.py ..\..\image\Image__2026-11-29__17-36-18.bmp
```

## Default logins

| Role        | Email                  | Password  |
|-------------|------------------------|-----------|
| Admin       | admin@morrisgarage.com | Admin@123 |
| Operational | ops@morrisgarage.com   | Ops@123   |

## Notes

- Only one program can open the camera at a time. Stop the backend before opening pylon Viewer.
