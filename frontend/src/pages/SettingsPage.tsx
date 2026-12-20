import { useCallback, useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import {
  AuthSettings,
  DEFAULT_AUTH_SETTINGS,
  formatJwtExpirySummary,
  parseAuthSettings,
  validateAuthSettings,
} from '../utils/authSettings';
import {
  CAMERA_STATE_LABEL,
  CAMERA_CONTROL_GROUPS,
  CameraParamKey,
  CameraParamValue,
  CameraSettings,
  CameraStatus,
  DEFAULT_CAMERA_SETTINGS,
  parseCameraSettings,
  parseCameraStatus,
} from '../utils/cameraSettings';
import { CameraControls } from './CameraControls';
import { ColourSettingsCard } from './ColourSettingsCard';
import { LightSettingsCard } from './LightSettingsCard';
import { TraceIdSettingsCard } from './TraceIdSettingsCard';
import { ModelsSettingsCard } from './ModelsSettingsCard';
import { PlcSettingsCard } from './PlcSettingsCard';
import { VehicleResetSettingsCard } from './VehicleResetSettingsCard';
import {
  DEFAULT_GENERAL_SETTINGS,
  GENERAL_PATH_FIELDS,
  GeneralPathKey,
  GeneralSettings,
  parseGeneralSettings,
  validateFolderPath,
} from '../utils/generalSettings';
import './SettingsPage.css';

const STATUS_POLL_MS = 2000;

function errorMessage(data: { error?: string; detail?: { error?: string } }, fallback: string): string {
  return data.error || data.detail?.error || fallback;
}

const FIELD_LABEL = Object.fromEntries(
  CAMERA_CONTROL_GROUPS.flatMap((group) => group.fields.map((field) => [field.key, field.label])),
) as Record<CameraParamKey, string>;

function paramErrorText(errors: Partial<Record<CameraParamKey, string>> | undefined): string {
  return Object.entries(errors ?? {})
    .map(([key, message]) => `${FIELD_LABEL[key as CameraParamKey] ?? key}: ${message}`)
    .join(' · ');
}

export function SettingsPage() {
  const { token } = useAuth();
  const [auth, setAuth] = useState<AuthSettings>(DEFAULT_AUTH_SETTINGS);
  const [authDraft, setAuthDraft] = useState<AuthSettings>(DEFAULT_AUTH_SETTINGS);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [general, setGeneral] = useState<GeneralSettings>(DEFAULT_GENERAL_SETTINGS);
  const [generalDefaults, setGeneralDefaults] = useState<GeneralSettings>(DEFAULT_GENERAL_SETTINGS);
  const [generalError, setGeneralError] = useState('');
  const [camera, setCamera] = useState<CameraSettings>(DEFAULT_CAMERA_SETTINGS);
  const [cameraStatus, setCameraStatus] = useState<CameraStatus | null>(null);
  const [cameraError, setCameraError] = useState('');
  const [savingCamera, setSavingCamera] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const loadSettings = useCallback(async () => {
    if (!token) return;

    setLoading(true);
    setError('');

    try {
      const headers = { Authorization: `Bearer ${token}` };
      const [authRes, generalRes, cameraRes] = await Promise.all([
        fetch('/api/settings/auth', { headers }),
        fetch('/api/settings/general', { headers }),
        fetch('/api/settings/camera', { headers }),
      ]);

      if (!authRes.ok || !generalRes.ok || !cameraRes.ok) {
        throw new Error('Failed to load settings');
      }

      const [authData, generalData, cameraData] = await Promise.all([
        authRes.json(),
        generalRes.json(),
        cameraRes.json(),
      ]);
      setAuth(parseAuthSettings(authData));
      const parsedGeneral = parseGeneralSettings(generalData);
      setGeneral(parsedGeneral.settings);
      setGeneralDefaults(parsedGeneral.defaults);
      setCamera(parseCameraSettings(cameraData));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const refreshCameraStatus = useCallback(async () => {
    if (!token) return;
    try {
      const res = await fetch('/api/camera/status', { headers: { Authorization: `Bearer ${token}` } });
      if (res.ok) setCameraStatus(parseCameraStatus(await res.json()));
    } catch {
      setCameraStatus(null);
    }
  }, [token]);

  useEffect(() => {
    void refreshCameraStatus();
    const timer = window.setInterval(() => void refreshCameraStatus(), STATUS_POLL_MS);
    return () => window.clearInterval(timer);
  }, [refreshCameraStatus]);

  async function sendCameraParams(url: string, init: RequestInit, fallback: string) {
    if (!token) return;
    setCameraError('');
    try {
      const res = await fetch(url, {
        ...init,
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(errorMessage(data, fallback));
      setCamera(parseCameraSettings(data));
      const problems = paramErrorText(data.errors);
      if (problems) setCameraError(problems);
      else if (!data.applied) setCameraError('Saved. It will be written to the camera when it connects.');
    } catch (err) {
      setCameraError(err instanceof Error ? err.message : fallback);
    }
    await refreshCameraStatus();
  }

  const commitCameraParam = (key: CameraParamKey, value: CameraParamValue) =>
    sendCameraParams(
      '/api/settings/camera/params',
      { method: 'PUT', body: JSON.stringify({ [key]: value }) },
      'Failed to change the camera setting',
    );

  async function resetCameraParams() {
    setSavingCamera(true);
    await sendCameraParams('/api/settings/camera/params/reset', { method: 'POST' }, 'Failed to reset camera settings');
    setSavingCamera(false);
  }

  function openAuthModal() {
    setAuthDraft({ ...auth });
    setError('');
    setAuthModalOpen(true);
  }

  function closeAuthModal() {
    setAuthModalOpen(false);
    setError('');
  }

  async function saveGeneralPath(key: GeneralPathKey, value: string) {
    if (!token) return;

    const nextPath = value.trim();
    const validationError = validateFolderPath(nextPath);
    if (validationError) {
      setGeneralError(validationError);
      return;
    }

    setGeneralError('');
    try {
      const res = await fetch('/api/settings/general', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...general, [key]: nextPath }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(errorMessage(data, 'Failed to save folder'));
      setGeneral(parseGeneralSettings(data).settings);
    } catch (err) {
      setGeneralError(err instanceof Error ? err.message : 'Failed to save folder');
    }
  }

  async function selectCamera(serialNumber: string) {
    if (!token) return;

    const previous = camera;
    setCamera({ ...camera, serialNumber });
    setSavingCamera(true);
    setCameraError('');
    try {
      const res = await fetch('/api/settings/camera', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ serialNumber }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(errorMessage(data, 'Failed to select camera'));
      setCamera(parseCameraSettings(data));
    } catch (err) {
      setCamera(previous);
      setCameraError(err instanceof Error ? err.message : 'Failed to select camera');
    } finally {
      setSavingCamera(false);
    }
  }

  async function handleSaveAuth() {
    if (!token) return;

    const validationError = validateAuthSettings(authDraft);
    if (validationError) {
      setError(validationError);
      return;
    }

    setSaving(true);
    setError('');

    try {
      const res = await fetch('/api/settings/auth', {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          jwtExpiryHours: authDraft.jwtExpiryHours,
        }),
      });

      if (!res.ok) {
        const data = await res.json();
        throw new Error(data.error || data.detail?.error || 'Failed to save security settings');
      }

      const data = await res.json();
      setAuth(parseAuthSettings(data));
      setAuthModalOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save security settings');
    } finally {
      setSaving(false);
    }
  }

  const state = cameraStatus?.status ?? 'offline';
  const devices = cameraStatus?.devices ?? [];
  const selectedMissing =
    camera.serialNumber && !devices.some((device) => device.serialNumber === camera.serialNumber);
  const current = state === 'online' ? cameraStatus?.current : undefined;
  const resolution = current?.width && current.height ? `${current.width} × ${current.height}` : null;

  return (
    <div className="settings-page">
      <div className="settings-page-bg" aria-hidden="true">
        <img src="/mg-img-dsc-0202.webp" alt="" className="settings-page-bg-image" />
        <div className="settings-page-overlay" />
      </div>

      <div className="settings-page-content">
        <div className="settings-grid">
          <section className="settings-panel">
            <h2 className="settings-panel__title">General</h2>
            <div className="settings-panel__list">
              <div className="settings-group">
                <h3 className="settings-group__title">Storage</h3>
                {GENERAL_PATH_FIELDS.map((field) => (
                  <div key={field.key} className="settings-path">
                    <label className="settings-path__label" htmlFor={`general-${field.key}`} title={field.hint}>
                      {field.label}
                    </label>
                    <input
                      id={`general-${field.key}`}
                      type="text"
                      className="settings-input"
                      value={general[field.key]}
                      placeholder={generalDefaults[field.key] || 'Enter folder path'}
                      title={field.hint}
                      disabled={loading}
                      spellCheck={false}
                      onChange={(event) =>
                        setGeneral((current) => ({ ...current, [field.key]: event.target.value }))
                      }
                      onBlur={(event) => void saveGeneralPath(field.key, event.target.value)}
                    />
                  </div>
                ))}
                <p className="settings-camera__hint">
                  Leave a folder empty to use the default shown. Folders are created when the first file is saved.
                </p>
                {generalError ? (
                  <p className="settings-modal__error" role="alert">
                    {generalError}
                  </p>
                ) : null}
              </div>
            </div>
          </section>

          <div className="settings-grid__row">
          <section className="settings-panel">
            <h2 className="settings-panel__title">Camera configuration</h2>
            <button
              type="button"
              className="settings-row"
              onClick={() => setCameraOpen(true)}
              disabled={loading}
            >
              <div className="settings-row__main">
                <span className="settings-row__label">
                  {cameraStatus?.model ? `Basler ${cameraStatus.model}` : 'Basler USB camera'}
                </span>
                <span className="settings-row__hint">
                  {camera.serialNumber || 'First USB camera found'}
                </span>
              </div>
              <div className="settings-row__value">
                <span className="settings-row__connection">{loading ? 'Loading…' : CAMERA_STATE_LABEL[state]}</span>
              </div>
            </button>
          </section>
          <TraceIdSettingsCard />
          <PlcSettingsCard />
          <ModelsSettingsCard />
          <LightSettingsCard />
          <VehicleResetSettingsCard />
          <ColourSettingsCard />
          <section className="settings-panel">
            <h2 className="settings-panel__title">Security</h2>
            <button
              type="button"
              className="settings-row"
              onClick={openAuthModal}
              disabled={loading}
            >
              <div className="settings-row__main">
                <span className="settings-row__label">JWT Token Expiry</span>
                <span className="settings-row__hint">How long login sessions stay valid</span>
              </div>
              <div className="settings-row__value">
                {loading ? (
                  <span>Loading…</span>
                ) : (
                  <span className="settings-row__connection">
                    {formatJwtExpirySummary(auth.jwtExpiryHours)}
                  </span>
                )}
              </div>
            </button>
          </section>
          </div>
        </div>
      </div>

      {cameraOpen ? (
        <>
          <div className="settings-modal-backdrop" onClick={() => setCameraOpen(false)} aria-hidden="true" />
          <div
            className="settings-modal settings-modal--camera"
            role="dialog"
            aria-modal="true"
            aria-labelledby="camera-settings-title"
          >
            <div className="settings-modal__header">
              <h2 id="camera-settings-title">Camera configuration</h2>
              <button
                type="button"
                className="settings-modal__close"
                onClick={() => setCameraOpen(false)}
                aria-label="Close"
              >
                ×
              </button>
            </div>
            <div className="settings-modal__body">
              <div className="settings-camera-device">
                <span className={`settings-camera-device__state settings-camera-device__state--${state}`}>
                  {CAMERA_STATE_LABEL[state]}
                </span>
                <div className="settings-camera-device__main">
                  <span className="settings-camera-device__name">
                    {cameraStatus?.model
                      ? `Basler ${cameraStatus.model} · ${cameraStatus.serialNumber}`
                      : 'Basler USB camera'}
                  </span>
                  <span className="settings-camera-device__meta">
                    {cameraStatus?.message ||
                      [
                        resolution,
                        cameraStatus?.pixelFormat,
                        cameraStatus?.measuredFps ? `${cameraStatus.measuredFps} FPS` : null,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                  </span>
                </div>
                <label className="settings-camera-device__select">
                  <span>Camera</span>
                  <select
                    className="settings-input"
                    value={camera.serialNumber}
                    disabled={loading || savingCamera}
                    onChange={(event) => void selectCamera(event.target.value)}
                  >
                    <option value="">First USB camera found</option>
                    {devices.map((device) => (
                      <option key={device.serialNumber} value={device.serialNumber}>
                        {device.model} · {device.serialNumber}
                      </option>
                    ))}
                    {selectedMissing ? (
                      <option value={camera.serialNumber}>{camera.serialNumber} (not connected)</option>
                    ) : null}
                  </select>
                </label>
              </div>
              <div className="settings-camera__scroll">
                <CameraControls
                  controls={(state === 'online' && cameraStatus?.controls) || {}}
                  saved={camera.params}
                  disabled={loading || savingCamera || state !== 'online'}
                  onCommit={commitCameraParam}
                  extra={[
                    { label: 'Image size', value: resolution },
                    {
                      label: 'Offset',
                      value:
                        typeof current?.offsetX === 'number' ? `${current.offsetX}, ${current.offsetY ?? 0}` : null,
                    },
                  ]}
                />
              </div>
              <div className="settings-camera__footer">
                <p className="settings-camera__hint">
                  <span className="camera-control__saved camera-control__saved--on" /> Saved settings are written to
                  the camera every time it connects; the rest keep the camera&apos;s own values. Pixel format and image
                  size stay as set in pylon Viewer.
                </p>
                <button
                  type="button"
                  className="settings-btn settings-btn--ghost"
                  disabled={loading || savingCamera || Object.keys(camera.params).length === 0}
                  onClick={() => void resetCameraParams()}
                  title="Clear the saved settings and put back the camera's values from before this app changed them"
                >
                  Reset to camera defaults
                </button>
              </div>
              {cameraError || paramErrorText(cameraStatus?.paramErrors) ? (
                <p className="settings-modal__error" role="alert">
                  {cameraError || paramErrorText(cameraStatus?.paramErrors)}
                </p>
              ) : null}
            </div>
          </div>
        </>
      ) : null}

      {authModalOpen && (
        <div className="settings-modal-backdrop" onClick={closeAuthModal} aria-hidden="true" />
      )}

      {authModalOpen && (
        <div
          className="settings-modal"
          role="dialog"
          aria-modal="true"
          aria-labelledby="auth-settings-title"
        >
          <div className="settings-modal__header">
            <h2 id="auth-settings-title">JWT Token Expiry</h2>
            <button
              type="button"
              className="settings-modal__close"
              onClick={closeAuthModal}
              aria-label="Close"
            >
              ×
            </button>
          </div>

          <div className="settings-modal__body">
            <label className="settings-field" htmlFor="jwt-expiry-hours">
              Expiry (hours)
            </label>
            <input
              id="jwt-expiry-hours"
              type="number"
              min={1}
              max={8760}
              step={1}
              className="settings-input"
              value={authDraft.jwtExpiryHours}
              onChange={(e) =>
                setAuthDraft((prev) => ({
                  ...prev,
                  jwtExpiryHours: Number(e.target.value) || DEFAULT_AUTH_SETTINGS.jwtExpiryHours,
                }))
              }
              autoFocus
            />
            <p className="settings-modal__help">
              Applies to new logins only. Current sessions keep their existing expiry until they log
              in again. Use 24 for one day, 168 for one week.
            </p>

            {error && (
              <p className="settings-modal__error" role="alert">
                {error}
              </p>
            )}
          </div>

          <div className="settings-modal__actions">
            <button type="button" className="settings-btn settings-btn--ghost" onClick={closeAuthModal}>
              Cancel
            </button>
            <button
              type="button"
              className="settings-btn settings-btn--primary"
              onClick={handleSaveAuth}
              disabled={saving}
            >
              {saving ? 'Saving…' : 'Save'}
            </button>
          </div>
        </div>
      )}

    </div>
  );
}
