import { FormEvent, PointerEvent, useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';

interface Spot {
  cx: number;
  cy: number;
  size: number;
}

interface VehicleResetSettings {
  enabled: boolean;
  minValid: number;
  matchScore: number;
  holdSeconds: number;
  rois: Spot[];
  hasImage: boolean;
  imageWidth: number;
  imageHeight: number;
}

const EMPTY: VehicleResetSettings = {
  enabled: true,
  minValid: 4,
  matchScore: 55,
  holdSeconds: 2,
  rois: [],
  hasImage: false,
  imageWidth: 0,
  imageHeight: 0,
};

const MAX_SPOTS = 12;

function parseSettings(data: unknown): VehicleResetSettings {
  const value = (data && typeof data === 'object' ? data : {}) as Partial<VehicleResetSettings>;
  const rois = Array.isArray(value.rois)
    ? value.rois
        .map((roi) => {
          const spot = roi as Partial<Spot>;
          return {
            cx: Number(spot.cx),
            cy: Number(spot.cy),
            size: Number(spot.size),
          };
        })
        .filter((roi) => Number.isFinite(roi.cx) && Number.isFinite(roi.cy) && Number.isFinite(roi.size))
    : [];
  return {
    enabled: value.enabled === true,
    minValid: Math.max(1, Math.min(MAX_SPOTS, Number(value.minValid) || 4)),
    matchScore: Math.max(1, Math.min(100, Number(value.matchScore) || 55)),
    holdSeconds: Math.max(0.5, Math.min(30, Number(value.holdSeconds) || 2)),
    rois,
    hasImage: value.hasImage === true,
    imageWidth: Number(value.imageWidth) || 0,
    imageHeight: Number(value.imageHeight) || 0,
  };
}

function readError(data: unknown, fallback: string): string {
  if (!data || typeof data !== 'object') return fallback;
  const body = data as { error?: string; detail?: { error?: string } | string };
  if (typeof body.detail === 'object' && body.detail?.error) return body.detail.error;
  if (typeof body.detail === 'string') return body.detail;
  return body.error || fallback;
}

export function VehicleResetSettingsCard() {
  const { token } = useAuth();
  const [settings, setSettings] = useState<VehicleResetSettings>(EMPTY);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<VehicleResetSettings>(EMPTY);
  const [selected, setSelected] = useState<number | null>(null);
  const dragIndex = useRef<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState('');
  const [checkNote, setCheckNote] = useState('');
  const [imageVersion, setImageVersion] = useState(0);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const res = await fetch('/api/settings/vehicle-reset', { headers: { Authorization: `Bearer ${token}` } });
      const data = await res.json();
      if (!res.ok) throw new Error(readError(data, 'Could not load vehicle reset'));
      setSettings(parseSettings(data));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load vehicle reset');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  function openEditor() {
    setDraft(settings.hasImage ? settings : { ...settings, enabled: true });
    setSelected(null);
    setError('');
    setCheckNote('');
    setOpen(true);
  }

  async function upload(file: File) {
    if (!token) return;
    setSaving(true);
    setError('');
    try {
      const res = await fetch('/api/settings/vehicle-reset/image', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': file.type || 'image/jpeg' },
        body: await file.arrayBuffer(),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(readError(data, 'Could not upload the floor image'));
      const next = parseSettings(data);
      setSettings(next);
      setDraft((current) => ({
        ...next,
        enabled: current.enabled,
        minValid: current.minValid,
        matchScore: current.matchScore,
        holdSeconds: current.holdSeconds,
        rois: current.rois,
      }));
      setImageVersion(Date.now());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not upload the floor image');
    } finally {
      setSaving(false);
    }
  }

  function pointOf(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    return {
      cx: Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)),
      cy: Math.min(1, Math.max(0, (event.clientY - box.top) / box.height)),
    };
  }

  function hitIndex(cx: number, cy: number): number {
    const aspect = draft.imageWidth && draft.imageHeight ? draft.imageWidth / draft.imageHeight : 1;
    return draft.rois.findIndex((roi) => {
      const halfW = roi.size / 2;
      const halfH = (roi.size * aspect) / 2;
      return Math.abs(cx - roi.cx) <= halfW && Math.abs(cy - roi.cy) <= halfH;
    });
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (!draft.hasImage) return;
    const point = pointOf(event);
    const hit = hitIndex(point.cx, point.cy);
    if (hit >= 0) {
      setSelected(hit);
      dragIndex.current = hit;
      event.currentTarget.setPointerCapture(event.pointerId);
      return;
    }
    if (draft.rois.length >= MAX_SPOTS) {
      setError(`You can place up to ${MAX_SPOTS} spots.`);
      return;
    }
    const roi = { cx: point.cx, cy: point.cy, size: 0.08 };
    setDraft((current) => ({ ...current, rois: [...current.rois, roi] }));
    setSelected(draft.rois.length);
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    const index = dragIndex.current;
    if (index === null) return;
    const point = pointOf(event);
    setDraft((current) => ({
      ...current,
      rois: current.rois.map((roi, roiIndex) => (roiIndex === index ? { ...roi, cx: point.cx, cy: point.cy } : roi)),
    }));
  }

  function onPointerUp() {
    dragIndex.current = null;
  }

  async function checkLive() {
    if (!token) return;
    setChecking(true);
    setError('');
    setCheckNote('');
    try {
      const res = await fetch('/api/settings/vehicle-reset/check', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          enabled: draft.enabled,
          minValid: draft.minValid,
          matchScore: draft.matchScore,
          holdSeconds: draft.holdSeconds,
          rois: draft.rois,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(readError(data, 'Could not check the live frame'));
      const valid = Number(data.valid) || 0;
      const needed = Number(data.minValid) || draft.minValid;
      setCheckNote(
        data.reset
          ? `${valid} of ${draft.rois.length} spots match. They must stay green for ${draft.holdSeconds}s to reset.`
          : `${valid} of ${draft.rois.length} spots match. Need ${needed} to reset.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not check the live frame');
    } finally {
      setChecking(false);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!token || saving) return;
    setSaving(true);
    setError('');
    try {
      const res = await fetch('/api/settings/vehicle-reset', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          enabled: draft.enabled,
          minValid: draft.minValid,
          matchScore: draft.matchScore,
          holdSeconds: draft.holdSeconds,
          rois: draft.rois,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(readError(data, 'Could not save vehicle reset'));
      const next = parseSettings(data);
      setSettings(next);
      setDraft(next);
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save vehicle reset');
    } finally {
      setSaving(false);
    }
  }

  const summary = !settings.hasImage
    ? 'No floor image'
    : settings.enabled
      ? `${settings.minValid} of ${settings.rois.length} spots · score ${settings.matchScore} · ${settings.holdSeconds}s`
      : 'Off';
  const aspect = draft.imageWidth && draft.imageHeight ? draft.imageWidth / draft.imageHeight : 1;
  const imageSrc =
    token && draft.hasImage
      ? `/api/settings/vehicle-reset/image?token=${encodeURIComponent(token)}&v=${imageVersion}`
      : '';

  return (
    <section className="settings-panel">
      <h2 className="settings-panel__title">Vehicle reset</h2>
      <button type="button" className="settings-row" onClick={openEditor} disabled={!token || loading}>
        <div className="settings-row__main">
          <span className="settings-row__label">Empty floor</span>
          <span className="settings-row__hint">When these spots show, wait for the next hood</span>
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
                className="settings-modal settings-modal--vehicle-reset"
                role="dialog"
                aria-modal="true"
                aria-labelledby="vehicle-reset-title"
                onSubmit={save}
              >
                <div className="settings-modal__header">
                  <h2 id="vehicle-reset-title">Empty floor reset</h2>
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
                <div className="settings-modal__body vehicle-reset">
                  <p className="settings-modal__help">
                    Upload a picture of the floor between cars. Click the painted bars on both sides of the chain.
                    When enough spots show on the live camera, hood and roof clear and the station waits for a hood.
                  </p>
                  <div className="vehicle-reset__tools">
                    <label className="vehicle-reset__check">
                      <input
                        type="checkbox"
                        checked={draft.enabled}
                        onChange={(event) => setDraft({ ...draft, enabled: event.target.checked })}
                      />
                      Use these spots to reset
                    </label>
                    <label className="vehicle-reset__min">
                      Match score
                      <input
                        className="settings-input"
                        type="number"
                        min={1}
                        max={100}
                        value={draft.matchScore}
                        title="A spot turns green when its live match reaches this score"
                        onChange={(event) =>
                          setDraft({
                            ...draft,
                            matchScore: Math.max(1, Math.min(100, Number(event.target.value) || 1)),
                          })
                        }
                      />
                    </label>
                    <label className="vehicle-reset__min">
                      Stay green (seconds)
                      <input
                        className="settings-input"
                        type="number"
                        min={0.5}
                        max={30}
                        step={0.5}
                        value={draft.holdSeconds}
                        title="Every required spot must stay green this long before the vehicle resets"
                        onChange={(event) =>
                          setDraft({
                            ...draft,
                            holdSeconds: Math.max(0.5, Math.min(30, Number(event.target.value) || 0.5)),
                          })
                        }
                      />
                    </label>
                    <label className="vehicle-reset__min">
                      Spots needed
                      <input
                        className="settings-input"
                        type="number"
                        min={1}
                        max={MAX_SPOTS}
                        value={draft.minValid}
                        onChange={(event) =>
                          setDraft({
                            ...draft,
                            minValid: Math.max(1, Math.min(MAX_SPOTS, Number(event.target.value) || 1)),
                          })
                        }
                      />
                    </label>
                    <label className="settings-btn settings-btn--ghost vehicle-reset__upload">
                      {saving ? 'Uploading…' : 'Upload image'}
                      <input
                        type="file"
                        accept="image/*"
                        hidden
                        disabled={saving}
                        onChange={(event) => {
                          const file = event.target.files?.[0];
                          event.target.value = '';
                          if (file) void upload(file);
                        }}
                      />
                    </label>
                    <button type="button" className="settings-btn settings-btn--ghost" onClick={() => void checkLive()} disabled={checking}>
                      {checking ? 'Checking…' : 'Check live frame'}
                    </button>
                    <button
                      type="button"
                      className="settings-btn settings-btn--ghost"
                      disabled={selected === null}
                      onClick={() => {
                        setDraft((current) => ({
                          ...current,
                          rois: current.rois.filter((_, index) => index !== selected),
                        }));
                        setSelected(null);
                      }}
                    >
                      Remove spot
                    </button>
                  </div>
                  {draft.hasImage ? (
                    <div
                      className="vehicle-reset__stage"
                      onPointerDown={onPointerDown}
                      onPointerMove={onPointerMove}
                      onPointerUp={onPointerUp}
                    >
                      <img src={imageSrc} alt="Empty floor" />
                      <svg viewBox="0 0 1 1" preserveAspectRatio="none">
                        {draft.rois.map((roi, index) => {
                          const height = roi.size * aspect;
                          return (
                            <rect
                              key={`${index}-${roi.cx}-${roi.cy}`}
                              x={roi.cx - roi.size / 2}
                              y={roi.cy - height / 2}
                              width={roi.size}
                              height={height}
                              className={index === selected ? 'is-selected' : undefined}
                            />
                          );
                        })}
                      </svg>
                    </div>
                  ) : (
                    <p className="settings-modal__help">No floor image yet.</p>
                  )}
                  <p className="settings-modal__help">
                    {draft.rois.length} spots placed. Reset when at least {draft.minValid} match.
                  </p>
                  {selected !== null && draft.rois[selected] ? (
                    <label className="vehicle-reset__min">
                      Spot size
                      <input
                        type="range"
                        min={0.02}
                        max={0.2}
                        step={0.005}
                        value={draft.rois[selected].size}
                        onChange={(event) => {
                          const size = Number(event.target.value);
                          setDraft((current) => ({
                            ...current,
                            rois: current.rois.map((roi, index) => (index === selected ? { ...roi, size } : roi)),
                          }));
                        }}
                      />
                    </label>
                  ) : null}
                  {checkNote ? <p className="vehicle-reset__note">{checkNote}</p> : null}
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
