import { FormEvent, useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';

interface ModelSettleEntry {
  useDefault: boolean;
  settleSeconds: number;
}

interface LightSettings {
  enabled: boolean;
  port: string;
  addr: number;
  nch: number;
  levels: number[];
  settleSeconds: number;
  modelSettle: Record<string, ModelSettleEntry>;
  modelNames: string[];
  connected?: boolean;
  on?: boolean;
  message?: string;
}

/** Station defaults: pulse on trigger → TX ack → 2 s settle → capture → OFF. */
const DEFAULTS: LightSettings = {
  enabled: true,
  port: 'COM3',
  addr: 1,
  nch: 4,
  levels: [0, 255, 0, 0], // CH2 White full; Blue/Red/Green off
  settleSeconds: 2,
  modelSettle: {},
  modelNames: [],
};

const CHANNELS = [
  { label: 'Blue', ch: 'CH1' },
  { label: 'White', ch: 'CH2' },
  { label: 'Red', ch: 'CH3' },
  { label: 'Green', ch: 'CH4' },
];

function parseLight(data: unknown): LightSettings {
  const value = (data && typeof data === 'object' ? data : {}) as Partial<LightSettings>;
  const levels = Array.isArray(value.levels)
    ? value.levels.map((v) => Math.max(0, Math.min(255, Number(v) || 0)))
    : [...DEFAULTS.levels];
  while (levels.length < 4) levels.push(0);
  const settleSeconds = Math.max(0, Math.min(10, Number(value.settleSeconds ?? DEFAULTS.settleSeconds) || 0));
  const modelNames = Array.isArray(value.modelNames) ? value.modelNames.map((n) => String(n)) : [];
  const rawModels = (value.modelSettle && typeof value.modelSettle === 'object' ? value.modelSettle : {}) as Record<
    string,
    Partial<ModelSettleEntry>
  >;
  const modelSettle: Record<string, ModelSettleEntry> = {};
  for (const name of modelNames) {
    const entry = rawModels[name];
    modelSettle[name] = {
      useDefault: entry?.useDefault !== false,
      settleSeconds: Math.max(0, Math.min(10, Number(entry?.settleSeconds ?? settleSeconds) || 0)),
    };
  }
  return {
    enabled: value.enabled !== false,
    port: String(value.port ?? DEFAULTS.port).trim() || DEFAULTS.port,
    addr: Math.max(0, Math.min(15, Number(value.addr ?? DEFAULTS.addr) || 0)),
    nch: Number(value.nch) <= 2 ? 2 : 4,
    levels: levels.slice(0, 4),
    settleSeconds,
    modelSettle,
    modelNames,
    connected: Boolean(value.connected),
    on: Boolean(value.on),
    message: typeof value.message === 'string' ? value.message : '',
  };
}

export function LightSettingsCard() {
  const { token } = useAuth();
  const [settings, setSettings] = useState<LightSettings>(DEFAULTS);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<LightSettings>(DEFAULTS);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const res = await fetch('/api/settings/light', { headers: { Authorization: `Bearer ${token}` } });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not load light settings');
      setSettings(parseLight(data));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load light settings');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  async function openEditor() {
    setError('');
    let current = settings;
    if (token) {
      try {
        const res = await fetch('/api/settings/light', { headers: { Authorization: `Bearer ${token}` } });
        if (res.ok) {
          current = parseLight(await res.json());
          setSettings(current);
        }
      } catch {
        // use cached settings
      }
    }
    setDraft({
      ...current,
      port: current.port || DEFAULTS.port,
      settleSeconds: current.settleSeconds > 0 ? current.settleSeconds : 2,
      levels: current.levels.some((v) => v > 0) ? current.levels : [...DEFAULTS.levels],
    });
    setOpen(true);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!token) return;
    setSaving(true);
    setError('');
    try {
      const res = await fetch('/api/settings/light', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          enabled: draft.enabled,
          port: draft.port.trim() || DEFAULTS.port,
          addr: draft.addr,
          nch: draft.nch,
          levels: draft.levels,
          settleSeconds: draft.settleSeconds,
          modelSettle: draft.modelSettle,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not save light settings');
      setSettings(parseLight(data));
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save light settings');
    } finally {
      setSaving(false);
    }
  }

  const summary = settings.enabled
    ? `Pulse · ${settings.port} · ${settings.settleSeconds}s settle · then OFF`
    : `Always on · ${settings.port}`;

  return (
    <section className="settings-panel">
      <h2 className="settings-panel__title">Light</h2>
      <button type="button" className="settings-row" onClick={openEditor} disabled={!token || loading}>
        <div className="settings-row__main">
          <span className="settings-row__label">Inspection lamp</span>
          <span className="settings-row__hint">
            {settings.enabled ? 'Trigger → ON → settle → capture → OFF' : 'Lamp stays on between captures'}
          </span>
        </div>
        <div className="settings-row__value">
          <span className="settings-row__connection">{loading ? 'Loading…' : summary}</span>
        </div>
      </button>

      {open
        ? createPortal(
            <>
              <div className="settings-modal-backdrop" onClick={() => !saving && setOpen(false)} aria-hidden="true" />
              <form
                className="settings-modal settings-modal--light"
                role="dialog"
                aria-modal="true"
                aria-labelledby="light-settings-title"
                onSubmit={save}
              >
                <div className="settings-modal__header">
                  <h2 id="light-settings-title">Inspection light</h2>
                  <button
                    type="button"
                    className="settings-modal__close"
                    aria-label="Close"
                    disabled={saving}
                    onClick={() => setOpen(false)}
                  >
                    ×
                  </button>
                </div>

                <div className="settings-modal__body light-modal__body">
                  <ol className="light-modal__steps">
                    {draft.enabled ? (
                      <>
                        <li>Trigger arrives (PLC or manual)</li>
                        <li>Send light ON — successful TX is the start acknowledgement</li>
                        <li>Wait settle time (light delay only)</li>
                        <li>Capture the camera frame</li>
                        <li>Send light OFF immediately</li>
                      </>
                    ) : (
                      <>
                        <li>Lamp stays at the levels below</li>
                        <li>Captures use that light and do not turn it off</li>
                      </>
                    )}
                  </ol>

                  <label className="light-modal__toggle">
                    <input
                      type="checkbox"
                      checked={draft.enabled}
                      onChange={(e) => setDraft((d) => ({ ...d, enabled: e.target.checked }))}
                    />
                    <span>
                      <strong>Enable pulse on capture</strong>
                      <small>
                        {draft.enabled
                          ? 'Lamp turns on for each capture, then off'
                          : 'Unchecked — lamp stays on'}
                      </small>
                    </span>
                  </label>

                  <div className="light-modal__grid">
                    <label className="settings-field light-modal__field">
                      Serial port
                      <input
                        className="settings-input"
                        value={draft.port}
                        onChange={(e) => setDraft((d) => ({ ...d, port: e.target.value }))}
                        placeholder="COM3"
                        autoComplete="off"
                      />
                    </label>
                    <label className="settings-field light-modal__field">
                      Address (0–15)
                      <input
                        className="settings-input"
                        type="number"
                        min={0}
                        max={15}
                        value={draft.addr}
                        onChange={(e) => setDraft((d) => ({ ...d, addr: Number(e.target.value) }))}
                      />
                    </label>
                    <label className="settings-field light-modal__field">
                      Channels
                      <select
                        className="settings-input"
                        value={draft.nch}
                        onChange={(e) => setDraft((d) => ({ ...d, nch: Number(e.target.value) <= 2 ? 2 : 4 }))}
                      >
                        <option value={2}>2 channel</option>
                        <option value={4}>4 channel</option>
                      </select>
                    </label>
                    <label className="settings-field light-modal__field">
                      Settle after ON (seconds)
                      <input
                        className="settings-input"
                        type="number"
                        min={0}
                        max={10}
                        step={0.1}
                        value={draft.settleSeconds}
                        onChange={(e) => setDraft((d) => ({ ...d, settleSeconds: Number(e.target.value) }))}
                      />
                    </label>
                  </div>

                  <div className="light-modal__levels">
                    <div className="settings-field">Channel brightness (0–255)</div>
                    <div className="light-modal__levels-row">
                      {CHANNELS.slice(0, draft.nch).map((channel, index) => (
                        <label key={channel.ch} className="light-modal__level">
                          <span>
                            {channel.label} <em>{channel.ch}</em>
                          </span>
                          <input
                            className="settings-input"
                            type="number"
                            min={0}
                            max={255}
                            value={draft.levels[index] ?? 0}
                            onChange={(e) =>
                              setDraft((d) => {
                                const levels = [...d.levels];
                                levels[index] = Math.max(0, Math.min(255, Number(e.target.value) || 0));
                                return { ...d, levels };
                              })
                            }
                          />
                        </label>
                      ))}
                    </div>
                    <p className="settings-modal__help">
                      Default: White (CH2) at 255. Same Modbus map as the Light folder tool.
                    </p>
                  </div>

                  <div className="light-modal__levels">
                    <div className="settings-field">Model-wise settle after ON (seconds)</div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 6 }}>
                      {draft.modelNames.map((modelName) => {
                        const entry = draft.modelSettle[modelName] ?? {
                          useDefault: true,
                          settleSeconds: draft.settleSeconds,
                        };
                        return (
                          <div
                            key={modelName}
                            style={{
                              display: 'grid',
                              gridTemplateColumns: '100px 1fr 90px',
                              alignItems: 'center',
                              gap: 10,
                            }}
                          >
                            <strong style={{ fontSize: 13, color: '#1a1a1a' }}>{modelName}</strong>
                            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#374151', cursor: 'pointer' }}>
                              <input
                                type="checkbox"
                                checked={entry.useDefault}
                                onChange={(e) => {
                                  const checked = e.target.checked;
                                  setDraft((d) => ({
                                    ...d,
                                    modelSettle: {
                                      ...d.modelSettle,
                                      [modelName]: {
                                        useDefault: checked,
                                        settleSeconds: checked ? d.settleSeconds : entry.settleSeconds,
                                      },
                                    },
                                  }));
                                }}
                              />
                              <span>Follow default ({draft.settleSeconds}s)</span>
                            </label>
                            <input
                              className="settings-input"
                              type="number"
                              min={0}
                              max={10}
                              step={0.1}
                              disabled={entry.useDefault}
                              value={entry.useDefault ? draft.settleSeconds : entry.settleSeconds}
                              onChange={(e) => {
                                const val = Math.max(0, Math.min(10, Number(e.target.value) || 0));
                                setDraft((d) => ({
                                  ...d,
                                  modelSettle: {
                                    ...d.modelSettle,
                                    [modelName]: { useDefault: false, settleSeconds: val },
                                  },
                                }));
                              }}
                            />
                          </div>
                        );
                      })}
                    </div>
                    <p className="settings-modal__help">
                      Uncheck &ldquo;Follow default&rdquo; to set a custom light settle delay for a specific model.
                    </p>
                  </div>

                  {error ? (
                    <p className="settings-modal__error" role="alert">
                      {error}
                    </p>
                  ) : null}
                </div>

                <div className="settings-modal__actions">
                  <button type="button" className="settings-btn settings-btn--ghost" onClick={() => setOpen(false)} disabled={saving}>
                    Cancel
                  </button>
                  <button type="submit" className="settings-btn settings-btn--primary" disabled={saving}>
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                </div>
              </form>
            </>,
            document.body,
          )
        : null}
    </section>
  );
}
