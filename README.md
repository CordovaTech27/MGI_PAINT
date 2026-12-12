# Morris Garage — Paint Colour Inspection System

Basler USB camera live feed, VIN-based manual/MES triggers with captures stored in MongoDB, and reports.

## Stack

- **Backend:** Python 3.10, FastAPI, PyMongo, JWT, pypylon (Basler pylon 26.10), OpenCV
- **Frontend:** React 19, Vite, React Router
- **Database:** MongoDB (`mg-paint`)

## Default Logins

| Role         | Email                      | Password   |
|--------------|----------------------------|------------|
| Admin        | admin@morrisgarage.com     | Admin@123  |
| Operational  | ops@morrisgarage.com       | Ops@123    |

Or use **Login as Operator** on the login page.

## Run

1. Start MongoDB on `localhost:27017`
2. Install: `npm run install:all`
3. Backend: `npm run dev:backend` → http://localhost:3001
4. Frontend: `npm run dev:frontend` → http://localhost:5173

## Build (production)

1. One time: `npm run install:build` (PyInstaller)
2. `npm run build` → `release/MG-Paint/`
   - type-checks and builds the frontend into `web/`
   - packages the backend as `MG-Paint-Backend.exe` (one folder, includes the pypylon camera runtime)
   - creates `.env` with a new JWT secret on the first build; later builds keep `.env` and `data/`
3. On the station: start MongoDB, then run `release/MG-Paint/MG-Paint-Backend.exe` and open http://localhost:3001

Captures and trigger files go to `release/MG-Paint/data/` unless other folders are set in Settings → General.
Only one program can open the camera: stop `npm run dev:backend` (or pylon Viewer) before starting the exe.

`npm run start` runs the same production server from source, without reload.

## Target display (production)

**Panasonic LH-32SL5ND** — 32" Full HD signage, installed in **portrait**.

| Spec | Value |
|------|--------|
| Native panel | 1920 × 1080 (16:9) |
| Portrait viewport | **1080 × 1920** |
| Brightness | 500 nits |
| Orientation | Portrait / Landscape supported |

UI is portrait-first for that kiosk. On a laptop (e.g. Dell Inspiron 15 landscape), preview the real layout with:

1. Chrome → F12 → Toggle device toolbar (Ctrl+Shift+M)
2. Dimensions → **1080 × 1920** (or add custom device)
3. Refresh and check Login / Settings
