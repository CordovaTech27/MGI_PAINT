import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { PageBackground } from '../components/PageBackground';
import { HeaderAction, useHeaderActions } from '../components/headerActions';
import { useAuth } from '../context/AuthContext';
import { CAMERA_STATE_LABEL, CameraStatus, parseCameraStatus } from '../utils/cameraSettings';
import {
  EMPTY_COUNTS,
  InspectionCounts,
  InspectionRecord,
  TriggerState,
  inspectionColourLabel,
  inspectionImageUrl,
  inspectionShowsFinish,
  inspectionStatusLabel,
  inspectionType,
  isProcessedWithoutScanning,
  isRoofWithoutColourCheck,
  isSingleToneRoofNotApplicable,
  masterMatchBadge,
  parseInspectionPage,
  parseTriggerState,
  SINGLE_TONE_ROOF_LABEL,
  sourceLabel,
  text,
  typeLabel,
  UNSCANNED_LABEL,
} from '../utils/inspections';
import { PlcStatus, TRIGGER_POINTS, parsePlcStatus } from '../utils/plc';
import './HomePage.css';

const STATUS_POLL_MS = 2000;
const TRIGGER_POLL_MS = 1000;
const TRACE_POLL_MS = 500;
// USB keyboard scanners type a barcode as a fast burst (same timing as MG-VIN).
const IDLE_SUBMIT_MS = 120;

interface TraceCurrent {
  traceId: string;
  colour: string;
  dualTone: boolean;
  roofColour: string;
  model: string;
  source: string;
  error: string;
  modelError: string;
  live: boolean;
  inactive: boolean;
  scanner: 'hid' | 'com';
  bufferId: string;
  bufferColour: string;
  bufferModel: string;
  bufferDualTone: boolean;
  bufferRoofColour: string;
  traceIdLength: number;
  scanRejectId: number;
  scanRejectReason: string;
  scanRejectMessage: string;
}

function parseTracePayload(data: unknown, previous: TraceCurrent | null): TraceCurrent {
  const payload = data && typeof data === 'object' ? (data as Record<string, unknown>) : {};
  const current = payload.current && typeof payload.current === 'object' ? (payload.current as Record<string, unknown>) : {};
  const buffer = payload.buffer && typeof payload.buffer === 'object' ? (payload.buffer as Record<string, unknown>) : {};
  const settings = payload.settings && typeof payload.settings === 'object' ? (payload.settings as Record<string, unknown>) : {};
  const scanReject =
    payload.scanReject && typeof payload.scanReject === 'object' ? (payload.scanReject as Record<string, unknown>) : {};
  return {
    traceId: typeof current.traceId === 'string' ? current.traceId : '',
    colour: typeof current.colour === 'string' ? current.colour : '',
    dualTone: Boolean(current.dualTone),
    roofColour: typeof current.roofColour === 'string' ? current.roofColour : '',
    model: typeof current.model === 'string' ? current.model : '',
    source: typeof current.source === 'string' ? current.source : '',
    error: typeof current.error === 'string' ? current.error : '',
    modelError: typeof current.modelError === 'string' ? current.modelError : '',
    live: payload.settings ? settings.source === 'live' : previous?.live ?? true,
    inactive: payload.settings ? settings.source === 'inactive' : previous?.inactive ?? false,
    scanner: payload.settings ? (settings.scanner === 'com' ? 'com' : 'hid') : previous?.scanner ?? 'hid',
    bufferId: typeof buffer.traceId === 'string' ? buffer.traceId : '',
    bufferColour: typeof buffer.colour === 'string' ? buffer.colour : '',
    bufferModel: typeof buffer.model === 'string' ? buffer.model : '',
    bufferDualTone: Boolean(buffer.dualTone),
    bufferRoofColour: typeof buffer.roofColour === 'string' ? buffer.roofColour : '',
    traceIdLength: typeof current.traceIdLength === 'number' && current.traceIdLength > 0 ? current.traceIdLength : 20,
    scanRejectId: typeof scanReject.id === 'number' ? scanReject.id : previous?.scanRejectId ?? 0,
    scanRejectReason: typeof scanReject.reason === 'string' ? scanReject.reason : previous?.scanRejectReason ?? '',
    scanRejectMessage: typeof scanReject.message === 'string' ? scanReject.message : previous?.scanRejectMessage ?? '',
  };
}

const BUFFER_FULL_POPUP_MS = 10000;
const BUFFER_FULL_MESSAGE =
  'You cannot scan the TraceID as you already have one TraceID in buffer. Please wait for current car to get processing complete.';

function isBufferFullScanError(message: string): boolean {
  const text = message.toLowerCase();
  return text.includes('already have one traceid in buffer') || text.includes('buffer already has the next traceid');
}

function splitScans(raw: string, length: number): string[] {
  const code = normalizeScan(raw);
  if (!code) return [];
  if (length > 0 && code.length > length && code.length % length === 0) {
    const parts: string[] = [];
    for (let index = 0; index < code.length; index += length) parts.push(code.slice(index, index + length));
    return parts;
  }
  return [code];
}

function normalizeScan(raw: string): string {
  let code = raw.replace(/[\s-]/g, '').toUpperCase();
  if (code.startsWith('*') && code.endsWith('*') && code.length > 2) code = code.slice(1, -1);
  return code;
}

function useTraceCurrent(
  token: string | null,
): [TraceCurrent | null, () => void, (data: unknown) => void] {
  const [state, setState] = useState<TraceCurrent | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch('/api/traceid/current', { headers: { Authorization: `Bearer ${token}` } });
        if (!res.ok || cancelled) return;
        const data = await res.json();
        setState((previous) => parseTracePayload(data, previous));
      } catch {
        // keep the last known TraceID
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), TRACE_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token, tick]);

  return [
    state,
    useCallback(() => setTick((value) => value + 1), []),
    useCallback((data: unknown) => setState((previous) => parseTracePayload(data, previous)), []),
  ];
}
const STREAM_RETRY_MS = 2000;
const PREVIEW_RETRIES = 3;
const MANUAL_TRIGGER_TIMEOUT_MS = 15000;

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

const STATUS_LABEL = { waiting: 'WAITING', pass: 'PASS', fail: 'FAIL', unscanned: 'Crossed without scanning' } as const;

function localDate(value: Date): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, '0');
  const day = String(value.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function useTodaySummary(token: string | null): InspectionCounts {
  const [summary, setSummary] = useState<InspectionCounts>(EMPTY_COUNTS);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const poll = async () => {
      const today = localDate(new Date());
      try {
        const res = await fetch(
          `/api/inspections?result=all&offset=0&limit=1&from=${today}&to=${today}`,
          { headers: { Authorization: `Bearer ${token}` } },
        );
        if (!res.ok || cancelled) return;
        setSummary(parseInspectionPage(await res.json()).counts);
      } catch {
        // keep the last counts read from the database
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), TRIGGER_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token]);

  return summary;
}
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
          const hoodReady = Boolean(hood?.captured || hood?.capturing || (hood?.passed && !hood?.inRange));
          const roofBlocked =
            name === 'roof' &&
            cycle?.armed &&
            !point?.captured &&
            !point?.capturing &&
            (status?.roofLockedUntilReset || (settings?.points.hood.setpoint != null && !hoodReady));
          const crossedWithoutScan = Boolean(
            point?.unscanned ||
              (name === 'hood' && point?.passed && !point?.captured && !point?.capturing && !point?.inRange),
          );
          const roofSkipped = name === 'roof' && Boolean(point?.skippedCapture);
          const state = !calibrated
            ? 'off'
            : crossedWithoutScan
              ? 'unscanned'
              : roofSkipped
                ? 'unscanned'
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
            : crossedWithoutScan
              ? 'Crossed without scanning'
              : roofSkipped
                ? 'Not Applicable for single tone'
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
  hideResults,
}: {
  record: InspectionRecord | null;
  token: string | null;
  error: string;
  hideResults?: boolean;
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
  const rois = hideResults ? [] : (record?.result?.rois ?? []);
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

function recordColourValue(record: InspectionRecord | null): string | null {
  return inspectionColourLabel(record);
}

function recordColourSub(record: InspectionRecord | null): string | null {
  const result = record?.result;
  if (!result) return null;
  const parts = [
    result.deltaE !== null && result.deltaE !== undefined
      ? `ΔE00 ${result.deltaE.toFixed(2)}${result.tolerance ? ` / ${result.tolerance}` : ''}`
      : null,
    inspectionShowsFinish(record) && result.flakeDensityFine !== null && result.flakeDensityFine !== undefined
      ? `Fine ${result.flakeDensityFine.toFixed(1)} · Coarse ${(result.flakeDensity ?? 0).toFixed(1)} /10k`
      : null,
  ].filter(Boolean);
  return parts.length ? parts.join(' · ') : null;
}

function suiteTraceId(record: InspectionRecord | null): string {
  const fromDetails = typeof record?.details?.traceId === 'string' ? record.details.traceId.trim() : '';
  const vin = (record?.vin || '').trim();
  const value = fromDetails || vin;
  if (!value || value === 'TraceID unavailable') return '';
  return value;
}

function PositionResults({ title, record }: { title: string; record: InspectionRecord | null }) {
  const processedWithoutScan = isProcessedWithoutScanning(record);
  const skipVerdict = processedWithoutScan || isSingleToneRoofNotApplicable(record) || isRoofWithoutColourCheck(record);
  const status =
    record?.status === 'pass' || record?.status === 'fail' || record?.status === 'unscanned' ? record.status : 'waiting';
  const statusLabel = record ? inspectionStatusLabel(record) : 'WAITING';
  return (
    <div className="home-cycle-results">
      <h3 className="home-cycle-results__title">{title}</h3>
      <div className="home-results__tiles">
        <ResultTile label="Expected colour" value={record?.colour || null} />
        <ResultTile
          label="Actual Colour"
          value={skipVerdict && isRoofWithoutColourCheck(record) ? null : recordColourValue(record)}
          sub={skipVerdict ? null : recordColourSub(record)}
          swatch={skipVerdict ? null : (record?.result?.swatch ?? null)}
          badge={skipVerdict ? null : masterMatchBadge(record?.result)}
        />
        <ResultTile
          label="Status"
          value={statusLabel}
          sub={!skipVerdict && status === 'fail' ? record?.result?.reason || null : null}
          note={skipVerdict}
          tone={skipVerdict || status === 'unscanned' ? undefined : status}
          status
        />
        <ResultTile label="Position" value={title} />
      </div>
    </div>
  );
}

function RoofNaResults({ label }: { label: string }) {
  return (
    <div className="home-cycle-results">
      <h3 className="home-cycle-results__title">Roof</h3>
      <div className="home-results__tiles">
        <ResultTile label="Expected colour" value={null} />
        <ResultTile label="Actual Colour" value={null} />
        <ResultTile label="Status" value={label} note status />
        <ResultTile label="Position" value="Roof" />
      </div>
    </div>
  );
}

function NaCapture({ label, message = 'NA' }: { label: string; message?: string }) {
  return (
    <figure className="home-frame">
      <figcaption className="home-frame__header">
        <h2 className="panel-title">{label}</h2>
      </figcaption>
      <div className="home-frame__view home-frame__view--na">
        <span className={message === 'NA' ? 'home-frame__na' : 'home-frame__message'}>{message}</span>
      </div>
    </figure>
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
  badge,
  status,
}: {
  label: string;
  value: string | null;
  sub?: string | null;
  swatch?: string | null;
  tone?: 'accent' | 'pass' | 'fail' | 'waiting';
  note?: boolean;
  badge?: 'pass' | 'fail' | null;
  status?: boolean;
}) {
  return (
    <div className={`home-result-tile${status ? ` home-result-tile--status home-result-tile--${tone ?? 'waiting'}` : ''}`}>
      <span className="home-result-tile__label">{label}</span>
      <span
        className={`home-result-tile__value${tone ? ` home-result-tile__value--${tone}` : ''}${
          note ? ' home-result-tile__value--note' : ''
        }${value ? '' : ' home-result-tile__value--empty'}`}
      >
        {swatch ? <span className="home-result-tile__swatch" style={{ background: swatch }} /> : null}
        {value ?? '—'}
      </span>
      {badge ? <span className={`home-result-tile__badge home-result-tile__badge--${badge}`}>{badge === 'pass' ? 'PASS' : 'FAIL'}</span> : null}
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
  const summary = useTodaySummary(token);
  const [capturing, setCapturing] = useState(false);
  const [triggerError, setTriggerError] = useState('');
  const plc = usePlcStatus(token);
  const [trace, refreshTrace, applyTrace] = useTraceCurrent(token);
  const scanRef = useRef<HTMLInputElement>(null);
  const holdScanFocus = useRef(true);
  const [scanValue, setScanValue] = useState('');
  const scanValueRef = useRef('');
  const [scanError, setScanError] = useState('');
  const [clearingTrace, setClearingTrace] = useState(false);
  const scanIdle = useRef<number | undefined>(undefined);
  const lastScanKey = useRef(0);
  const scanQueue = useRef(Promise.resolve());
  const resetSeen = useRef<number | null>(null);
  const plcLoaded = plc !== null;
  const resetId = plc?.vehicleReset?.id ?? 0;
  const resetMessage = plc?.vehicleReset?.message || 'Awaiting new vehicle.';
  const [resetToast, setResetToast] = useState<string | null>(null);
  const [bufferFullPopup, setBufferFullPopup] = useState(false);
  const [bufferFullSeconds, setBufferFullSeconds] = useState(0);
  const scanRejectSeen = useRef<number | null>(null);
  const bufferFullTimer = useRef<number | undefined>(undefined);
  const bufferFullTick = useRef<number | undefined>(undefined);

  const hideBufferFullPopup = useCallback(() => {
    setBufferFullPopup(false);
    setBufferFullSeconds(0);
    if (bufferFullTimer.current !== undefined) window.clearTimeout(bufferFullTimer.current);
    if (bufferFullTick.current !== undefined) window.clearInterval(bufferFullTick.current);
    bufferFullTimer.current = undefined;
    bufferFullTick.current = undefined;
    holdScanFocus.current = true;
    scanRef.current?.focus();
  }, []);

  const showBufferFullPopup = useCallback(() => {
    setBufferFullPopup(true);
    setBufferFullSeconds(Math.ceil(BUFFER_FULL_POPUP_MS / 1000));
    if (bufferFullTimer.current !== undefined) window.clearTimeout(bufferFullTimer.current);
    if (bufferFullTick.current !== undefined) window.clearInterval(bufferFullTick.current);
    const started = Date.now();
    bufferFullTick.current = window.setInterval(() => {
      const left = Math.max(0, Math.ceil((BUFFER_FULL_POPUP_MS - (Date.now() - started)) / 1000));
      setBufferFullSeconds(left);
    }, 250);
    bufferFullTimer.current = window.setTimeout(() => hideBufferFullPopup(), BUFFER_FULL_POPUP_MS);
  }, [hideBufferFullPopup]);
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
  const hoodRecord = triggers?.hood ?? null;
  const roofRecord = triggers?.roof ?? null;
  const cycleUnscanned = isProcessedWithoutScanning(hoodRecord);
  const cycleDual =
    !cycleUnscanned && (hoodRecord?.details?.dualTone === true || roofRecord?.details?.dualTone === true);
  const roofSkipLabel = cycleUnscanned ? UNSCANNED_LABEL : SINGLE_TONE_ROOF_LABEL;
  const showCycle = Boolean(hoodRecord);
  const suiteId = suiteTraceId(hoodRecord) || suiteTraceId(roofRecord) || suiteTraceId(latest);
  const capture = latest?.image ?? null;
  const result = latest?.result ?? null;
  const triggerManual = useCallback(async () => {
    if (!token) return;
    setCapturing(true);
    setTriggerError('');
    try {
      const res = await fetch('/api/triggers/manual', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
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
        title: 'Capture now with the current TraceID and expected colour',
      },
    ],
    [capturing, triggerManual],
  );
  useHeaderActions(headerActions);

  const vin = text(trace?.traceId) || (trace?.live ? null : text(latest?.vin));
  const detectedType = latest ? inspectionType(latest) ?? text(result?.position) : text(result?.position);
  const typeName = detectedType ? typeLabel(detectedType) : null;
  const colourNotApplicable = detectedType?.toLowerCase() === 'false hood';
  const expectedColour = text(trace?.colour) || (trace?.live ? null : text(latest?.colour));
  const resultExpectedColour = text(latest?.colour) || expectedColour;
  const dualTone = Boolean(trace?.dualTone);
  const roofColour = text(trace?.roofColour);
  const vehicleModel = text(trace?.model);
  const bufferId = text(trace?.bufferId);

  const liveHid = trace === null || Boolean(trace.live && trace.scanner === 'hid');

  const clearScanBox = useCallback(() => {
    scanValueRef.current = '';
    setScanValue('');
  }, []);

  const submitScan = useCallback(
    (raw: string) => {
      if (!token || !liveHid) return;
      const codes = splitScans(raw, trace?.traceIdLength || 20);
      clearScanBox();
      if (!codes.length) return;
      scanQueue.current = scanQueue.current.then(async () => {
        setScanError('');
        for (const code of codes) {
          try {
            const res = await fetch('/api/traceid/scan', {
              method: 'POST',
              headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
              body: JSON.stringify({ code }),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || data.detail?.error || 'Scan rejected');
            applyTrace(data);
          } catch (err) {
            const message = err instanceof Error ? err.message : 'Scan rejected';
            if (isBufferFullScanError(message)) {
              setScanError('');
              showBufferFullPopup();
            } else {
              setScanError(message);
            }
          }
        }
        refreshTrace();
        holdScanFocus.current = true;
        scanRef.current?.focus();
      });
    },
    [token, liveHid, trace?.traceIdLength, clearScanBox, applyTrace, refreshTrace, showBufferFullPopup],
  );

  useEffect(() => {
    if (!trace) return;
    const rejectId = trace.scanRejectId;
    if (scanRejectSeen.current === null) {
      scanRejectSeen.current = rejectId;
      return;
    }
    if (rejectId <= scanRejectSeen.current) return;
    scanRejectSeen.current = rejectId;
    if (trace.scanRejectReason === 'buffer_full' || isBufferFullScanError(trace.scanRejectMessage)) {
      setScanError('');
      showBufferFullPopup();
    }
  }, [trace, showBufferFullPopup]);

  useEffect(() => {
    if (!bufferFullPopup) return;
    if (trace?.traceId && trace.bufferId) return;
    hideBufferFullPopup();
  }, [bufferFullPopup, trace?.traceId, trace?.bufferId, hideBufferFullPopup]);

  useEffect(() => {
    return () => {
      if (bufferFullTimer.current !== undefined) window.clearTimeout(bufferFullTimer.current);
      if (bufferFullTick.current !== undefined) window.clearInterval(bufferFullTick.current);
    };
  }, []);

  const clearTrace = useCallback(() => {
    if (!token || clearingTrace) return;
    setClearingTrace(true);
    setScanError('');
    clearScanBox();
    void fetch('/api/traceid/clear', {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not clear TraceID');
        applyTrace(data);
      })
      .catch((err) => {
        setScanError(err instanceof Error ? err.message : 'Could not clear TraceID');
      })
      .finally(() => {
        setClearingTrace(false);
        refreshTrace();
        holdScanFocus.current = true;
        scanRef.current?.focus();
      });
  }, [token, clearingTrace, clearScanBox, applyTrace, refreshTrace]);

  useEffect(() => {
    const shouldHold = () => {
      if (!holdScanFocus.current || !liveHid) return false;
      if (document.querySelector('.layout--menu-open, .settings-modal, .app-nav--open')) return false;
      const active = document.activeElement;
      if (active instanceof HTMLElement && active !== scanRef.current) {
        if (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA' || active.tagName === 'SELECT' || active.isContentEditable) {
          return false;
        }
      }
      return true;
    };

    const focusScan = () => {
      if (shouldHold()) scanRef.current?.focus();
    };

    const onPointerDown = (event: PointerEvent) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      if (target.closest('[data-trace-scan]')) {
        holdScanFocus.current = true;
        return;
      }
      if (target.closest('.app-top-header__menu-btn, .app-nav, .app-top-header, button, a, input, select, textarea')) {
        holdScanFocus.current = false;
      }
    };

    const onPointerUp = (event: PointerEvent) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) return;
      if (target.closest('.app-top-header__menu-btn, .app-nav')) return;
      if (target.closest('input, select, textarea')) return;
      // Buttons and empty Home area return to the scan box so the next barcode lands there.
      window.setTimeout(() => {
        if (document.querySelector('.layout--menu-open, .app-nav--open')) return;
        holdScanFocus.current = true;
        focusScan();
      }, 0);
    };

    focusScan();
    const timer = window.setInterval(focusScan, 400);
    window.addEventListener('pointerdown', onPointerDown, true);
    window.addEventListener('pointerup', onPointerUp, true);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('pointerdown', onPointerDown, true);
      window.removeEventListener('pointerup', onPointerUp, true);
    };
  }, [liveHid]);
  const processedWithoutScan = isProcessedWithoutScanning(latest);
  const singleToneRoofNa = isSingleToneRoofNotApplicable(latest);
  const hideRoofColour = isRoofWithoutColourCheck(latest);
  const skipVerdict = processedWithoutScan || singleToneRoofNa;
  const hideColourResults = colourNotApplicable;
  const hideActualColour = hideColourResults || hideRoofColour;
  const status =
    latest?.status === 'pass' || latest?.status === 'fail' || latest?.status === 'unscanned' ? latest.status : 'waiting';
  const showFinish = inspectionShowsFinish(latest);
  const masterBadge = hideColourResults || skipVerdict ? null : masterMatchBadge(result);
  const skippedLabel = processedWithoutScan
    ? UNSCANNED_LABEL
    : singleToneRoofNa
      ? SINGLE_TONE_ROOF_LABEL
      : colourNotApplicable
        ? 'Not applicable as of now'
        : null;
  const statusLabel = latest && skipVerdict ? inspectionStatusLabel(latest) : skippedLabel;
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
      {bufferFullPopup ? (
        <div className="home-buffer-popup" role="alertdialog" aria-modal="true" aria-labelledby="home-buffer-popup-title">
          <div className="home-buffer-popup__card">
            <h2 id="home-buffer-popup-title" className="home-buffer-popup__title">
              TraceID buffer is full
            </h2>
            <p className="home-buffer-popup__message">{BUFFER_FULL_MESSAGE}</p>
            <p className="home-buffer-popup__timer">Closing in {bufferFullSeconds}s</p>
            <button type="button" className="home-buffer-popup__close" onClick={hideBufferFullPopup}>
              Close
            </button>
          </div>
        </div>
      ) : null}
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
            {showCycle ? (
              <div className="home-captured-stack">
                <figure className="home-frame">
                  <figcaption className="home-frame__header">
                    <h2 className="panel-title">Hood</h2>
                    <span className="home-frame__meta">
                      {hoodRecord
                        ? [new Date(hoodRecord.triggeredAt).toLocaleTimeString(), sourceLabel(hoodRecord.source)]
                            .filter(Boolean)
                            .join(' · ')
                        : null}
                    </span>
                  </figcaption>
                  <CapturedView
                    record={hoodRecord}
                    token={token}
                    error={triggerError}
                    hideResults={isProcessedWithoutScanning(hoodRecord)}
                  />
                </figure>
                {cycleDual ? (
                  <figure className="home-frame">
                    <figcaption className="home-frame__header">
                      <h2 className="panel-title">Roof</h2>
                      <span className="home-frame__meta">
                        {roofRecord
                          ? [new Date(roofRecord.triggeredAt).toLocaleTimeString(), sourceLabel(roofRecord.source)]
                              .filter(Boolean)
                              .join(' · ')
                          : 'Waiting'}
                      </span>
                    </figcaption>
                    {roofRecord ? (
                      <CapturedView record={roofRecord} token={token} error="" hideResults={false} />
                    ) : (
                      <div className="home-frame__view home-frame__view--na">
                        <span className="home-frame__message">Waiting for roof</span>
                      </div>
                    )}
                  </figure>
                ) : (
                  <NaCapture label="Roof" message={cycleUnscanned ? UNSCANNED_LABEL : 'NA'} />
                )}
              </div>
            ) : (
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
                <CapturedView record={latest} token={token} error={triggerError} hideResults={hideColourResults || skipVerdict || hideRoofColour} />
              </figure>
            )}
          </div>
        </section>

        <aside className="home-side">
          <section className="glass-panel home-vin">
            <div className="home-vin__header">
              <h2 className="panel-title">Current TraceID</h2>
              {trace?.live ? (
                <button
                  type="button"
                  className="home-vin__clear"
                  onClick={clearTrace}
                  disabled={clearingTrace || (!vin && !bufferId)}
                >
                  {clearingTrace ? 'Clearing…' : 'Clear TraceID'}
                </button>
              ) : null}
            </div>
            {liveHid ? (
              <input
                ref={scanRef}
                data-trace-scan="true"
                className="home-vin__scan"
                value={scanValue}
                placeholder={vin ? 'Scan next TraceID into buffer' : 'Scan TraceID barcode'}
                autoComplete="off"
                spellCheck={false}
                onChange={(event) => {
                  const next = event.target.value;
                  scanValueRef.current = next;
                  setScanValue(next);
                  const now = performance.now();
                  lastScanKey.current = now;
                  if (scanIdle.current !== undefined) window.clearTimeout(scanIdle.current);
                  scanIdle.current = window.setTimeout(() => {
                    if (performance.now() - lastScanKey.current >= IDLE_SUBMIT_MS - 5) {
                      submitScan(scanValueRef.current);
                    }
                  }, IDLE_SUBMIT_MS);
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === 'Tab') {
                    event.preventDefault();
                    if (scanIdle.current !== undefined) window.clearTimeout(scanIdle.current);
                    submitScan(scanValueRef.current);
                  }
                }}
              />
            ) : null}
            <span className={`home-vin__number${vin ? '' : ' home-vin__number--empty'}`}>
              {vin || (trace?.inactive ? 'TraceID inactive' : trace?.live ? 'Waiting for TraceID scan' : 'Waiting for TraceID')}
            </span>
            {trace?.live ? (
              <div className={`home-vin__buffer${bufferId ? '' : ' home-vin__buffer--empty'}`}>
                <span className="home-vin__buffer-label">Next after this cycle</span>
                <span className="home-vin__buffer-icon" aria-hidden="true">
                  &gt;&gt;
                </span>
                <span className="home-vin__buffer-id">
                  {bufferId || 'Waiting for next TraceID'}
                </span>
              </div>
            ) : null}
            <div className="home-vin__details">
              <DetailRow label="Expected colour" value={expectedColour} />
              {vin ? <DetailRow label="Model" value={vehicleModel || trace?.modelError || null} /> : null}
              {vin ? (
                <DetailRow
                  label="Tone"
                  value={dualTone ? `Dual tone · ${roofColour || 'rooftop'}` : 'Single tone'}
                />
              ) : null}
              {trace?.error ? <DetailRow label="TraceID" value={trace.error} /> : null}
              {scanError ? <DetailRow label="Scan" value={scanError} /> : null}
            </div>
          </section>

          <PlcPanel status={plc} token={token} />
          <ResetPointsCard status={plc} />

          <section className="glass-panel home-results">
            <div className="home-results__head">
              <h2 className="panel-title">Results</h2>
              {showCycle || latest ? (
                <span className="home-results__trace" title={suiteId || undefined}>
                  TraceID {suiteId || (cycleUnscanned || isProcessedWithoutScanning(latest) ? 'No TraceID' : '—')}
                </span>
              ) : null}
            </div>
            {showCycle ? (
              <div className="home-cycle home-cycle--dual">
                <PositionResults title="Hood" record={hoodRecord} />
                {cycleDual ? (
                  roofRecord ? (
                    <PositionResults title="Roof" record={roofRecord} />
                  ) : (
                    <RoofNaResults label="Waiting" />
                  )
                ) : (
                  <RoofNaResults label={roofSkipLabel} />
                )}
              </div>
            ) : (
              <div className="home-results__tiles">
                <ResultTile label="Expected colour" value={colourNotApplicable ? null : resultExpectedColour} />
                <ResultTile
                  label="Actual Colour"
                  value={hideActualColour ? (hideRoofColour ? null : skippedLabel) : colourValue}
                  sub={hideActualColour || skipVerdict ? null : colourSub}
                  swatch={hideActualColour ? null : (result?.swatch ?? null)}
                  note={hideColourResults}
                  badge={hideRoofColour ? null : masterBadge}
                />
                <ResultTile
                  label="Status"
                  value={statusLabel ?? STATUS_LABEL[status]}
                  sub={!hideColourResults && !skipVerdict && status === 'fail' ? result?.reason || null : null}
                  note={hideColourResults || skipVerdict}
                  tone={hideColourResults || skipVerdict || status === 'unscanned' ? undefined : status}
                  status
                />
                <ResultTile label="Position" value={typeName} />
              </div>
            )}
          </section>

          <section className="glass-panel home-summary">
            <h2 className="panel-title">Today's Summary</h2>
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
