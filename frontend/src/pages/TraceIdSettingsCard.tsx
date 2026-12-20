import { FormEvent, useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';

const BAUD_RATES = [9600, 19200, 38400, 57600, 115200];

interface TraceIdSettings {
  source: 'simulator' | 'live' | 'inactive';
  scanner: 'hid' | 'com';
  comPort: string;
  baudRate: number;
}

function parseSettings(data: Record<string, unknown>): TraceIdSettings {
  return {
    source: data.source === 'live' || data.source === 'inactive' ? data.source : 'simulator',
    scanner: data.scanner === 'com' ? 'com' : 'hid',
    comPort: typeof data.comPort === 'string' ? data.comPort : '',
    baudRate: typeof data.baudRate === 'number' ? data.baudRate : 9600,
  };
}

export function TraceIdSettingsCard() {
  const { token, user } = useAuth();
  const canEdit = user?.role === 'admin';
  const [settings, setSettings] = useState<TraceIdSettings | null>(null);
  const [draft, setDraft] = useState<TraceIdSettings | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [ports, setPorts] = useState<string[]>([]);
  const [serialNote, setSerialNote] = useState('');

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const res = await fetch('/api/settings/traceid', { headers: { Authorization: `Bearer ${token}` } });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not load TraceID settings');
      setSettings(parseSettings(data));
      const serial = data.serial && typeof data.serial === 'object' ? data.serial : {};
      setSerialNote(
        serial.isOpen
          ? `COM scanner open on ${serial.port}`
          : data.source === 'live' && data.scanner === 'com'
            ? 'COM scanner is not open'
            : '',
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load TraceID settings');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  async function loadPorts() {
    if (!token) return;
    try {
      const res = await fetch('/api/traceid/ports', { headers: { Authorization: `Bearer ${token}` } });
      const data = await res.json();
      if (res.ok && Array.isArray(data.ports)) setPorts(data.ports.filter((item: unknown) => typeof item === 'string'));
    } catch {
      setPorts([]);
    }
  }

  async function openEditor() {
    setError('');
    await load();
    await loadPorts();
    setDraft(settings);
    setOpen(true);
  }

  useEffect(() => {
    if (open && settings && !draft) setDraft(settings);
  }, [open, settings, draft]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!token || !draft || !canEdit) return;
    setSaving(true);
    setError('');
    try {
      const res = await fetch('/api/settings/traceid', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(draft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not save TraceID settings');
      setSettings(parseSettings(data));
      setOpen(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save TraceID settings');
    } finally {
      setSaving(false);
    }
  }

  const summary = settings
    ? settings.source === 'live'
      ? `Active · ${settings.scanner === 'com' ? `COM ${settings.comPort || '—'}` : 'USB scanner'}`
      : settings.source === 'inactive'
        ? 'Inactive'
        : 'Simulator'
    : loading
      ? 'Loading…'
      : 'TraceID settings';

  return (
    <section className="settings-panel">
      <h2 className="settings-panel__title">TraceID</h2>
      <button type="button" className="settings-row" onClick={() => void openEditor()} disabled={!token || loading}>
        <div className="settings-row__main">
          <span className="settings-row__label">Vehicle TraceID</span>
          <span className="settings-row__hint">Active, inactive, or simulator</span>
        </div>
        <div className="settings-row__value">
          <span className="settings-row__connection">{summary}</span>
        </div>
      </button>

      {open && draft
        ? createPortal(
            <>
              <div
                className="settings-modal-backdrop"
                onClick={() => {
                  if (saving) return;
                  setOpen(false);
                }}
                aria-hidden="true"
              />
              <form className="settings-modal" role="dialog" aria-modal="true" aria-labelledby="traceid-settings-title" onSubmit={save}>
                <div className="settings-modal__header">
                  <h2 id="traceid-settings-title">TraceID</h2>
                  <button type="button" className="settings-modal__close" aria-label="Close" disabled={saving} onClick={() => setOpen(false)}>
                    ×
                  </button>
                </div>
                <div className="settings-modal__body" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {serialNote ? <p className="settings-modal__help">{serialNote}</p> : null}
                  <label className="settings-field" htmlFor="traceid-source">
                    Source
                  </label>
                  <select
                    id="traceid-source"
                    className="settings-input"
                    value={draft.source}
                    disabled={!canEdit || saving}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        source:
                          event.target.value === 'live' ? 'live' : event.target.value === 'inactive' ? 'inactive' : 'simulator',
                      })
                    }
                  >
                    <option value="live">Active</option>
                    <option value="inactive">Inactive</option>
                    <option value="simulator">Simulator</option>
                  </select>
                  {draft.source === 'inactive' ? (
                    <p className="settings-modal__help">
                      TraceID scanning is off. PLC captures continue and are stored as crossed without scanning.
                    </p>
                  ) : draft.source === 'live' ? (
                    <>
                      <label className="settings-field" htmlFor="traceid-scanner">
                        Barcode scanner
                      </label>
                      <select
                        id="traceid-scanner"
                        className="settings-input"
                        value={draft.scanner}
                        disabled={!canEdit || saving}
                        onChange={(event) => setDraft({ ...draft, scanner: event.target.value === 'com' ? 'com' : 'hid' })}
                      >
                        <option value="hid">USB scanner — keyboard (HID) mode</option>
                        <option value="com">COM serial / USB scanner in CDC mode</option>
                      </select>
                      <p className="settings-modal__help">
                        {draft.scanner === 'hid'
                          ? 'Same USB keyboard scan as MG-VIN: plug the scanner into this PC. Home keeps the TraceID box focused so the scan lands there. Enter or a short pause submits the barcode.'
                          : 'Built-in COM reader, same as MG-VIN CDC scanners. Close any other app using that COM port first.'}
                      </p>
                      {draft.scanner === 'com' ? (
                        <>
                          <label className="settings-field" htmlFor="traceid-com">
                            COM port
                          </label>
                          <div style={{ display: 'flex', gap: 8 }}>
                            <select
                              id="traceid-com"
                              className="settings-input"
                              value={draft.comPort}
                              disabled={!canEdit || saving}
                              onChange={(event) => setDraft({ ...draft, comPort: event.target.value })}
                            >
                              <option value="">Select a COM port</option>
                              {draft.comPort && !ports.includes(draft.comPort) ? (
                                <option value={draft.comPort}>{draft.comPort}</option>
                              ) : null}
                              {ports.map((port) => (
                                <option key={port} value={port}>
                                  {port}
                                </option>
                              ))}
                            </select>
                            <button type="button" className="settings-btn settings-btn--ghost" onClick={() => void loadPorts()}>
                              Refresh
                            </button>
                          </div>
                          <label className="settings-field" htmlFor="traceid-baud">
                            Baud rate
                          </label>
                          <select
                            id="traceid-baud"
                            className="settings-input"
                            value={draft.baudRate}
                            disabled={!canEdit || saving}
                            onChange={(event) => setDraft({ ...draft, baudRate: Number(event.target.value) || 9600 })}
                          >
                            {BAUD_RATES.map((baud) => (
                              <option key={baud} value={baud}>
                                {baud}
                              </option>
                            ))}
                          </select>
                        </>
                      ) : null}
                    </>
                  ) : (
                    <p className="settings-modal__help">
                      Simulator walks the Reference colour table. Add TraceID colours there before running captures.
                    </p>
                  )}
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
                  <button type="submit" className="settings-btn settings-btn--primary" disabled={saving || !canEdit}>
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
