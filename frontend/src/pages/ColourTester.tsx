import { ChangeEvent, PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from 'react';
import { AddMasterColour } from '../components/AddMasterColour';
import { ColourReadingView } from '../components/ColourReadingView';
import { NumberInput } from '../components/NumberInput';
import {
  api,
  ColourReading,
  ColourSettings,
  errorText,
  formatLab,
  LegendItem,
  PickResult,
  POSITIONS,
  Position,
} from '../utils/colour';
import {
  ModelRoiSettings as ModelRoiConfig,
  RoiTarget,
  VEHICLE_MODELS,
  circlesForTarget,
  withCirclePatch,
} from '../utils/modelRoi';
import { ColourZoom } from './ColourZoom';

interface Sample {
  sampleId: string;
  width: number;
  height: number;
  source: 'upload' | 'live';
  name: string;
}

interface Measured {
  reading: ColourReading;
  images: { paint: string | null; grain: string | null; validity: string | null };
  legend: LegendItem[];
}

interface Props {
  token: string;
  draft: ColourSettings;
  onDraftChange: (next: ColourSettings) => void;
  modelRoi: ModelRoiConfig;
  onModelRoiChange: (next: ModelRoiConfig) => void;
  roiTarget: RoiTarget;
  onRoiTargetChange: (target: RoiTarget) => void;
  onMastersChanged: () => void;
}

const MEASURE_DELAY_MS = 250;
const MIN_RADIUS = 0.005;
const MAX_RADIUS = 0.5;

export function ColourTester({
  token,
  draft,
  onDraftChange,
  modelRoi,
  onModelRoiChange,
  roiTarget,
  onRoiTargetChange,
  onMastersChanged,
}: Props) {
  const [sample, setSample] = useState<Sample | null>(null);
  const [position, setPosition] = useState<Position>('hood');
  const [mode, setMode] = useState<'circle' | 'pick'>('circle');
  const [viewMode, setViewMode] = useState<'roi' | 'mask'>('roi');
  const [measured, setMeasured] = useState<Measured | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [pickPoint, setPickPoint] = useState<{ x: number; y: number } | null>(null);
  const [pickRadius, setPickRadius] = useState(30);
  const [picked, setPicked] = useState<PickResult | null>(null);
  const [zooming, setZooming] = useState(false);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<{ startX: number; startY: number; moved: boolean } | null>(null);
  const dragRoiRef = useRef<number | null>(null);
  const requestRef = useRef(0);
  const draftRef = useRef(draft);
  const modelRoiRef = useRef(modelRoi);
  const roiTargetRef = useRef(roiTarget);
  draftRef.current = draft;
  modelRoiRef.current = modelRoi;
  roiTargetRef.current = roiTarget;

  const activeCircles = circlesForTarget(modelRoi, roiTarget);
  const measureSettings: ColourSettings = { ...draft, circles: activeCircles };

  // --- measure the sample whenever the draft, ROI target or position changes
  useEffect(() => {
    if (!sample) return;
    const mine = ++requestRef.current;
    const timer = window.setTimeout(async () => {
      setBusy(true);
      try {
        const data = await api<Measured>(token, `/api/colour/sample/${sample.sampleId}/measure`, 'POST', {
          position,
          settings: measureSettings,
        });
        if (mine !== requestRef.current) return;
        setMeasured(data);
        setError('');
      } catch (err) {
        if (mine === requestRef.current) setError(err instanceof Error ? err.message : 'Could not measure the image');
      } finally {
        if (mine === requestRef.current) setBusy(false);
      }
    }, MEASURE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [sample, position, draft, modelRoi, roiTarget, token]);

  // --- wheel resizes the circle (needs a non-passive listener so the page does not scroll)
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || mode !== 'circle') return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const circles = circlesForTarget(modelRoiRef.current, roiTargetRef.current);
      const circle = circles[position];
      const r = Math.min(MAX_RADIUS, Math.max(MIN_RADIUS, circle.r * (event.deltaY < 0 ? 1.08 : 1 / 1.08)));
      applyCirclePatch({ r });
    };
    svg.addEventListener('wheel', onWheel, { passive: false });
    return () => svg.removeEventListener('wheel', onWheel);
  }, [sample, mode, position, onModelRoiChange, onDraftChange]);

  async function loadFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      const res = await fetch('/api/colour/sample', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': file.type || 'application/octet-stream' },
        body: file,
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error(errorText(data, 'Could not load the image'));
      startSample({ ...data, name: file.name });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the image');
      setBusy(false);
    }
  }

  async function useLiveFrame() {
    setBusy(true);
    setError('');
    try {
      const data = await api<Omit<Sample, 'name'>>(token, '/api/colour/sample/live', 'POST');
      startSample({ ...data, name: 'Live camera frame' });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not take the live frame');
      setBusy(false);
    }
  }

  function startSample(next: Sample) {
    setMeasured(null);
    setPicked(null);
    setPickPoint(null);
    setPickRadius(Math.max(8, Math.round(next.width * 0.008)));
    setSample(next);
  }

  function imagePoint(event: ReactPointerEvent<SVGSVGElement>): { x: number; y: number; scale: number } | null {
    const svg = svgRef.current;
    if (!svg || !sample) return null;
    const rect = svg.getBoundingClientRect();
    const scale = sample.width / rect.width;
    return { x: (event.clientX - rect.left) * scale, y: (event.clientY - rect.top) * scale, scale };
  }

  function applyCirclePatch(patch: Partial<{ cx: number; cy: number; r: number }>) {
    const target = roiTargetRef.current;
    const nextModel = withCirclePatch(modelRoiRef.current, target, position, patch);
    onModelRoiChange(nextModel);
    // Default target also drives the live colour-setup circles (processing default today).
    if (target === 'default') {
      const current = draftRef.current;
      onDraftChange({
        ...current,
        circles: {
          ...current.circles,
          [position]: { ...current.circles[position], ...patch },
        },
      });
    }
  }

  function onPointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    const point = imagePoint(event);
    if (!point || !sample) return;
    if (mode === 'pick') {
      void pickAt(Math.round(point.x), Math.round(point.y));
      return;
    }
    if (draftRef.current.autoRoiAroundGlare) return; // Auto mode places ROIs around glare
    const rois = measured?.reading.rois ?? [];
    for (let i = 0; i < rois.length; i++) {
      const r = rois[i];
      const half = r.size / 2;
      if (point.x >= r.x - half && point.x <= r.x + half && point.y >= r.y - half && point.y <= r.y + half) {
        event.currentTarget.setPointerCapture(event.pointerId);
        dragRoiRef.current = i;
        return;
      }
    }
  }

  function onPointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    const idx = dragRoiRef.current;
    const point = imagePoint(event);
    if (idx === null || !point || !sample) return;
    const current = draftRef.current;
    const baseRois =
      current.manualRois.length === current.roiCount
        ? [...current.manualRois]
        : (measured?.reading.rois ?? []).map((r) => ({ cx: r.x / sample.width, cy: r.y / sample.height }));
    if (idx < 0 || idx >= baseRois.length) return;
    baseRois[idx] = {
      cx: Math.min(0.98, Math.max(0.02, point.x / sample.width)),
      cy: Math.min(0.98, Math.max(0.02, point.y / sample.height)),
    };
    onDraftChange({ ...current, manualRois: baseRois });
  }

  async function pickAt(x: number, y: number) {
    if (!sample) return;
    setPickPoint({ x, y });
    try {
      const data = await api<PickResult>(token, `/api/colour/sample/${sample.sampleId}/pick`, 'POST', {
        x,
        y,
        r: pickRadius,
        settings: { ...draftRef.current, circles: circlesForTarget(modelRoiRef.current, roiTargetRef.current) },
      });
      setPicked(data);
    } catch (err) {
      setPicked({ ok: false, message: err instanceof Error ? err.message : 'Could not pick the colour' });
    }
  }

  const circle = activeCircles[position];
  const resolved = measured?.reading.circle;
  const light = measured?.reading.light;
  const stroke = sample ? Math.max(2, sample.width / 500) : 2;
  const targetLabel = roiTarget === 'default' ? 'Default' : roiTarget;
  const modelFollowsDefault =
    roiTarget !== 'default' && (modelRoi.models[roiTarget]?.useDefault ?? true);

  // The one "add to master colours" box saves the picked point while picking, otherwise the circle's colour.
  const addSource =
    mode === 'pick' && picked?.ok && picked.lab
      ? { lab: picked.lab, hex: picked.hex ?? '', label: 'picked point', matchedName: undefined, focusKey: `${pickPoint?.x}-${pickPoint?.y}` }
      : measured?.reading.ok && measured.reading.lab
        ? {
            lab: measured.reading.lab,
            hex: measured.reading.hex ?? '',
            label: `${position} (${(measured.reading.rois ?? []).filter((r) => r.good).length}/${(measured.reading.rois ?? []).length} valid ROIs)`,
            matchedName: measured.reading.match.status === 'MATCH' ? measured.reading.match.name : undefined,
            focusKey: '',
          }
        : null;

  return (
    <div className="colour-tester">
      <div className="colour-tester__toolbar">
        <label className="settings-btn settings-btn--primary colour-tester__file">
          Load image…
          <input type="file" accept=".bmp,.png,.jpg,.jpeg,image/*" onChange={loadFile} hidden />
        </label>
        <button type="button" className="settings-btn settings-btn--ghost" onClick={() => void useLiveFrame()} disabled={busy}>
          Use live frame
        </button>
        <div className="colour-tester__seg" role="group" aria-label="Position">
          {POSITIONS.map(({ name, label }) => (
            <button key={name} type="button" className={position === name ? 'is-on' : ''} onClick={() => setPosition(name)}>
              {label}
            </button>
          ))}
        </div>
        <label className="colour-tester__roi-target" title="Which ROI this circle edit is saved against">
          <span>ROI for</span>
          <select
            className="settings-input"
            value={roiTarget}
            onChange={(event) => onRoiTargetChange(event.target.value as RoiTarget)}
          >
            <option value="default">Default</option>
            {VEHICLE_MODELS.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <div className="colour-tester__seg" role="group" aria-label="View mode">
          <button type="button" className={viewMode === 'roi' ? 'is-on' : ''} onClick={() => setViewMode('roi')}>
            ROI Overlay
          </button>
          <button type="button" className={viewMode === 'mask' ? 'is-on' : ''} onClick={() => setViewMode('mask')}>
            Glare Mask
          </button>
        </div>
        <div className="colour-tester__seg" role="group" aria-label="ROI mode">
          <button
            type="button"
            className={draft.autoRoiAroundGlare ? 'is-on' : ''}
            onClick={() => onDraftChange({ ...draft, autoRoiAroundGlare: true })}
            title="Automatically place ROIs around the largest red glare region"
          >
            Auto (glare)
          </button>
          <button
            type="button"
            className={!draft.autoRoiAroundGlare ? 'is-on' : ''}
            onClick={() => onDraftChange({ ...draft, autoRoiAroundGlare: false })}
            title="Place ROIs manually based on settings / click on image"
          >
            Manual
          </button>
        </div>
        <div className="colour-tester__seg" role="group" aria-label="Mouse mode">
          <button type="button" className={mode === 'circle' ? 'is-on' : ''} onClick={() => setMode('circle')} title="Click to move manual ROI anchor">
            Move ROI
          </button>
          <button type="button" className={mode === 'pick' ? 'is-on' : ''} onClick={() => setMode('pick')} title="Click the paint to read its colour">
            Pick colour
          </button>
        </div>
        <span className="colour-tester__state">{busy ? 'Working…' : sample ? sample.name : ''}</span>
      </div>

      {error ? (
        <p className="settings-modal__error" role="alert">
          {error}
        </p>
      ) : null}

      {!sample ? (
        <div className="colour-tester__empty">
          Load a test image from this computer, or take the live camera frame. Nothing is saved: the image stays in memory
          for a few minutes only.
          <br />
          Then choose ROI for (Default or a model), click to place the {position} circle, drag for radius, wheel to resize.
        </div>
      ) : (
        <>
          <div className="colour-tester__image">
            <img
              src={
                viewMode === 'mask'
                  ? `/api/colour/sample/${sample.sampleId}/mask?glareThresh=${draft.glareThresh}&darkThresh=${draft.darkThresh}&token=${encodeURIComponent(token)}`
                  : `/api/colour/sample/${sample.sampleId}/preview?token=${encodeURIComponent(token)}`
              }
              alt={viewMode === 'mask' ? 'Glare mask' : 'Test image'}
              draggable={false}
            />
            <svg
              ref={svgRef}
              viewBox={`0 0 ${sample.width} ${sample.height}`}
              className={mode === 'pick' ? 'is-pick' : ''}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={() => {
                dragRef.current = null;
                dragRoiRef.current = null;
              }}
              onPointerCancel={() => {
                dragRef.current = null;
                dragRoiRef.current = null;
              }}
            >
              {light ? (
                <>
                  <circle cx={light.cx} cy={light.cy} r={stroke * 4} fill="none" stroke="#ff9800" strokeWidth={stroke} />
                  <circle cx={light.cx} cy={light.cy} r={stroke * 1.2} fill="#ff9800" />
                </>
              ) : null}
              {measured?.reading.rois && measured.reading.rois.length > 0
                ? measured.reading.rois.map((roi, idx) => {
                    const half = roi.size / 2;
                    const col = roi.good ? '#00e639' : '#ff2e2e';
                    const label = roi.good ? `R${idx + 1}: OK` : `R${idx + 1}: ${roi.reason}`;
                    return (
                      <g key={idx}>
                        <rect
                          x={roi.x - half}
                          y={roi.y - half}
                          width={roi.size}
                          height={roi.size}
                          fill="none"
                          stroke="#1f1f1f"
                          strokeWidth={stroke * 2.4}
                        />
                        <rect
                          x={roi.x - half}
                          y={roi.y - half}
                          width={roi.size}
                          height={roi.size}
                          fill="none"
                          stroke={col}
                          strokeWidth={stroke * 1.2}
                        />
                        <text
                          x={roi.x - half}
                          y={Math.max(stroke * 10, roi.y - half - stroke * 3)}
                          fill={col}
                          stroke="#111"
                          strokeWidth={stroke * 0.6}
                          paintOrder="stroke"
                          fontSize={Math.max(16, sample.width / 65)}
                          fontWeight="bold"
                        >
                          {label}
                        </text>
                      </g>
                    );
                  })
                : null}
              {pickPoint ? (
                <>
                  <circle cx={pickPoint.x} cy={pickPoint.y} r={pickRadius} fill="none" stroke="#1f1f1f" strokeWidth={stroke * 2.4} />
                  <circle cx={pickPoint.x} cy={pickPoint.y} r={pickRadius} fill="none" stroke="#00b7ff" strokeWidth={stroke} />
                </>
              ) : null}
            </svg>
          </div>
          <div className="colour-tester__meta">
            <strong>{targetLabel}</strong>
            {modelFollowsDefault ? ' (was following default — editing sets its own ROI)' : null}
            {' · '}
            {sample.width} × {sample.height} px · {position} centre {(circle.cx * 100).toFixed(1)}% /{' '}
            {(circle.cy * 100).toFixed(1)}%, radius {Math.round(resolved?.r ?? circle.r * sample.width)} px
            <button type="button" className="settings-btn settings-btn--ghost" disabled={!measured} onClick={() => setZooming(true)}>
              Zoom into circle…
            </button>
          </div>

          {mode === 'pick' ? (
            <div className="colour-picker">
              <div className="colour-picker__row">
                <label>
                  Pick radius (px)
                  <NumberInput value={pickRadius} min={4} max={400} step={2} onChange={setPickRadius} />
                </label>
                <span className="colour-picker__hint">Click the paint. The blue circle is the area that is read.</span>
              </div>
              {picked ? (
                picked.ok ? (
                  <div className="colour-picker__result">
                    <span className="colour-reading__swatch" style={{ background: picked.hex }} />
                    <div className="colour-picker__numbers">
                      Lab {formatLab(picked.lab)} · {picked.hex}
                      <br />
                      grain {picked.grain?.toFixed(2)} → {picked.sparkle ? 'sparkle (pearl)' : 'no sparkle (candy)'}
                      {picked.warning ? <div className="colour-reading__note colour-reading__note--warn">WARNING: {picked.warning}</div> : null}
                    </div>
                    <span className="colour-picker__hint">Name it and add it to the master colours with the box under the result below.</span>
                  </div>
                ) : (
                  <p className="settings-modal__error">{picked.message}</p>
                )
              ) : null}
            </div>
          ) : null}

          {measured ? (
            <ColourReadingView
              reading={measured.reading}
              images={measured.images}
              legend={measured.legend}
              grainThreshold={draft.finishMinDensity}
              actions={
                addSource ? (
                  <AddMasterColour
                    token={token}
                    lab={addSource.lab}
                    hex={addSource.hex}
                    sourceLabel={addSource.label}
                    defaultTolerance={draft.toleranceDe}
                    matchedName={addSource.matchedName}
                    focusKey={addSource.focusKey}
                    onSaved={onMastersChanged}
                  />
                ) : null
              }
            />
          ) : null}
        </>
      )}

      {zooming && sample && measured ? (
        <ColourZoom
          token={token}
          sampleId={sample.sampleId}
          position={position}
          draft={measureSettings}
          circle={[measured.reading.circle.cx, measured.reading.circle.cy, measured.reading.circle.r]}
          onClose={() => setZooming(false)}
        />
      ) : null}
    </div>
  );
}
