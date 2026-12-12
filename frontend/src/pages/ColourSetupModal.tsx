import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api, ColourSettings, MasterColour, parseColourSettings, sameSettings } from '../utils/colour';
import {
  ModelRoiSettings as ModelRoiConfig,
  RoiTarget,
  loadModelRoi,
  sameModelRoi,
  saveModelRoi,
} from '../utils/modelRoi';
import { ColourMasters } from './ColourMasters';
import { ColourTester } from './ColourTester';
import { ColourThresholds } from './ColourThresholds';
import { ModelRoiSettings } from './ModelRoiSettings';

interface Props {
  token: string;
  settings: ColourSettings;
  masters: MasterColour[];
  /** Re-read the saved settings and masters (after a save or a master change). */
  onReload: () => void;
  onClose: () => void;
}

type Tab = 'thresholds' | 'masters' | 'models';

export function ColourSetupModal({ token, settings, masters, onReload, onClose }: Props) {
  const [saved, setSaved] = useState(settings);
  const [draft, setDraft] = useState(settings);
  const [savedModelRoi, setSavedModelRoi] = useState<ModelRoiConfig | null>(null);
  const [draftModelRoi, setDraftModelRoi] = useState<ModelRoiConfig | null>(null);
  const [roiTarget, setRoiTarget] = useState<RoiTarget>('default');
  const [tab, setTab] = useState<Tab>('thresholds');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const colourDirty = !sameSettings(saved, draft);
  const modelDirty = savedModelRoi && draftModelRoi ? !sameModelRoi(savedModelRoi, draftModelRoi) : false;
  const dirty = colourDirty || modelDirty;

  useEffect(() => {
    let cancelled = false;
    loadModelRoi(token)
      .then((modelRoi) => {
        if (cancelled) return;
        setSavedModelRoi(modelRoi);
        setDraftModelRoi(modelRoi);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Could not load model ROI settings');
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const close = useCallback(() => {
    if (dirty && !window.confirm('You have settings changes that are not saved. Close anyway?')) return;
    onClose();
  }, [dirty, onClose]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !document.querySelector('.colour-zoom, .colour-dialog')) close();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [close]);

  async function save() {
    if (!draftModelRoi) return;
    setSaving(true);
    setError('');
    try {
      const nextColour = colourDirty
        ? parseColourSettings(await api(token, '/api/settings/colour', 'PUT', draft))
        : draft;
      const nextModel = modelDirty ? await saveModelRoi(token, draftModelRoi) : draftModelRoi;
      setSaved(nextColour);
      setDraft(nextColour);
      setSavedModelRoi(nextModel);
      setDraftModelRoi(nextModel);
      onReload();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the settings');
    } finally {
      setSaving(false);
    }
  }

  async function reset() {
    if (!window.confirm('Put every colour setting back to its default? This is saved at once.')) return;
    setSaving(true);
    setError('');
    try {
      const next = parseColourSettings(await api(token, '/api/settings/colour/reset', 'POST'));
      setSaved(next);
      setDraft(next);
      onReload();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reset the settings');
    } finally {
      setSaving(false);
    }
  }

  function discard() {
    setDraft(saved);
    if (savedModelRoi) setDraftModelRoi(savedModelRoi);
  }

  return createPortal(
    <>
      <div className="settings-modal-backdrop" onClick={close} aria-hidden="true" />
      <div className="settings-modal colour-setup" role="dialog" aria-modal="true" aria-labelledby="colour-setup-title">
        <div className="settings-modal__header">
          <h2 id="colour-setup-title">Colour &amp; Pearl setup</h2>
          <button type="button" className="settings-modal__close" onClick={close} aria-label="Close">
            ×
          </button>
        </div>

        <div className="colour-setup__body">
          <section className="colour-setup__left">
            {draftModelRoi ? (
              <ColourTester
                token={token}
                draft={draft}
                onDraftChange={setDraft}
                modelRoi={draftModelRoi}
                onModelRoiChange={setDraftModelRoi}
                roiTarget={roiTarget}
                onRoiTargetChange={setRoiTarget}
                onMastersChanged={onReload}
              />
            ) : (
              <p className="colour-form__hint">Loading model ROI…</p>
            )}
          </section>
          <section className="colour-setup__right">
            <div className="colour-tester__seg colour-setup__tabs" role="tablist">
              <button type="button" role="tab" aria-selected={tab === 'thresholds'} className={tab === 'thresholds' ? 'is-on' : ''} onClick={() => setTab('thresholds')}>
                Thresholds &amp; circles
              </button>
              <button type="button" role="tab" aria-selected={tab === 'masters'} className={tab === 'masters' ? 'is-on' : ''} onClick={() => setTab('masters')}>
                Master colours ({masters.length})
              </button>
              <button type="button" role="tab" aria-selected={tab === 'models'} className={tab === 'models' ? 'is-on' : ''} onClick={() => setTab('models')}>
                Model ROI
              </button>
            </div>
            <div className="colour-setup__panel">
              {tab === 'thresholds' ? (
                <ColourThresholds draft={draft} onChange={setDraft} disabled={saving} />
              ) : tab === 'masters' ? (
                <ColourMasters token={token} masters={masters} onChanged={onReload} />
              ) : draftModelRoi ? (
                <ModelRoiSettings
                  draft={draftModelRoi}
                  onChange={setDraftModelRoi}
                  selected={roiTarget === 'default' ? 'Hector' : roiTarget}
                  onSelectedChange={(name) => setRoiTarget(name)}
                  disabled={saving}
                />
              ) : (
                <p className="colour-form__hint">Loading…</p>
              )}
            </div>
          </section>
        </div>

        <div className="settings-modal__actions colour-setup__footer">
          <span className={`colour-setup__dirty${dirty ? ' is-on' : ''}`}>
            {dirty
              ? 'Changes are tested on the image but not saved yet'
              : 'Saved settings are used by the live camera from the next trigger (model ROI stored for MES)'}
          </span>
          {error ? (
            <span className="settings-modal__error" role="alert">
              {error}
            </span>
          ) : null}
          <button type="button" className="settings-btn settings-btn--ghost" onClick={() => void reset()} disabled={saving}>
            Reset colour defaults
          </button>
          <button type="button" className="settings-btn settings-btn--ghost" onClick={discard} disabled={saving || !dirty}>
            Discard changes
          </button>
          <button type="button" className="settings-btn settings-btn--primary" onClick={() => void save()} disabled={saving || !dirty}>
            {saving ? 'Saving…' : 'Save settings'}
          </button>
        </div>
      </div>
    </>,
    document.body,
  );
}
