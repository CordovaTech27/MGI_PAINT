import { FormEvent, useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';

interface MesMapping {
  vin: string;
  colour: string;
  traceId: string;
  vsn: string;
}

interface MesSettings {
  source: 'simulator' | 'live';
  host: string;
  port: number;
  mapping: MesMapping;
  sampleXml: string;
}

interface MesPath {
  path: string;
  name: string;
  value: string;
}

const DEFAULT_MAPPING: MesMapping = {
  vin: 'PaintDetection.VIN',
  colour: 'PaintDetection.Color',
  traceId: 'PaintDetection.TraceID',
  vsn: 'PaintDetection.VSN',
};

const MAPPING_FIELDS: { key: keyof MesMapping; label: string }[] = [
  { key: 'vin', label: 'VIN' },
  { key: 'colour', label: 'Colour' },
  { key: 'traceId', label: 'Trace ID' },
  { key: 'vsn', label: 'VSN' },
];

function parseMes(data: Record<string, unknown>): MesSettings {
  const mapping = data.mapping && typeof data.mapping === 'object' ? (data.mapping as Record<string, unknown>) : {};
  return {
    source: data.source === 'live' ? 'live' : 'simulator',
    host: typeof data.host === 'string' && data.host ? data.host : '0.0.0.0',
    port: typeof data.port === 'number' ? data.port : 8765,
    mapping: {
      vin: typeof mapping.vin === 'string' ? mapping.vin : DEFAULT_MAPPING.vin,
      colour: typeof mapping.colour === 'string' ? mapping.colour : DEFAULT_MAPPING.colour,
      traceId: typeof mapping.traceId === 'string' ? mapping.traceId : DEFAULT_MAPPING.traceId,
      vsn: typeof mapping.vsn === 'string' ? mapping.vsn : DEFAULT_MAPPING.vsn,
    },
    sampleXml: typeof data.sampleXml === 'string' ? data.sampleXml : '',
  };
}

export function MesSettingsCard() {
  const { token, user } = useAuth();
  const canEdit = user?.role === 'admin';
  const [settings, setSettings] = useState<MesSettings | null>(null);
  const [draft, setDraft] = useState<MesSettings | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState('');
  const [listening, setListening] = useState('');
  const [mappingOpen, setMappingOpen] = useState(false);
  const [mappingDraft, setMappingDraft] = useState<MesMapping | null>(null);
  const [mappingError, setMappingError] = useState('');
  const [samplePaths, setSamplePaths] = useState<MesPath[]>([]);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const res = await fetch('/api/settings/mes', { headers: { Authorization: `Bearer ${token}` } });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not load MES settings');
      setSettings(parseMes(data));
      const runtime = data.runtime && typeof data.runtime === 'object' ? data.runtime : {};
      setListening(runtime.listening ? `Listening on ${runtime.host}:${runtime.port}` : runtime.message || 'MES receiver is not listening');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load MES settings');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  async function openEditor() {
    setError('');
    setPreview('');
    setMappingOpen(false);
    setMappingDraft(null);
    setMappingError('');
    await load();
    setDraft(settings);
    setOpen(true);
  }

  async function alignMapping(xml: string, mapping: MesMapping): Promise<{ mapping: MesMapping; paths: MesPath[] } | null> {
    if (!token) return null;
    const res = await fetch('/api/settings/mes/align', {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ xml, mapping }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not align mapping with the sample XML');
    const next = data.mapping && typeof data.mapping === 'object' ? data.mapping : mapping;
    const paths = Array.isArray(data.paths)
      ? data.paths.filter((item: unknown): item is MesPath => Boolean(item && typeof item === 'object' && typeof (item as MesPath).path === 'string'))
      : [];
    return {
      mapping: {
        vin: typeof next.vin === 'string' ? next.vin : mapping.vin,
        colour: typeof next.colour === 'string' ? next.colour : mapping.colour,
        traceId: typeof next.traceId === 'string' ? next.traceId : mapping.traceId,
        vsn: typeof next.vsn === 'string' ? next.vsn : mapping.vsn,
      },
      paths,
    };
  }

  async function openMapping() {
    if (!draft) return;
    setMappingError('');
    setPreview('');
    setMappingOpen(true);
    try {
      const aligned = await alignMapping(draft.sampleXml, draft.mapping);
      const next = aligned?.mapping ?? { ...draft.mapping };
      setSamplePaths(aligned?.paths ?? []);
      setMappingDraft(next);
      setDraft({ ...draft, mapping: next });
      await previewMappingFor(draft.sampleXml, next);
    } catch (err) {
      const next = { ...draft.mapping };
      setMappingDraft(next);
      setSamplePaths([]);
      setMappingError(err instanceof Error ? err.message : 'Could not align mapping with the sample XML');
    }
  }

  function closeMapping() {
    setMappingOpen(false);
    setMappingDraft(null);
    setMappingError('');
  }

  function applyMapping() {
    if (!draft || !mappingDraft) return;
    setDraft({ ...draft, mapping: { ...mappingDraft } });
    closeMapping();
  }

  useEffect(() => {
    if (open && settings && !draft) setDraft(settings);
  }, [open, settings, draft]);

  async function previewMappingFor(xml: string, mapping: MesMapping) {
    if (!token) return;
    setMappingError('');
    try {
      const res = await fetch('/api/settings/mes/preview', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ xml, mapping }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not map the sample XML');
      setPreview(JSON.stringify({ mapped: data.mapped, json: data.json }, null, 2));
    } catch (err) {
      setPreview('');
      setMappingError(err instanceof Error ? err.message : 'Could not map the sample XML');
    }
  }

  async function previewMapping() {
    if (!draft || !mappingDraft) return;
    await previewMappingFor(draft.sampleXml, mappingDraft);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!token || !draft || !canEdit) return;
    setSaving(true);
    setError('');
    try {
      let payload = draft;
      try {
        const aligned = await alignMapping(draft.sampleXml, draft.mapping);
        if (aligned) payload = { ...draft, mapping: aligned.mapping };
      } catch {
        // Save the current mapping when the sample XML cannot be aligned.
      }
      const res = await fetch('/api/settings/mes', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not save MES settings');
      setSettings(parseMes(data));
      setOpen(false);
      closeMapping();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save MES settings');
    } finally {
      setSaving(false);
    }
  }

  const summary = settings
    ? `${settings.source === 'live' ? 'Live MES' : 'Simulator'} · port ${settings.port}`
    : loading
      ? 'Loading…'
      : 'MES settings';

  return (
    <section className="settings-panel">
      <h2 className="settings-panel__title">MES</h2>
      <button type="button" className="settings-row" onClick={() => void openEditor()} disabled={!token || loading}>
        <div className="settings-row__main">
          <span className="settings-row__label">Vehicle data</span>
          <span className="settings-row__hint">XML to JSON mapping, simulator or live MES</span>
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
                  closeMapping();
                  setOpen(false);
                }}
                aria-hidden="true"
              />
              <form className="settings-modal settings-modal--mes" role="dialog" aria-modal="true" aria-labelledby="mes-settings-title" onSubmit={save}>
                <div className="settings-modal__header">
                  <h2 id="mes-settings-title">MES</h2>
                  <button
                    type="button"
                    className="settings-modal__close"
                    aria-label="Close"
                    disabled={saving}
                    onClick={() => {
                      closeMapping();
                      setOpen(false);
                    }}
                  >
                    ×
                  </button>
                </div>
                <div className="settings-modal__body" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <p className="settings-modal__help">{listening}</p>
                  <label className="settings-field" htmlFor="mes-source">
                    Source
                  </label>
                  <select
                    id="mes-source"
                    className="settings-input"
                    value={draft.source}
                    disabled={!canEdit || saving}
                    onChange={(event) => setDraft({ ...draft, source: event.target.value === 'live' ? 'live' : 'simulator' })}
                  >
                    <option value="simulator">Simulator</option>
                    <option value="live">Live MES</option>
                  </select>
                  <label className="settings-field" htmlFor="mes-host">
                    Listen host
                  </label>
                  <input
                    id="mes-host"
                    className="settings-input"
                    value={draft.host}
                    disabled={!canEdit || saving}
                    onChange={(event) => setDraft({ ...draft, host: event.target.value })}
                  />
                  <label className="settings-field" htmlFor="mes-port">
                    Listen port
                  </label>
                  <input
                    id="mes-port"
                    className="settings-input"
                    type="number"
                    min={1}
                    max={65535}
                    value={draft.port}
                    disabled={!canEdit || saving}
                    onChange={(event) => setDraft({ ...draft, port: Number(event.target.value) || 8765 })}
                  />
                  <button type="button" className="settings-row" onClick={openMapping} disabled={saving}>
                    <div className="settings-row__main">
                      <span className="settings-row__label">XML to JSON mapping</span>
                      <span className="settings-row__hint">
                        VIN {draft.mapping.vin} · Colour {draft.mapping.colour}
                      </span>
                    </div>
                    <div className="settings-row__value">
                      <span className="settings-row__connection">Open mapping</span>
                    </div>
                  </button>
                  <label className="settings-field" htmlFor="mes-sample">
                    Sample XML
                  </label>
                  <textarea
                    id="mes-sample"
                    className="settings-input"
                    rows={8}
                    value={draft.sampleXml}
                    disabled={!canEdit || saving}
                    spellCheck={false}
                    onChange={(event) => {
                      const sampleXml = event.target.value;
                      setDraft({ ...draft, sampleXml });
                    }}
                    onBlur={() => {
                      if (!draft || !canEdit) return;
                      void alignMapping(draft.sampleXml, draft.mapping)
                        .then((aligned) => {
                          if (!aligned) return;
                          setSamplePaths(aligned.paths);
                          setDraft((current) => (current ? { ...current, mapping: aligned.mapping } : current));
                        })
                        .catch(() => {
                          // Keep the current mapping while the sample XML is incomplete.
                        });
                    }}
                  />
                  {error ? (
                    <p className="settings-modal__error" role="alert">
                      {error}
                    </p>
                  ) : null}
                </div>
                <div className="settings-modal__actions">
                  <button
                    type="button"
                    className="settings-btn settings-btn--ghost"
                    onClick={() => {
                      closeMapping();
                      setOpen(false);
                    }}
                    disabled={saving}
                  >
                    Cancel
                  </button>
                  <button type="submit" className="settings-btn settings-btn--primary" disabled={saving || !canEdit}>
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                </div>
              </form>
              {mappingOpen && mappingDraft ? (
                <>
                  <div className="settings-modal-backdrop settings-modal-backdrop--mes-mapping" onClick={closeMapping} aria-hidden="true" />
                  <div
                    className="settings-modal settings-modal--mes settings-modal--mes-mapping"
                    role="dialog"
                    aria-modal="true"
                    aria-labelledby="mes-mapping-title"
                  >
                    <div className="settings-modal__header">
                      <h2 id="mes-mapping-title">XML to JSON mapping</h2>
                      <button type="button" className="settings-modal__close" aria-label="Close" onClick={closeMapping}>
                        ×
                      </button>
                    </div>
                    <div className="settings-modal__body settings-modal__body--mes-mapping" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                      <p className="settings-modal__help">Each path is the XML element used for that vehicle field.</p>
                      {MAPPING_FIELDS.map((field) => {
                        const selected = mappingDraft[field.key] ?? '';
                        const options = samplePaths.some((item) => item.path === selected) || !selected
                          ? samplePaths
                          : [{ path: selected, name: selected, value: '' }, ...samplePaths];
                        const sampleValue = samplePaths.find((item) => item.path === selected)?.value;
                        return (
                          <label key={field.key} className="settings-path">
                            <span className="settings-path__label">{field.label}</span>
                            <select
                              className="settings-input mes-mapping__input"
                              value={selected}
                              disabled={!canEdit || saving}
                              onChange={(event) => setMappingDraft({ ...mappingDraft, [field.key]: event.target.value })}
                            >
                              <option value="">Select an XML field</option>
                              {options.map((item) => (
                                <option key={item.path} value={item.path}>
                                  {item.path}{item.value ? ` = ${item.value}` : ''}
                                </option>
                              ))}
                            </select>
                            {sampleValue ? <span className="settings-row__hint">{sampleValue}</span> : null}
                          </label>
                        );
                      })}
                      {samplePaths.length ? (
                        <div className="mes-mapping__fields">
                          {samplePaths.map((item) => (
                            <div key={item.path} className="mes-mapping__field">
                              <span>{item.path}</span>
                              <span>{item.value || '—'}</span>
                            </div>
                          ))}
                        </div>
                      ) : null}
                      <button type="button" className="settings-btn settings-btn--ghost" onClick={() => void previewMapping()}>
                        Preview mapped JSON
                      </button>
                      <pre className="mes-mapping__preview">{preview || 'Mapped JSON will appear here.'}</pre>
                      {mappingError ? (
                        <p className="settings-modal__error" role="alert">
                          {mappingError}
                        </p>
                      ) : null}
                    </div>
                    <div className="settings-modal__actions">
                      <button type="button" className="settings-btn settings-btn--ghost" onClick={closeMapping}>
                        Cancel
                      </button>
                      <button type="button" className="settings-btn settings-btn--primary" onClick={applyMapping} disabled={!canEdit}>
                        Apply
                      </button>
                    </div>
                  </div>
                </>
              ) : null}
            </>,
            document.body,
          )
        : null}
    </section>
  );
}
