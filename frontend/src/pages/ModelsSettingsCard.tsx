import { FormEvent, useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';

export function ModelsSettingsCard() {
  const { token } = useAuth();
  const [models, setModels] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<string[]>([]);
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [newName, setNewName] = useState('');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const res = await fetch('/api/settings/models', {
        cache: 'no-store',
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not load vehicle models');
      setModels(Array.isArray(data.models) ? data.models : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load vehicle models');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  async function openEditor() {
    setError('');
    let current = models;
    if (token) {
      try {
        const res = await fetch('/api/settings/models', { headers: { Authorization: `Bearer ${token}` } });
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data.models)) {
            current = data.models;
            setModels(current);
          }
        }
      } catch {
        // use cached models
      }
    }
    setDraft([...current]);
    setEditingIndex(null);
    setNewName('');
    setOpen(true);
  }

  async function persist(nextList: string[]) {
    if (!token) return false;
    const cleaned = nextList.map((m) => m.trim()).filter(Boolean);
    if (!cleaned.length) {
      setError('At least one vehicle model is required');
      return false;
    }
    setSaving(true);
    setError('');
    try {
      const res = await fetch('/api/settings/models', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ models: cleaned }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not save vehicle models');
      const saved = Array.isArray(data.models) ? data.models : cleaned;
      setModels(saved);
      setDraft(saved);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save vehicle models');
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function addModel() {
    const trimmed = newName.trim();
    if (!trimmed) return;
    if (draft.some((m) => m.toLowerCase() === trimmed.toLowerCase())) {
      setError(`Model "${trimmed}" already exists`);
      return;
    }
    const ok = await persist([...draft, trimmed]);
    if (ok) setNewName('');
  }

  function renameModel(index: number, value: string) {
    setError('');
    setDraft((prev) => prev.map((m, i) => (i === index ? value : m)));
  }

  async function finishEdit() {
    const ok = await persist(draft);
    if (ok) setEditingIndex(null);
  }

  async function deleteModel(index: number) {
    setError('');
    const next = draft.filter((_, i) => i !== index);
    const ok = await persist(next);
    if (ok) {
      setEditingIndex((cur) => (cur === index ? null : cur !== null && cur > index ? cur - 1 : cur));
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    const ok = await persist(draft);
    if (ok) {
      setEditingIndex(null);
      setOpen(false);
    }
  }

  const summary = error ? error : models.length ? models.join(' · ') : 'No models configured';

  return (
    <section className="settings-panel">
      <h2 className="settings-panel__title">Vehicle models</h2>
      <button type="button" className="settings-row" onClick={openEditor} disabled={!token || loading}>
        <div className="settings-row__main">
          <span className="settings-row__label">Models list</span>
          <span className="settings-row__hint">Add, rename or delete vehicle models (used for Light settle &amp; ROI)</span>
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
                className="settings-modal"
                role="dialog"
                aria-modal="true"
                aria-labelledby="models-settings-title"
                onSubmit={save}
              >
                <div className="settings-modal__header">
                  <h2 id="models-settings-title">Vehicle models</h2>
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

                <div className="settings-modal__body" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <input
                      className="settings-input"
                      style={{ flex: 1 }}
                      placeholder="New model name, e.g. Gloster"
                      value={newName}
                      maxLength={40}
                      onChange={(e) => setNewName(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          void addModel();
                        }
                      }}
                    />
                    <button
                      type="button"
                      className="settings-btn settings-btn--primary"
                      disabled={!newName.trim() || saving}
                      onClick={() => void addModel()}
                    >
                      Add
                    </button>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {draft.map((name, index) => {
                      const isEditing = editingIndex === index;
                      return (
                        <div
                          key={index}
                          style={{
                            display: 'flex',
                            gap: 8,
                            alignItems: 'center',
                            padding: '6px 10px',
                            borderRadius: 8,
                            border: '1px solid rgba(0, 0, 0, 0.08)',
                            background: '#fafafa',
                          }}
                        >
                          {isEditing ? (
                            <input
                              className="settings-input"
                              style={{ flex: 1 }}
                              value={name}
                              maxLength={40}
                              autoFocus
                              onChange={(e) => renameModel(index, e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                  e.preventDefault();
                                  void finishEdit();
                                }
                              }}
                            />
                          ) : (
                            <span style={{ flex: 1, fontSize: 14, fontWeight: 600, color: '#1a1a1a' }}>{name}</span>
                          )}
                          <button
                            type="button"
                            className="settings-btn settings-btn--ghost"
                            disabled={saving}
                            onClick={() => {
                              if (isEditing) void finishEdit();
                              else setEditingIndex(index);
                            }}
                          >
                            {isEditing ? 'Done' : 'Edit'}
                          </button>
                          <button
                            type="button"
                            className="settings-btn settings-btn--ghost"
                            style={{ color: '#b91c1c' }}
                            disabled={saving || draft.length <= 1}
                            onClick={() => void deleteModel(index)}
                            title="Delete model"
                          >
                            Delete
                          </button>
                        </div>
                      );
                    })}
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
