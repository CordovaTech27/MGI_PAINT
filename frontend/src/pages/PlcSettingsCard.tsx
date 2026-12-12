import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';
import {
  DEFAULT_PLC_SETTINGS,
  PlcSettings,
  PlcStatus,
  TRIGGER_POINTS,
  TriggerPointName,
  formatRange,
  parsePlcSettings,
  parsePlcStatus,
  pointRange,
  validatePlcSettings,
} from '../utils/plc';

const STATUS_POLL_MS = 1000;
const CALIBRATION_POLL_MS = 200;

function errorMessage(data: { error?: string; detail?: { error?: string } }, fallback: string): string {
  return data.error || data.detail?.error || fallback;
}

function usePlcStatus(token: string | null, intervalMs: number): PlcStatus | null {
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
    const timer = window.setInterval(() => void poll(), intervalMs);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [token, intervalMs]);
  return status;
}

function numberOrNull(text: string): number | null {
  if (text.trim() === '') return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

function CalibrationModal({
  token,
  status,
  initial,
  onClose,
  onSave,
}: {
  token: string;
  status: PlcStatus | null;
  initial: PlcSettings;
  onClose: () => void;
  onSave: (changes: Pick<PlcSettings, 'points' | 'stableSamples'>) => Promise<string | null>;
}) {
  const [draft, setDraft] = useState<PlcSettings>(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [streamKey, setStreamKey] = useState(0);
  const live = status?.connected ? status.average ?? status.value : null;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  function setPoint(name: TriggerPointName, patch: Partial<PlcSettings['points'][TriggerPointName]>) {
    setDraft((current) => ({
      ...current,
      points: { ...current.points, [name]: { ...current.points[name], ...patch } },
    }));
  }

  function teach(name: TriggerPointName) {
    if (live === null) return;
    setPoint(name, { setpoint: Math.round(live * 100) / 100 });
  }

  async function save() {
    const validationError = validatePlcSettings(draft);
    if (validationError) {
      setError(validationError);
      return;
    }
    setSaving(true);
    setError('');
    const saveError = await onSave({ points: draft.points, stableSamples: draft.stableSamples });
    setSaving(false);
    if (saveError) setError(saveError);
    else onClose();
  }

  return createPortal(
    <>
      <div className="settings-modal-backdrop" onClick={onClose} aria-hidden="true" />
      <div className="settings-modal plc-calibration" role="dialog" aria-modal="true" aria-labelledby="plc-calibration-title">
        <div className="settings-modal__header">
          <h2 id="plc-calibration-title">Sensor calibration</h2>
          <div className="plc-calibration__teach">
            {TRIGGER_POINTS.map(({ name, label }) => (
              <button
                key={name}
                type="button"
                className="settings-btn settings-btn--primary"
                disabled={live === null}
                onClick={() => teach(name)}
                title={`Use the current sensor value (${live ?? '—'}) as the ${label.toLowerCase()} trigger point`}
              >
                {label} trigger
              </button>
            ))}
          </div>
          <button type="button" className="settings-modal__close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>

        <div className="settings-modal__body plc-calibration__body">
          <div className="plc-calibration__view">
            <img
              key={streamKey}
              src={`/api/camera/stream?token=${encodeURIComponent(token)}&n=${streamKey}`}
              alt="Live camera feed"
              className="plc-calibration__image"
              onError={() => window.setTimeout(() => setStreamKey((value) => value + 1), 2000)}
            />
            <div className="plc-calibration__reading">
              <span className="plc-calibration__reading-label">Sensor</span>
              <span className="plc-calibration__reading-value">{live ?? '—'}</span>
              <span className="plc-calibration__reading-meta">
                {status?.connected ? `${status.tag} · ${status.rateHz} Hz` : status?.message || 'PLC not connected'}
              </span>
            </div>
          </div>

          <div className="plc-calibration__points">
            {TRIGGER_POINTS.map(({ name, label }) => {
              const value = draft.points[name];
              const range = pointRange(value);
              const inside = live !== null && range !== null && live >= range[0] && live <= range[1];
              return (
                <div key={name} className="settings-group plc-point">
                  <h3 className="settings-group__title">
                    {label} trigger
                    <span className={`plc-point__live${inside ? ' plc-point__live--in' : ''}`}>
                      {range === null ? 'Not set' : inside ? 'In range' : 'Out of range'}
                    </span>
                  </h3>
                  <label className="plc-point__field">
                    <span>Setpoint</span>
                    <input
                      type="number"
                      className="settings-input"
                      value={value.setpoint ?? ''}
                      placeholder={`Press ${label} trigger`}
                      onChange={(event) => setPoint(name, { setpoint: numberOrNull(event.target.value) })}
                    />
                  </label>
                  <label className="plc-point__field">
                    <span>Tolerance −</span>
                    <input
                      type="number"
                      min={0}
                      className="settings-input"
                      value={value.tolMinus}
                      onChange={(event) => setPoint(name, { tolMinus: Math.abs(Number(event.target.value) || 0) })}
                    />
                  </label>
                  <label className="plc-point__field">
                    <span>Tolerance +</span>
                    <input
                      type="number"
                      min={0}
                      className="settings-input"
                      value={value.tolPlus}
                      onChange={(event) => setPoint(name, { tolPlus: Math.abs(Number(event.target.value) || 0) })}
                    />
                  </label>
                  <span className="plc-point__range">Range {formatRange(value)}</span>
                </div>
              );
            })}
            <div className="settings-group plc-point">
              <h3 className="settings-group__title">Trigger filter</h3>
              <label className="plc-point__field">
                <span>Samples in range</span>
                <input
                  type="number"
                  min={1}
                  max={1000}
                  step={1}
                  className="settings-input"
                  value={draft.stableSamples}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, stableSamples: Math.round(Number(event.target.value) || 1) }))
                  }
                />
              </label>
              <p className="settings-camera__hint">
                A trigger fires after this many samples in a row inside the range (about{' '}
                {Math.round(draft.stableSamples * 20)} ms). One sample outside starts the count again.
              </p>
            </div>
          </div>
          {error ? (
            <p className="settings-modal__error" role="alert">
              {error}
            </p>
          ) : null}
        </div>

        <div className="settings-modal__actions">
          <button type="button" className="settings-btn settings-btn--ghost" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="settings-btn settings-btn--primary" onClick={() => void save()} disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>
    </>,
    document.body,
  );
}

export function PlcSettingsCard() {
  const { token } = useAuth();
  const [settings, setSettings] = useState<PlcSettings>(DEFAULT_PLC_SETTINGS);
  const [ip, setIp] = useState('');
  const [tag, setTag] = useState(DEFAULT_PLC_SETTINGS.tag);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [calibrating, setCalibrating] = useState(false);
  const status = usePlcStatus(token, calibrating ? CALIBRATION_POLL_MS : STATUS_POLL_MS);

  useEffect(() => {
    if (!token) return;
    void (async () => {
      try {
        const res = await fetch('/api/settings/plc', { headers: { Authorization: `Bearer ${token}` } });
        if (!res.ok) throw new Error('Failed to load PLC settings');
        const parsed = parsePlcSettings(await res.json());
        setSettings(parsed);
        setIp(parsed.ip);
        setTag(parsed.tag);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load PLC settings');
      } finally {
        setLoading(false);
      }
    })();
  }, [token]);

  /** Saves only the given fields; the backend keeps the rest as stored. */
  const save = useCallback(
    async (changes: Partial<PlcSettings>): Promise<string | null> => {
      if (!token) return 'Not signed in';
      const validationError = validatePlcSettings({ ...DEFAULT_PLC_SETTINGS, ...changes });
      if (validationError) return validationError;
      try {
        const res = await fetch('/api/settings/plc', {
          method: 'PUT',
          headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
          body: JSON.stringify(changes),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(errorMessage(data, 'Failed to save PLC settings'));
        const parsed = parsePlcSettings(data);
        setSettings(parsed);
        setIp(parsed.ip);
        setTag(parsed.tag);
        return null;
      } catch (err) {
        return err instanceof Error ? err.message : 'Failed to save PLC settings';
      }
    },
    [token],
  );

  async function saveConnection() {
    const next = { ip: ip.trim(), tag: tag.trim() };
    if (next.ip === settings.ip && next.tag === settings.tag) return;
    setError((await save(next)) ?? '');
  }

  const state = status?.connected ? 'online' : status?.ip ? 'error' : 'offline';

  return (
    <section className="settings-panel plc-card">
      <h2 className="settings-panel__title">PLC</h2>
      <div className="settings-camera-device">
        <span className={`settings-camera-device__state settings-camera-device__state--${state}`}>
          {status?.connected ? 'Connected' : 'Not connected'}
        </span>
        <div className="settings-camera-device__main">
          <span className="settings-camera-device__name">Allen-Bradley Logix · SICK DT35</span>
          <span className="settings-camera-device__meta">
            {status?.connected
              ? `${status.tag} = ${status.value ?? '—'} · ${status.rateHz} Hz`
              : status?.message || 'Backend not reachable'}
          </span>
        </div>
        <button
          type="button"
          className="settings-btn settings-btn--primary"
          disabled={loading}
          onClick={() => setCalibrating(true)}
        >
          Sensor calibration
        </button>
      </div>

      <div className="plc-card__fields">
        <label className="settings-path">
          <span className="settings-path__label">PLC IP address</span>
          <input
            type="text"
            className="settings-input"
            value={ip}
            placeholder="192.168.1.50"
            disabled={loading}
            spellCheck={false}
            onChange={(event) => setIp(event.target.value)}
            onBlur={() => void saveConnection()}
            onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
          />
        </label>
        <label className="settings-path">
          <span className="settings-path__label">Sensor tag</span>
          <input
            type="text"
            className="settings-input"
            value={tag}
            disabled={loading}
            spellCheck={false}
            onChange={(event) => setTag(event.target.value)}
            onBlur={() => void saveConnection()}
            onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
          />
        </label>
        <div className="plc-card__summary">
          {TRIGGER_POINTS.map(({ name, label }) => (
            <span key={name}>
              <strong>{label}</strong> {formatRange(settings.points[name])}
            </span>
          ))}
          <span>
            <strong>Samples in range</strong> {settings.stableSamples}
          </span>
        </div>
      </div>
      {error ? (
        <p className="settings-modal__error" role="alert">
          {error}
        </p>
      ) : null}

      {calibrating && token ? (
        <CalibrationModal
          token={token}
          status={status}
          initial={settings}
          onClose={() => setCalibrating(false)}
          onSave={save}
        />
      ) : null}
    </section>
  );
}
