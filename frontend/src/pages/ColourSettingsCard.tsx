import { useCallback, useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { api, ColourSettings, DEFAULT_COLOUR_SETTINGS, MasterColour, parseColourSettings, parseMasterColour } from '../utils/colour';
import { ColourSetupModal } from './ColourSetupModal';
import './ColourSetup.css';

interface MastersResponse {
  masters: MasterColour[];
}

/** Settings panel for colour + pearl identification; the setup itself is in a large modal, like PLC calibration. */
export function ColourSettingsCard() {
  const { token } = useAuth();
  const [settings, setSettings] = useState<ColourSettings>(DEFAULT_COLOUR_SETTINGS);
  const [masters, setMasters] = useState<MasterColour[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);

  const reload = useCallback(async () => {
    if (!token) return;
    try {
      const [s, m] = await Promise.all([
        api(token, '/api/settings/colour'),
        api<MastersResponse>(token, '/api/colour/masters'),
      ]);
      setSettings(parseColourSettings(s));
      setMasters((m.masters ?? []).map(parseMasterColour));
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the colour settings');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const activeCount = masters.filter((m) => m.active).length;

  return (
    <section className="settings-panel colour-card">
      <h2 className="settings-panel__title">Colour &amp; Pearl</h2>
      <div className="settings-camera-device">
        <span className={`settings-camera-device__state settings-camera-device__state--${activeCount ? 'online' : 'error'}`}>
          {activeCount ? `${activeCount} active colours` : 'No active colours'}
        </span>
        <div className="settings-camera-device__main">
          <span className="settings-camera-device__name">Colour and sparkle check on every trigger</span>
          <span className="settings-camera-device__meta">
            {loading ? 'Loading…' : `${masters.length} master colours (${masters.length - activeCount} inactive) · saved in MongoDB`}
          </span>
        </div>
        <button type="button" className="settings-btn settings-btn--primary" disabled={!token || loading} onClick={() => setOpen(true)}>
          Open setup
        </button>
      </div>
      <div className="plc-card__summary">
        <span>
          <strong>ROI Mode</strong> {settings.autoRoiAroundGlare ? 'Auto (around glare)' : 'Manual grid'} ({settings.roiCount} ROIs)
        </span>
        <span>
          <strong>Tolerance</strong> ΔE {settings.toleranceDe}
        </span>
        <span>
          <strong>Glare thresh</strong> {settings.glareThresh}
        </span>
      </div>
      {error ? (
        <p className="settings-modal__error" role="alert">
          {error}
        </p>
      ) : null}
      {open && token ? (
        <ColourSetupModal
          token={token}
          settings={settings}
          masters={masters}
          onReload={() => void reload()}
          onClose={() => setOpen(false)}
        />
      ) : null}
    </section>
  );
}
