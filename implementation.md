# Colour + Pearl identification in MGI_Paint — implementation plan

Status: **IMPLEMENTED, phases 1-5 (backend + frontend); phase 6 hardening partly open — see section 10.** Prototype and evidence: `testColor/` (`core.py`, `RESEARCH.md`, `IMPLEMENTATION_LOG.md`).

## 1. Goal

When the PLC fires a trigger, the captured frame is analysed automatically:

1. Measure the colour inside a circular area (hood / roof).
2. Decide **sparkle** (grain) → finish **Pearl** (sparkle) or **Candy** (no sparkle).
3. Match the **colour** against the **master colours** (hard tolerance ΔE2000). The finish plays no part in the match: masters are colours only.
4. Store the result on the inspection in MongoDB and show it on Home (results panel) and Reports.

Everything configurable (circle, thresholds, masters) lives in **Settings** and in **MongoDB only** — no JSON files. The same settings are used by the live camera pipeline, so a change saved in Settings applies to the next trigger without a restart. In Settings, an operator can load a test image (or take the live frame) and see the full output, including the glare/validity view.

## 2. What already exists (the seams we plug into)

| Need | Existing code | Plan |
|---|---|---|
| Trigger → frame | `services/triggers.py::_fire` → `services/captures.py::capture` (full-res BGR8 frame from `camera_feed.capture_frame()`) | Add a post-capture **hook** here |
| PLC trigger | `services/plc.py::_fire` → `submit_trigger(..., "plc")`, `position` = `hood` / `roof` | No change; `position` selects the circle |
| Result storage | `inspections` collection already has `status` (`pending/pass/fail`) and `result` ("filled in by the colour check") | Fill `result` + `status`; add `set_result()` |
| Results UI | Home `home-results` shows Status + `Finish` / `Colour` tiles from `latest`; Reports cards / details read `record.result` (analysis images stay in Reports) | Works as soon as `result` is filled |
| Live state | Home polls `/api/triggers/state` (`TriggerService._latest`) | Hook must update `_latest` when the result is ready |
| Settings storage | `settings` collection, one doc per topic (`_id: auth/general/camera/plc`), admin-only PUT, `updatedAt/updatedBy` | New doc `_id: "colour"` in the same style |
| Settings UI | `SettingsPage.tsx` + cards (`PlcSettingsCard`, `CameraControls`) | New `ColourSettingsCard` |
| Dependencies | `numpy`, `opencv-python` already in `requirements.txt` | **No new dependency** (colour maths is pure numpy, ported as is) |

## 3. Architecture

```
PLC / Manual / MES
        │
        ▼
triggers._fire ──capture()──► frame (BGR8, in memory) ──┬─► PNG/preview/thumb writer (existing)
        │                                                └─► colour hook (NEW, queued)
        ▼                                                          │
 inspections.insert (status "pending")                             ▼
        ▲                                         colour worker thread (NEW)
        │  set_result(status, result)   ◄──────── load settings+masters (Mongo, cached ≤1 s)
        │                                         measure → identify → compare with expected
        ▼                                         write analysis JPEG (paint | grain | validity)
 TriggerService._latest updated ──► Home polls /api/triggers/state ──► result tiles
```

Rules for the hook:
- The trigger response must **never wait** for the check (it only enqueues `(trigger_id, position, expected, frame)`).
- The worker waits until the inspection document is inserted (same `stored` event pattern as `on_saved`), then writes the result.
- A failing check must never break the trigger: exceptions become a stored result with `reason`.
- Bounded queue (4). Frames are ~37 MB BGR at 4128×3008, so a full queue marks the inspection `result.reason = "colour check busy"` instead of growing memory.
- Settings/masters are read from Mongo with a ≤1 s cache keyed on `updatedAt` (same idea as `SETTINGS_RELOAD_SECONDS` in `plc.py`), so "settings affect the live camera" needs no restart.

## 4. Backend

### 4.1 New files

```
backend/app/services/colour/__init__.py
backend/app/services/colour/engine.py          # port of testColor/colorid/core.py (pure numpy/cv2, no Tk, no files)
backend/app/services/colour/settings.py        # defaults, validation, read/save (settings doc "colour")
backend/app/services/colour/masters.py         # CRUD on collection colour_masters
backend/app/services/colour/hook.py            # queue + worker; the "colour & pearl" hook
backend/app/services/colour/samples.py         # in-RAM test images (never written to disk)
backend/app/routes/colour.py                   # REST API (section 4.4)
backend/tests/test_colour_engine.py            # ported selftest + parity tests
```

Edits to existing files (small):
- `services/captures.py::capture(...)`: add optional `on_frame(frame)` callback, called right after `capture_frame()`. The frame is **not** put in the Mongo `image` dict.
- `services/triggers.py::_fire`: pass `on_frame=lambda f: colour_hook.submit(trigger_id, position, expected, f, stored)`.
- `services/triggers.py::TriggerService`: add `update_latest(inspection_id, record)` so the worker can refresh `_latest`.
- `services/inspections.py`: add `set_result(id, status, result)` and index on `result.finish`/`result.colour` (optional, for Reports filters).
- `main.py`: `include_router(colour.router)`; start/stop the worker in `lifespan`; `ensure_indexes()` for masters.

### 4.2 Engine port (`engine.py`)

Port from `testColor/colorid/core.py`, dropping UI/file code:
- Keep: sRGB→Lab, CIEDE2000, `pixel_masks`, `classify_pixels`, `measure_sparkle`, `measure_spot`, `measure_circle`, `combine`, `identify` (colour only), `validity_report/image`, `grain_images`, `zoom_view`, `texture_profile`. (`suggest_grain_threshold` was dropped when masters lost their finish.)
- Replace `Settings.load/save` and `MasterLibrary.load/save` with plain dataclasses built from Mongo docs. The engine has **no I/O**.
- Add `ALGORITHM_VERSION` and store it in every result, so old results stay interpretable after logic changes.
- Add a grain estimator option `grainEstimator: "std" | "robust"` (see decision D1).
- **Parity test:** run the ported engine on a set of frames and assert it matches `testColor/batch_results.csv` (|Δ| ≤ 0.01 on grain, ≤ 0.05 on Lab) before any logic change is made.

### 4.3 MongoDB

**Settings** — `settings` collection, `_id: "colour"`:

```json
{
  "_id": "colour",
  "circles": { "hood": {"cx": 0.50, "cy": 0.35, "r": 0.06}, "roof": {"cx": 0.50, "cy": 0.35, "r": 0.06} },
  "toleranceDe": 3.0,
  "ambiguityDe": 1.0,
  "grainThreshold": 1.90,
  "grainEstimator": "std",
  "clipLevel": 245,
  "darkLevel": 20,
  "maxClippedFraction": 0.15,
  "maxSpotChromaStd": 6.0,
  "minGoodSpots": 3,
  "sparkleKernel": 7,
  "srgbEncoded": true,
  "updatedAt": "...", "updatedBy": "..."
}
```
Circle values are fractions of image width (r = fraction of width), so they survive a resolution change. The two circles are separate because the hood and roof are at different places in the frame.

**Masters** — collection `colour_masters`:

```json
{ "_id": ObjectId, "name": "Ruby Red",
  "lab": [L, a, b], "hex": "#aabbcc", "tolerance": null,
  "aliases": ["RUBY RED", "RR01"], "samples": 1,
  "createdAt": "...", "updatedAt": "...", "updatedBy": "..." }
```
**A master is only a colour** (name, Lab, tolerance, aliases): pearl / candy is measured separately from the grain and is *not* stored with the master, so the same colour is found whatever the finish. Unique index on `nameKey`. `aliases` map the MES `colour` string to a master (D4). **Master data holds only numbers — never an image.**

**Inspection result** — `inspections.result` (extends the existing shape; the existing keys keep Home/Reports working unchanged):

```json
{
  "finish": "Pearl", "colour": "Ruby Red", "actualColour": "#7a1c26", "swatch": "#7a1c26",
  "sparkle": true, "grain": 2.07, "lab": [..], "deltaE": 1.8, "tolerance": 3.0,
  "candidates": [{"name": "...", "deltaE": 1.8}],
  "expected": {"colour": "Ruby Red", "finish": "Pearl"},
  "matches": {"colour": true, "finish": true},
  "valid": true, "validity": {"status": "OK", "glarePct": 0.4, "usedForGrainPct": 82.0},
  "warning": "", "reason": "",
  "position": "hood",
  "analysisImage": "<captureDir>/<day>/analysis/<stem>.jpg",
  "circleCropImage": "<captureDir>/<day>/analysis/<stem>_crop.png",
  "measured": {"lab": {"L": 78.0, "a": 7.1, "b": -23.9}, "lch": {"L": 78.0, "C": 24.9, "h": 286.6}, "hex": "#b7bfed", "rgb8": [183, 191, 237]},
  "master": {"id": "...", "name": "Ruby Red", "lab": {..}, "lch": {..}, "hex": "#..", "tolerance": null, "toleranceUsed": 3.0, "within": true},
  "delta": {"E00": 0.5, "L": -0.2, "C": 0.1, "H": -0.3, "h": -0.6},
  "grainThreshold": 1.86,
  "algorithmVersion": 2, "settingsUpdatedAt": "...", "durationMs": 840
}
```
`analysisImage` is one JPEG strip (paint | grain | validity), written next to the capture files, so Reports can show *why* a result came out as it did. `master` and `delta` are against the **nearest** master even when it is outside its tolerance (NO MATCH), so a failure shows how far off it was. All differences are **measured minus master**: `E00` = CIEDE2000 (the only number the match uses), `L` lighter/darker, `C` more/less saturated, `H` visual hue difference H*, `h` hue-angle difference in degrees (wrapped to ±180).

**Colour analysis** — field `analysis` **inside the same `inspections` document** as the trigger values (vin, expected colour/finish, source, time, image) and `result`, so one record holds the whole story and trigger data and measurements correlate without a join (~4 KB; the long version of the result, for debugging and tuning). Written by the hook right after the result; a failing write is logged and never loses the result. A failed read (glare, dark) is analysed too, because that is when the pixel statistics matter most. Lists, search and the 1 s live poll read inspections with the projection `LIGHT = {"analysis": 0}` and `serialize` drops it, so they stay small; `GET /api/colour/analysis-data/{id}` returns it.

```
vin, position, source, status, reason, algorithmVersion, durationMs, timings{measureMs, imagesMs, detailsMs}
createdAt, updatedAt, revision, revisions[]
frame{file, filename, width, height, camera{status, model, serialNumber, pixelFormat, current{exposureUs, gainDb,
      balanceWhiteAuto, gamma, ...}}, brightness{meanGrey, p99, clippedPct}}          # camera values read at trigger time
circle{cx, cy, r, areaPx, fractionX, fractionY, fractionR}
pixels{usedForColourPct, usedForGrainPct, classesPct{usedForColourAndGrain, usedBlueSaturated, edgeMargin,
       excludedGreenRedSaturated, glare, dark}, saturatedPct{blue, green, red}, validity, colourPixels}
colour{measured{lab, lch, hex, rgb8}, stats{labMedian, labMean, labStd, chromaStd, rgbMean, rgbMedian, rgbStd}}
texture{grain, threshold, margin, decision, estimator, flakes{flakeCount, flakeDensityPer10k, contrast, grainStd,
        noiseSigma, flakeThreshold}, circle{pixels, meanGrey, grain, kurtosis, lab, bands[{scale, std}]}}
surround{...same block for the ring 1.15r..2r..., deltaE00ToCircle}                      # is the panel itself textured?
match{status, name, note, toleranceDefault, ambiguityDeltaE,
      ranking[ALL active masters: id, name, lab, lch, hex, tolerance, toleranceUsed, deltaE00, dL, dC, dH, dh, within]}
evaluation{expected, matches, valid, warning}
settingsUsed{...every engine setting in force...}, mastersUsed[{id, name, lab, tolerance, aliases}]
images{frame, analysisStrip, circleCrop}
```
`circleCrop` is the raw bounding box of the measured circle at full resolution as lossless PNG (nothing drawn on it, ~200 KB), so a result can be re-measured later offline. **Re-runs keep history:** `POST /api/colour/recheck/{id}` moves the previous analysis into `revisions[{replacedAt, analysis}]` and writes new picture files (`<stem>_r1.jpg`, `<stem>_r1_crop.png`, ...), so every measurement ever made on a frame stays. **No retention limit** (decision: keep everything for now); at ~4 KB of JSON + ~250 KB of pictures per inspection, 1 000 inspections/day is about 250 MB/day of pictures, so a retention rule will be needed before long. Test images from the colour picker are still never stored.

### 4.4 REST API (`routes/colour.py`)

Reads: any logged-in user. Writes: admin (same as other settings).

| Method + path | Purpose |
|---|---|
| `GET/PUT /api/settings/colour` | Read / save settings (validated server-side; partial updates like PLC settings) |
| `POST /api/settings/colour/reset` | Restore defaults |
| `GET /api/colour/masters` | List |
| `POST /api/colour/masters` | Create (manual or from a sample pick) |
| `PUT /api/colour/masters/{id}` | Edit |
| `DELETE /api/colour/masters/{id}` | Delete |
| `POST /api/colour/sample` | Upload a test image as the **raw request body** (`Content-Type: image/*`; BMP/PNG/JPG via `cv2.imdecode`; no `python-multipart` needed). Kept in RAM only (max 3, 15 min), returns `sampleId`, size |
| `GET /api/colour/sample/{id}/preview` | Downscaled JPEG for the browser |
| `POST /api/colour/sample/{id}/measure` | Run the full pipeline on the sample. Body may carry **draft** circle/settings (unsaved) so Settings can preview before saving. Returns measurement, identification, validity report, and base64 Paint/Grain/Validity images |
| `POST /api/colour/sample/{id}/pick` | `{x, y, r}` → Lab, hex, grain at that spot (colour picker) |
| `GET /api/colour/sample/{id}/view` | Zoom-inspector tile (`mode=plain|stretch|grain|validity`, centre, zoom, optional reference circle) |
| `POST /api/colour/live/measure` | Same as `measure` on the **current live frame** (`capture_frame()`), nothing stored |
| `POST /api/colour/recheck/{id}` | Re-run the check on the stored image with the **current** settings (tuning/diagnostics; admin). The previous analysis is kept as a revision |
| `GET /api/colour/analysis/{id}?revision=n` | The analysis JPEG (latest, or an older revision) |
| `GET /api/colour/crop/{id}?revision=n` | The raw circle crop (PNG) |
| `GET /api/colour/analysis-data/{id}` | The full `analysis` of the inspection including `revisions` (what the Reports "Colour analysis" dialog shows and downloads) |

### 4.5 Pass / fail rule (default, see D2)

- Identified master + measured finish both equal the trigger's expected `finish` and `colour` (match by name or alias, case-insensitive) → `pass`.
- Any mismatch → `fail` with `result.matches` and `result.reason` (colour and finish are judged separately, e.g. "Expected Ruby Red, measured Ocean Blue" or "Expected Pearl, measured Candy").
- Invalid reading (glare > limit, too dark, circle outside image) → `fail`, `result.valid=false`, `reason` from the validity report. The validity view tells the operator why.
- No expected colour/finish in the trigger (the manual-trigger sample data sends `Sample`) → the measurement is stored, `status` is `pass` only if a master matched, and `result.expected` is empty so the UI shows "no expected value".

## 5. Frontend

### 5.1 Settings → new "Colour & Pearl" card (`pages/ColourSettingsCard.tsx` + `utils/colourSettings.ts`, styled like `PlcSettingsCard`)

1. **Thresholds**: tolerance ΔE, ambiguity ΔE, grain threshold + estimator, glare level, dark level, sRGB checkbox, advanced (max clipped, min good spots …), Save / Reset. Tolerance is the *global* tolerance; a master may override it.
2. **Measurement circles**: Hood and Roof tabs, numeric fields + drawn on the sample/live image.
3. **Master colours** table: Add from sample, Add manually, Edit, Delete; columns name, swatch, L a b, tolerance (aliases in the tooltip and the edit dialog). Edits write straight to Mongo.
4. **Test panel**:
   - Load a test image from the device, or **Use live frame**.
   - Image with a draggable/resizable circle (click = centre, drag = radius, wheel = resize) — same interaction as the prototype.
   - **Pick colour** mode → *Name & save as master* (saves numbers only; the image is never stored).
   - Output: sparkle YES/NO → PEARL/CANDY, matched master, ΔE, candidates, **Paint | Grain | Validity** images, colour legend, glare report (OK/WARNING/FAIL), and a **Zoom inspector** modal (plain / contrast / grain / validity, pan/zoom, reference circle).
   - "Draft" values (unsaved) are sent with the request so the operator can tune, then Save.
5. **Live camera**: the existing camera preview in Settings draws the selected position's circle as a read-only overlay, so the operator sees where the live measurement is taken. Saving applies to the next trigger (section 3).

### 5.2 Results

- **Home → `home-results` panel**: Status (PASS/FAIL/WAITING) plus the `Finish` and `Colour` tiles only — no analysis image strip (Paint | Grain | Validity), ΔE/grain lines, or Lab detail on Home. Those stay in Reports / Inspection details.
- **Reports**: cards/detail show the same fields; filters for finish/colour (optional); detail modal shows the analysis image and validity report.
- Types: extend `InspectionResult` in `utils/inspections.ts`.
- Home needs no new polling (`/api/triggers/state` already returns `latest`); the hook updates `_latest` when the result lands.

## 6. Phases

| # | Deliverable | Acceptance |
|---|---|---|
| 1 | `engine.py` port + `test_colour_engine.py` (ported selftest + parity vs `batch_results.csv`) | Tests pass; parity within tolerances; no I/O in engine |
| 2 | Settings doc + masters CRUD + REST (4.3, 4.4 without sample/live) | CRUD works from `curl`; data visible in Mongo; non-admin cannot write |
| 3 | Sample upload / measure / pick / view + **Settings UI** (5.1 items 1–4) | Load an image, move the circle, see result + validity; pick → save master; nothing written to disk |
| 4 | **Hook** + `set_result` + Home results (5.2) | PLC (or manual) trigger → within ~1 s Home shows Finish/Colour/swatch/status; trigger latency unchanged |
| 5 | Live overlay, recheck, Reports detail, zoom inspector | Settings change affects the next trigger without restart |
| 6 | Hardening: error paths, load test (burst of triggers), PyInstaller build, docs | `scripts/build-backend.ps1` build runs the check; busy-queue path tested |

Phases 1–3 deliver the "test in Settings" workflow with no PLC dependency; phase 4 is the production hook.

## 7. Testing

- **Engine**: ported selftest (known Lab/ΔE values: Sharma ΔE 2.0425; smooth vs grainy synthetic patches; glare/blue-saturated masks).
- **API**: pytest with a mongomock/real test DB; role checks; validation errors.
- **Hook**: simulate triggers with a stub `capture_frame()` returning stored frames; assert result stored, `_latest` updated, trigger returns before the check ends, exceptions produce a result not a crash.
- **Manual script**: Settings → load `image/…bmp`, compare with the prototype's numbers; PLC bench trigger end-to-end.

## 8. Risks / things to know

- **Grain threshold (1.90) is an unvalidated hypothesis** — there are no labelled pearl/candy images. Std-based grain is inflated by edges/reflection lines; the robust estimator separates the 53 sample frames better (solids 1.73–1.84 vs metallic ≥ ~1.9). We need labelled images (≥ 10 per class) to set it from data.
- **Flakes are sub-pixel at this camera scale.** Grain is a weak statistical signal; the pearl-white plate vs hood case is not separable by texture. The result must therefore also report confidence/validity, never only a yes/no.
- **Camera settings change colour.** Auto exposure / auto white balance / gamma change the measured Lab. For production, fix them (Settings → Camera) and store a snapshot of the camera params in `result` for traceability.
- Highlight/glare on white or pale paint: pixels with 2+ saturated channels are excluded; one saturated channel (blue on pale paint) gives a WARNING with approximate colour. Lighting remains the main accuracy lever.
- Memory: 37 MB frames queued for the worker; the bounded queue protects the PLC loop.
- Masters need a real list and, ideally, spectrophotometer Lab values (RESEARCH.md §4 questions are still open).

## 9. Decisions needed (recommended default in bold)

| # | Question | Options |
|---|---|---|
| D1 | Grain estimator | **Robust (MAD) with threshold ≈ 1.86** · keep std (1.90) · add an "uncertain" band 1.85–1.95 |
| D2 | Status when the reading is invalid or the expected value is unknown | **`fail` with a reason** · add a 4th status `review` (touches counts/tiles/filters) |
| D3 | Hood vs roof | **Two inspections (one per position, as the PLC already does), each with its own circle** · only hood decides |
| D4 | Matching MES colour text to masters | **Master name + `aliases` list** · exact name only |
| D5 | What "results tab" means | **Home results panel + Reports** · a new dedicated Results page/tab |
| D6 | Analysis image per inspection | **Store a small JPEG next to the capture** · generate on demand from the PNG only |
| D7 | Who can edit masters/thresholds | **Admin only (like all settings)** · ops can edit masters |

## 10. Log

### Decisions applied (the recommended defaults, since none were changed)
D1 robust grain, threshold 1.86 (`grainEstimator: "std"` still selectable) · D2 invalid / unknown → `fail` with a reason (unknown *expected* values are not compared) · D3 one inspection per position, one circle per position · D4 master name + `aliases` · D5 Home results panel + Reports · D6 analysis JPEG stored next to the capture (`<day>/analysis/`) · D7 admin writes, everyone reads.

### Done
- **Phase 1 – engine.** `backend/app/services/colour/engine.py`: the prototype's measurement code copied unchanged (verified: engine and prototype agree to 3 decimals), file handling removed, `grain_estimator` option added, `ALGORITHM_VERSION = 1`. `tests/test_colour.py` has a parity test against `testColor/batch_results.csv` (std estimator, glare level 238, as that CSV was written), a synthetic test that a reflection line inflates std grain but not the robust grain, and the Sharma ΔE reference value.
- **Phase 2 – settings, masters, API.** `settings.py` (doc `_id: "colour"`, defaults, validation, 1 s cache), `masters.py` (`colour_masters`, unique on name, re-enrolling the same name averages samples, aliases), `routes/colour.py`.
- **Phase 3 – test panel.** `samples.py` (in RAM only: max 3, 15 min), upload as raw body (no `python-multipart`), `measure` / `pick` / `view` / `texture` endpoints that take *draft* settings, `sample/live` for the live frame. Frontend: `ColourSettingsCard` (Settings page) → `ColourSetupModal` with the test panel on the left (load image, draggable circle per position, pick colour → save master, expected values → pass/fail, Paint | Grain | Validity + legend + glare report, zoom inspector) and thresholds / circles / master table on the right.
- **Phase 4 – hook.** `hook.py` (queue of 4, one worker, `run_check`, `set_result`), `captures.capture(on_frame=...)`, `TriggerService.refresh_latest`. Home shows Status / Finish / Colour from the existing 1 s poll; Reports / Inspection details show ΔE, grain, glare badge, reason and the analysis picture.
- **Phase 5.** Zoom inspector with selected-vs-reference texture table and verdict, `POST /api/colour/recheck/{id}` plus a "Re-run colour check" button in the Reports viewer (admin), settings cached ≤ 1 s so a saved change applies to the next trigger.

### Deviations from the plan
- ~~Masters are unique per (name, finish).~~ **Changed (user request):** a master is only a colour (name, Lab, tolerance, aliases). `kind` and `grain` were removed from the master, the match is no longer gated by finish, names are unique, and the "suggested grain threshold from masters" feature went with them (the threshold is set from the grain readings / zoom inspector). `ALGORITHM_VERSION` is now 2. `masters.ensure_indexes()` migrates old data on startup: drops the old (name, kind) index, merges same-name masters (sample-weighted Lab average, aliases and tolerance kept), unsets `kind` / `grain`; checked on a temporary collection, safe to run twice.
- **Master colours: measured values and an active flag (user request).** Lab and hex are measured, so they are shown read-only and cannot be edited (`PUT` ignores `lab` / `hex`); "Add manually" was removed, new masters come from a sample ("Add to master colours", optional tolerance, same name averages). Each master has `active` (default `true`, old documents count as active); only active masters are used by `current_masters()`, i.e. by live triggers, the test panel and re-checks. The table has an Active checkbox (admin) and Edit also has it. Results and tester screens no longer show "Actual colour" / the expected-values box (Home and Reports show Finish and Colour).
- **Lab + LCH, processed images and the full analysis kept (user request).** Every triggered inspection now stores the measured colour as Lab *and* LCH (plus hex, rgb8), the nearest master with ΔE00 / ΔL / ΔC / ΔH* / Δh, and an `analysis` field in the same inspection document with everything needed to debug and tune (layout in 4.3). The circle crop PNG is saved next to the analysis picture; re-runs are kept as revisions; nothing is deleted. Reports → clicking anywhere on a card opens the **Inspection details** modal (`InspectionDetailsModal`): the picture, the trigger (id, VIN, source, time, expected values, extra details), the stored picture file and any capture / save / store errors, the colour result and reading, and below them the full colour analysis (`ColourAnalysisPanel`, loaded when the modal opens), which holds the strip and the crop, measured-vs-master table (L a b C h, hex, H*, ΔE00 against the tolerance), the ranking of all masters, finish/grain details (margin to the threshold, kurtosis, flakes, ring around the circle), pixel classes, texture by scale, camera and frame brightness, the settings and masters used, a run selector for revisions, and **Download debug JSON**. Matching is still decided by ΔE00 only (separate ΔL/ΔC/Δh limits wait for real production data). `ALGORITHM_VERSION` stays 2 (the measurement did not change). New code: `analysis.py`, `engine.lab_to_lch / colour_deltas / colour_stats / frame_brightness`, `check.analysis_document / circle_crop`, `hook.run_check` now returns `(status, result, analysis)`.
- **Home results: Status / Finish / Colour only (user request).** The Paint | Grain | Validity analysis image and the ΔE / grain / Lab detail block (`ColourResultInfo`) are not shown on Home. Open Reports → inspection details for the strip, crop, and full reading.
- **PLC triggering is automatic (user request).** Nobody presses anything on Home, and there is **no way to stop it**: the `auto` setting, the Trigger / Stop trigger button, `PlcService.arm/disarm` and the `POST/DELETE /api/plc/cycle` endpoints were removed (`/api/plc` is read-only: `GET /status`), and an old stored `auto` value is ignored. Once the PLC is connected and the hood/roof points are calibrated the service waits for `stableSamples` clear readings, arms a cycle by itself, fires hood and roof, waits for the vehicle to leave and arms the next one (`plc.py::_sample`). After a backend restart it resumes the same way, and a vehicle already standing at the sensor at startup is not captured until the station has been clear. **Trigger Manual** is the only button left on Home. The PLC panel says why nothing is happening (not calibrated, waiting for the station to clear). To stop PLC triggering you now have to un-calibrate the points or disconnect the PLC. The cycle's VIN / colour / finish stay placeholders until MES supplies them (unchanged). Tests: `tests/test_plc.py`.
- **PLC sensor ≥ 13000 resets hood/roof (user request).** `STATION_RESET_VALUE = 13000` in `plc.py`: when the live reading is at or above that (empty / far on this station), any partial hood/roof captures are cleared and both tiles go back to Waiting on the same armed cycle. That reading also counts as station-clear so the next cycle can arm after `stableSamples`.
- **PLC sequence hood → roof → 13000 → hood again (user request).** Roof never fires before hood in the same cycle. After a successful roof capture, `_roof_locked_until_reset` ignores further roof-range hits (roof → sunroof → roof) and will not auto-arm until ≥ 13000; the next cycle then waits for hood first, not roof.
- **PLC capture is non-blocking (bugfix).** Hood/roof camera saves run on a background thread; the point is marked `capturing` immediately so roof can count while hood is still writing, and a ≥13000 reset is deferred while a capture is in progress. Previously the PLC loop blocked on the camera, often resumed at ~13000, wiped the hood capture, then showed roof as “In range 0/10” without firing.
- **After hood, stay on roof (user request).** Once hood is captured, a ≥13000 spike no longer clears hood / returns to “Waiting for hood”; the cycle keeps hood and waits for roof. Use **Reset hood / roof** (or finish roof, then ≥13000) to start a new pass.
- **PLC manual reset (user request).** Home → PLC panel **Reset hood / roof** calls `POST /api/plc/reset`: clears both captures, unlocks roof, and arms waiting for hood again (same effect as a far-sensor reset, without needing the value to hit 13000).
- `GET /api/colour/sample/{id}/view` became `POST` (it carries draft settings and the circles); the response headers `X-View-X0/-Y0/-Scale` map clicks back to image pixels.
- Added `POST /api/colour/sample/{id}/texture` (needed for the zoom inspector's texture table).
- The Settings page is a fixed kiosk grid, so the setup is a large modal opened from a compact "Colour & Pearl" panel (same pattern as the PLC calibration modal) instead of an inline card. The live-camera circle overlay on the camera preview (5.1 item 5) is **not** done; "Use live frame" in the test panel covers checking the live view.

### Verified
- `py -3.10 -m unittest discover -s tests` in `backend`: 56 tests pass (PLC auto-start included; engine, parity, estimator, settings, master rules, evaluate, LCH / delta maths, analysis document, same-document storage, revisions, hook incl. crash, full queue and an analysis that cannot be stored, sample store). On a real 12 MP frame the whole check incl. analysis takes ~0.8 s on the worker thread; the document is ~4 KB, strip ~45 KB, crop ~200 KB.
- `py -3.10 tests/integration_colour_flow.py [image]`: real MongoDB + real trigger service with a sample image as the frame. Trigger answers in ~27 ms, status goes `pending → pass/fail` ~200 ms later, `latest` on `/api/triggers/state` updates, analysis picture written; a wrong expected finish fails with "Expected Pearl, measured Candy". Cleans up after itself.
- REST API exercised against the running backend (also through the Vite proxy): validation errors, ops gets 403 on writes, duplicate master, averaging, alias, expired sample, upload of a bad file, pick, view, texture.
- Frontend: `tsc --noEmit` and `vite build` pass.

### Not verified / open
- The **Inspection details modal** (Reports) builds and type-checks, and its data comes from the verified API flow, but it has not been looked at in a browser. Inspections made before this change have no `analysis` field: the analysis section says so, and "Re-run colour check" creates one. The recheck endpoint itself was covered through its parts (revision storage, picture lookup), not called over HTTP.
- **The UI has not been looked at in a browser** (no browser was available in this session): layout, the circle drag / wheel interaction and the zoom inspector need a visual pass.
- **No real PLC / camera run**: the camera is in error on this machine (pypylon is not installed in this Python), so the trigger flow was tested with a sample image as the frame.
- Phase 6 left: load test of a burst of triggers, a PyInstaller build (`collect_submodules("app")` already includes the new package), API tests under `unittest` (`httpx` would be needed for `TestClient`).
- Still unvalidated with data: grain threshold 1.86 (no labelled pearl / candy images), tolerance ΔE 3, and the real master list (see `testColor/RESEARCH.md` section 4).
- `settings/colour` already exists in MongoDB: during API testing the hood circle was set to the prototype's circle (centre 43.5% / 15.5%, radius 3.8%); change it in Settings.
