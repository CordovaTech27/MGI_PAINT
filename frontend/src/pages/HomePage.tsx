import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { PageBackground } from '../components/PageBackground';
import { HeaderAction, useHeaderActions } from '../components/headerActions';
import { useAuth } from '../context/AuthContext';
import { CAMERA_STATE_LABEL, CameraStatus, parseCameraStatus } from '../utils/cameraSettings';
import {
  EMPTY_COUNTS,
  InspectionRecord,
  TriggerState,
  extraDetails,
  inspectionImageUrl,
  inspectionType,
  parseTriggerState,
  sourceLabel,
  text,
  typeLabel,
} from '../utils/inspections';
import { PlcStatus, TRIGGER_POINTS, parsePlcStatus } from '../utils/plc';
import './HomePage.css';

const STATUS_POLL_MS = 2000;
const TRIGGER_POLL_MS = 1000;
const STREAM_RETRY_MS = 2000;
const PREVIEW_RETRIES = 3;
const MANUAL_TRIGGER_TIMEOUT_MS = 15000;

// Sample data for Trigger Manual until VIN, colour and finish come from MES: a random VIN, the rest "Sample".
const VIN_CHARS = 'ABCDEFGHJKLMNPRSTUVWXYZ0123456789';
const SAMPLE = 'Sample';

function randomTriggerValues(): Record<string, string> {
  const vin = `LSKG${Array.from({ length: 13 }, () => VIN_CHARS[Math.floor(Math.random() * VIN_CHARS.length)]).join('')}`;
  return { vin, colour: SAMPLE, finish: SAMPLE, model: SAMPLE };
}
function useTriggerState(token: string | null): [TriggerState | null, () => void] {
  const [state, setState] = useState<TriggerState | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch('/api/triggers/state', { headers: { Authorization: `Bearer ${token}` } });
        if (res.ok && !cancelled) setState(parseTriggerState(await res.json()));
      } catch {
        // keep the last known state; the camera panel already reports a lost backend
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), TRIGGER_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token, tick]);

  return [state, useCallback(() => setTick((value) => value + 1), [])];
}

const STATUS_LABEL = { waiting: 'WAITING', pass: 'PASS', fail: 'FAIL' } as const;
const PLC_POLL_MS = 500;

function usePlcStatus(token: string | null): PlcStatus | null {
  const [status, setStatus] = useState<PlcStatus | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch('/api/plc/status', { headers: { Authorization: `Bearer ${token}` } });
        if (!cancelled) setStatus(res.ok ? parsePlcStatus(await res.json()) : null);
      } catch {
        if (!cancelled) setStatus(null);
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), PLC_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token]);

  return status;
}

function PlcPanel({ status, token }: { status: PlcStatus | null; token: string | null }) {
  const [resetting, setResetting] = useState(false);
  const cycle = status?.cycle;
  const settings = status?.settings;

  const resetTriggers = async () => {
    if (!token || resetting) return;
    setResetting(true);
    try {
      await fetch('/api/plc/reset', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
    } finally {
      setResetting(false);
    }
  };

  return (
    <section className="glass-panel home-plc">
      <div className="home-plc__header">
        <h2 className="panel-title">PLC trigger</h2>
        <span className={`home-plc__state home-plc__state--${status?.connected ? 'ok' : 'down'}`}>
          {status?.connected ? 'PLC connected' : 'PLC not connected'}
        </span>
        <span className="home-plc__value" title={status?.tag}>
          {status?.connected ? status.value : status?.message || 'Backend not reachable'}
        </span>
        <button
          type="button"
          className="home-plc__reset"
          onClick={() => void resetTriggers()}
          disabled={!token || resetting}
          title="Clear hood and roof captures and wait for hood again"
        >
          {resetting ? 'Resetting…' : 'Reset hood / roof'}
        </button>
      </div>
      <div className="home-plc__points">
        {TRIGGER_POINTS.map(({ name, label }) => {
          const point = cycle?.points[name];
          const hood = cycle?.points.hood;
          const calibrated = settings?.points[name].setpoint !== null && settings?.points[name].setpoint !== undefined;
          const hoodReady = Boolean(hood?.captured || hood?.capturing);
          const roofBlocked =
            name === 'roof' &&
            cycle?.armed &&
            !point?.captured &&
            !point?.capturing &&
            (status?.roofLockedUntilReset || (settings?.points.hood.setpoint != null && !hoodReady));
          const state = !calibrated
            ? 'off'
            : point?.captured
              ? 'done'
              : point?.capturing
                ? 'counting'
                : point?.error && cycle?.armed
                  ? 'error'
                  : roofBlocked
                    ? 'waiting'
                    : cycle?.armed
                      ? point?.inRange
                        ? 'counting'
                        : 'waiting'
                      : 'idle';
          const detail = !calibrated
            ? 'Not calibrated'
            : point?.captured
              ? `Captured ${new Date(point.captured.at).toLocaleTimeString()}`
              : point?.capturing
                ? 'Capturing…'
                : point?.error && cycle?.armed
                  ? point.error
                  : status?.roofLockedUntilReset && name === 'roof'
                    ? 'Waiting for reset'
                    : name === 'roof' && cycle?.armed && settings?.points.hood.setpoint != null && !hoodReady
                      ? 'After hood'
                      : cycle?.armed
                        ? point?.inRange
                          ? `In range ${point.count}/${settings?.stableSamples ?? 0}`
                          : 'Waiting'
                        : point?.inRange
                          ? 'In range'
                          : 'Idle';
          return (
            <div key={name} className={`home-plc__point home-plc__point--${state}`} title={detail}>
              <span className="home-plc__point-label">{label}</span>
              <span className="home-plc__point-detail">{detail}</span>
            </div>
          );
        })}
      </div>
      <span className="home-plc__message">{cycle?.message || ''}</span>
    </section>
  );
}

function ResetPointsCard({ status }: { status: PlcStatus | null }) {
  const spots = status?.resetSpots;
  if (!spots || spots.total === 0) return null;
  return (
    <section className="glass-panel home-reset-spots">
      <div className="home-reset-spots__header">
        <h2 className="panel-title">Reset points</h2>
        <span className="home-reset-spots__count">
          {spots.identified} of {spots.total} identified
        </span>
      </div>
      <div className="home-reset-spots__signals">
        {spots.points.map((point) => (
          <div
            key={point.n}
            className={`home-reset-spots__signal${point.identified ? ' home-reset-spots__signal--on' : ''}`}
            title={point.identified ? `Point ${point.n} identified` : `Point ${point.n} not identified`}
          >
            <span className="home-reset-spots__lamp" />
            <span className="home-reset-spots__number">{point.n}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function useCameraStatus(token: string | null): CameraStatus | null {
  const [status, setStatus] = useState<CameraStatus | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch('/api/camera/status', { headers: { Authorization: `Bearer ${token}` } });
        if (!cancelled) setStatus(res.ok ? parseCameraStatus(await res.json()) : null);
      } catch {
        if (!cancelled) setStatus(null);
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), STATUS_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token]);

  return status;
}

function LiveFeed({ token, status }: { token: string | null; status: CameraStatus | null }) {
  const [attempt, setAttempt] = useState(0);
  const [streamFailed, setStreamFailed] = useState(false);
  const seenFrame = useRef({ id: -1, at: 0 });
  const online = status?.status === 'online';

  // A stalled multipart stream does not fire img onError, so the panel stays black
  // while status still says Live. Reconnect when the frame id stops advancing.
  useEffect(() => {
    if (!online) return;
    const id = status?.frameId ?? 0;
    const now = Date.now();
    if (seenFrame.current.id !== id) {
      seenFrame.current = { id, at: now };
      return;
    }
    if (now - seenFrame.current.at >= 4000) {
      seenFrame.current = { id, at: now };
      setAttempt((value) => value + 1);
    }
  }, [online, status]);

  useEffect(() => {
    if (!streamFailed) return;
    const timer = window.setTimeout(() => {
      setStreamFailed(false);
      setAttempt((value) => value + 1);
    }, STREAM_RETRY_MS);
    return () => window.clearTimeout(timer);
  }, [streamFailed]);

  const message = !status
    ? 'Backend not reachable'
    : online
      ? streamFailed
        ? 'Reconnecting to live feed…'
        : null
      : status.message || 'Camera offline';

  return (
    <div className="home-frame__view">
      {online && token && !streamFailed ? (
        <img
          key={attempt}
          src={`/api/camera/stream?token=${encodeURIComponent(token)}&n=${attempt}`}
          alt="Live camera feed"
          className="home-frame__image"
          onError={() => setStreamFailed(true)}
        />
      ) : null}
      {message ? (
        <div className="home-frame__overlay">
          <span className={`home-frame__state home-frame__state--${status?.status ?? 'error'}`}>
            {status ? CAMERA_STATE_LABEL[status.status] : 'No connection'}
          </span>
          <span className="home-frame__message">{message}</span>
        </div>
      ) : null}
    </div>
  );
}

function CapturedView({
  record,
  token,
  error,
}: {
  record: InspectionRecord | null;
  token: string | null;
  error: string;
}) {
  const imageId = record?.image ? record.id : null;
  // Keyed to the image rather than reset in an effect: a cached image can fire onLoad first.
  const [retries, setRetries] = useState<{ id: string | null; count: number }>({ id: null, count: 0 });
  const [loadedSrc, setLoadedSrc] = useState<string | null>(null);
  const attempt = retries.id === imageId ? retries.count : 0;

  const failed = attempt > PREVIEW_RETRIES;
  const problem =
    error || record?.captureError || record?.storeError || (failed ? 'Captured image is not available' : '');
  const idle = record ? problem || 'Loading capture…' : problem || 'Press Trigger Manual to capture';
  const src = imageId && token && !failed ? `${inspectionImageUrl(imageId, 'preview', token)}&n=${attempt}` : null;
  const loaded = src !== null && loadedSrc === src;
  const rois = record?.result?.rois ?? [];
  const imgW = record?.image?.width ?? 0;
  const imgH = record?.image?.height ?? 0;
  const stroke = imgW ? Math.max(2, imgW / 450) : 2;

  return (
    <div className="home-frame__view">
      {src ? (
        <img
          key={src}
          src={src}
          alt="Captured frame"
          className="home-frame__image"
          onLoad={() => setLoadedSrc(src)}
          onError={() =>
            window.setTimeout(() => setRetries({ id: imageId, count: attempt + 1 }), 1000)
          }
        />
      ) : null}
      {loaded && rois.length > 0 && imgW > 0 && imgH > 0 ? (
        <svg
          className="home-frame__svg"
          viewBox={`0 0 ${imgW} ${imgH}`}
          preserveAspectRatio="xMidYMid meet"
        >
          {rois.map((roi, idx) => {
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
                  stroke="#111"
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
                  fontSize={Math.max(18, imgW / 55)}
                  fontWeight="bold"
                >
                  {label}
                </text>
              </g>
            );
          })}
        </svg>
      ) : null}
      {!loaded ? (
        <div className="home-frame__overlay">
          <span className="home-frame__message">{idle}</span>
        </div>
      ) : null}
      {loaded && problem ? (
        <span className="home-frame__toast">{problem}</span>
      ) : null}
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="home-vin__expected">
      <span className="home-vin__expected-label">{label}</span>
      <span className="home-vin__expected-value" title={value ?? undefined}>
        {value ?? '—'}
      </span>
    </div>
  );
}

function ResultTile({
  label,
  value,
  sub,
  swatch,
  tone,
  note,
}: {
  label: string;
  value: string | null;
  sub?: string | null;
  swatch?: string | null;
  tone?: 'accent';
  note?: boolean;
}) {
  return (
    <div className="home-result-tile">
      <span className="home-result-tile__label">{label}</span>
      <span
        className={`home-result-tile__value${tone ? ` home-result-tile__value--${tone}` : ''}${
          note ? ' home-result-tile__value--note' : ''
        }${value ? '' : ' home-result-tile__value--empty'}`}
      >
        {swatch ? <span className="home-result-tile__swatch" style={{ background: swatch }} /> : null}
        {value ?? '—'}
      </span>
      {sub ? <span className="home-result-tile__sub">{sub}</span> : null}
    </div>
  );
}

function SummaryTile({ label, value, tone }: { label: string; value: number; tone?: 'pass' | 'fail' }) {
  return (
    <div className={`home-summary-tile${tone ? ` home-summary-tile--${tone}` : ''}`}>
      <span className="home-summary-tile__label">{label}</span>
      <span className="home-summary-tile__value">{value}</span>
    </div>
  );
}

export function HomePage() {
  const { token } = useAuth();
  const camera = useCameraStatus(token);
  const [triggers, refreshTriggers] = useTriggerState(token);
  const [capturing, setCapturing] = useState(false);
  const [triggerError, setTriggerError] = useState('');
  const plc = usePlcStatus(token);
  const resetSeen = useRef<number | null>(null);
  const plcLoaded = plc !== null;
  const resetId = plc?.vehicleReset?.id ?? 0;
  const resetMessage = plc?.vehicleReset?.message || 'Awaiting new vehicle.';
  const [resetToast, setResetToast] = useState<string | null>(null);
  useEffect(() => {
    // The first status after open already includes the last reset. Record it
    // and stay quiet. Toast only when a new reset arrives while this page is open.
    if (!plcLoaded) return;
    if (resetSeen.current === null) {
      resetSeen.current = resetId;
      return;
    }
    if (resetId === resetSeen.current) return;
    const previous = resetSeen.current;
    resetSeen.current = resetId;
    if (resetId <= previous) return;
    setResetToast(resetMessage);
    const timer = window.setTimeout(() => setResetToast(null), 6000);
    return () => window.clearTimeout(timer);
  }, [plcLoaded, resetId, resetMessage]);

  const latest = triggers?.latest ?? null;
  const capture = latest?.image ?? null;
  const result = latest?.result ?? null;
  const summary = triggers?.today ?? EMPTY_COUNTS;

  const triggerManual = useCallback(async () => {
    if (!token) return;
    setCapturing(true);
    setTriggerError('');
    try {
      const res = await fetch('/api/triggers/manual', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(randomTriggerValues()),
        signal: AbortSignal.timeout(MANUAL_TRIGGER_TIMEOUT_MS),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Trigger failed');
      refreshTriggers();
    } catch (err) {
      setTriggerError(
        err instanceof DOMException && err.name === 'TimeoutError'
          ? 'The backend did not answer the trigger'
          : err instanceof Error
            ? err.message
            : 'Trigger failed',
      );
    } finally {
      setCapturing(false);
    }
  }, [token, refreshTriggers]);

  // PLC triggering is automatic and has no control here; Trigger Manual is the only button.
  const cameraOnline = camera?.status === 'online';
  const headerActions = useMemo<HeaderAction[]>(
    () => [
      {
        id: 'trigger',
        label: capturing ? 'Capturing…' : 'Trigger Manual',
        onClick: () => void triggerManual(),
        disabled: capturing,
        title: 'Capture now with a random VIN and sample colour and finish',
      },
    ],
    [capturing, triggerManual],
  );
  useHeaderActions(headerActions);

  const vin = text(latest?.vin);
  const detectedType = latest ? inspectionType(latest) ?? text(result?.position) : text(result?.position);
  const typeName = detectedType ? typeLabel(detectedType) : null;
  const colourNotApplicable =
    detectedType?.toLowerCase() === 'roof' || detectedType?.toLowerCase() === 'false hood';
  const expectedColour = text(latest?.colour);
  const expectedFinish = text(latest?.finish);
  const extras = extraDetails(latest?.details);
  const status = latest?.status === 'pass' || latest?.status === 'fail' ? latest.status : 'waiting';
  const showFinish = Boolean(result?.finish);
  const expected = (
    showFinish ? [expectedFinish, expectedColour] : [expectedColour]
  )
    .filter(Boolean)
    .join(' ') || null;
  const colourValue = result?.colour
    ? showFinish
      ? `${result.finish} ${result.colour}`
      : result.colour
    : null;
  const colourSubParts = [
    result?.deltaE !== null && result?.deltaE !== undefined
      ? `ΔE00 ${result.deltaE.toFixed(2)}${result.tolerance ? ` / ${result.tolerance}` : ''}`
      : null,
    showFinish && result?.flakeDensityFine !== null && result?.flakeDensityFine !== undefined
      ? `Fine ${result.flakeDensityFine.toFixed(1)} · Coarse ${(result.flakeDensity ?? 0).toFixed(1)} /10k`
      : null,
  ].filter(Boolean);
  const colourSub = colourSubParts.length ? colourSubParts.join(' · ') : null;
  const resolution =
    camera?.current?.width && camera.current.height ? `${camera.current.width} × ${camera.current.height}` : null;
  const cameraMeta =
    camera?.status === 'online'
      ? [camera.model ? `Basler ${camera.model}` : null, resolution, `${camera.measuredFps} FPS`]
          .filter(Boolean)
          .join(' · ')
      : null;

  return (
    <PageBackground>
      {resetToast ? <div className="home-reset-toast">{resetToast}</div> : null}
      <div className="home-dashboard">
        <section className="glass-panel home-live">
          <div className="home-live__frames">
            <figure className="home-frame">
              <figcaption className="home-frame__header">
                <h2 className="panel-title">Live feed</h2>
                {cameraOnline ? <span className="home-live__badge">Live</span> : null}
                <span className="home-frame__meta">{cameraMeta}</span>
              </figcaption>
              <LiveFeed token={token} status={camera} />
            </figure>
            <figure className="home-frame">
              <figcaption className="home-frame__header">
                <h2 className="panel-title">Captured</h2>
                <span className="home-frame__meta" title={capture?.path}>
                  {latest
                    ? [
                        new Date(latest.triggeredAt).toLocaleTimeString(),
                        sourceLabel(latest.source),
                        capture ? `${capture.width} × ${capture.height}` : null,
                        capture?.filename,
                      ]
                        .filter(Boolean)
                        .join(' · ')
                    : null}
                </span>
              </figcaption>
              <CapturedView record={latest} token={token} error={triggerError} />
            </figure>
          </div>
        </section>

        <aside className="home-side">
          <section className="glass-panel home-vin">
            <h2 className="panel-title">Current VIN (MES)</h2>
            <span className={`home-vin__number${vin ? '' : ' home-vin__number--empty'}`}>
              {vin ?? 'Waiting for VIN'}
            </span>
            <div className="home-vin__details">
              <DetailRow label="Expected colour" value={expectedColour} />
              {showFinish ? <DetailRow label="Expected finish" value={expectedFinish} /> : null}
              {extras.map((row) => (
                <DetailRow key={row.key} label={row.label} value={row.value} />
              ))}
            </div>
          </section>

          <PlcPanel status={plc} token={token} />
          <ResetPointsCard status={plc} />

          <section className="glass-panel home-results">
            <h2 className="panel-title">Results</h2>
            {colourNotApplicable ? null : (
              <div className={`home-status home-status--${status}`}>
                <span className="home-status__label">Status</span>
                <span className="home-status__value">{STATUS_LABEL[status]}</span>
                <span className="home-status__expected">
                  {status === 'fail' && result?.reason
                    ? result.reason
                    : expected
                      ? `Expected · ${expected}`
                      : 'No inspection yet'}
                </span>
              </div>
            )}
            <div className="home-results__tiles">
              <ResultTile
                label="Colour"
                value={colourNotApplicable ? 'Not applicable as of now' : colourValue}
                sub={colourNotApplicable ? null : colourSub}
                swatch={colourNotApplicable ? null : (result?.swatch ?? null)}
                note={colourNotApplicable}
              />
              <ResultTile label="Position" value={typeName} />
            </div>
          </section>

          <section className="glass-panel home-summary">
            <h2 className="panel-title">Summary</h2>
            <div className="home-summary__tiles">
              <SummaryTile label="Total" value={summary.total} />
              <SummaryTile label="Pass" value={summary.pass} tone="pass" />
              <SummaryTile label="Fail" value={summary.fail} tone="fail" />
            </div>
          </section>
        </aside>
      </div>
    </PageBackground>
  );
}
