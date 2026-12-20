import { useEffect, useRef, useState } from 'react';
import { api, formatLab, MASTER_APPLIES_TO, MasterAppliesTo, MasterColour } from '../utils/colour';

interface Props {
  token: string;
  lab: [number, number, number];
  hex: string;
  sourceLabel: string;
  defaultTolerance: number;
  matchedName?: string;
  focusKey?: string;
  onSaved: () => void;
}

/** Save the current aggregated Lab colour as a master (always follows the global ΔE00 Tol setting). */
export function AddMasterColour({ token, lab, hex, sourceLabel, defaultTolerance, matchedName, focusKey, onSaved }: Props) {
  const [name, setName] = useState('');
  const [appliesTo, setAppliesTo] = useState<MasterAppliesTo>('both');
  const [message, setMessage] = useState('');
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (focusKey) rootRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [focusKey]);

  async function save() {
    setSaving(true);
    setMessage('');
    setFailed(false);
    try {
      const saved = await api<MasterColour>(token, '/api/colour/masters', 'POST', {
        name: name.trim(),
        lab,
        tolerance: null,
        appliesTo,
      });
      setMessage(`Saved master '${saved.name}' (${saved.hex}).`);
      setName('');
      setAppliesTo('both');
      onSaved();
    } catch (err) {
      setFailed(true);
      setMessage(err instanceof Error ? err.message : 'Could not save the colour');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="colour-add" ref={rootRef}>
      <div className="colour-add__title">Save current as master colour</div>
      <div className="colour-add__source">
        <span className="colour-swatch" style={{ background: hex }} />
        <span>
          {sourceLabel}: Lab {formatLab(lab)} · {hex}
        </span>
      </div>
      <div className="colour-add__row">
        <input
          className="settings-input"
          placeholder="Colour name, e.g. White, Dark Blue"
          value={name}
          maxLength={60}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && name.trim() && !saving) void save();
          }}
        />
        <select
          className="settings-input"
          aria-label="Used for"
          title="Hood, roof, or both inspections"
          value={appliesTo}
          onChange={(e) => setAppliesTo(e.target.value as MasterAppliesTo)}
        >
          {MASTER_APPLIES_TO.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <button type="button" className="settings-btn settings-btn--primary" disabled={!name.trim() || saving} onClick={() => void save()}>
          {saving ? 'Saving…' : 'Save Current as Master'}
        </button>
      </div>
      <div className="colour-add__hint">
        Follows the global ΔE00 Tol ({defaultTolerance}) from settings. Pearl / Candy is checked automatically for configured finish masters.
        {matchedName ? (
          <>
            {' '}
            Already matches <b>{matchedName}</b>.
          </>
        ) : null}
      </div>
      {message ? <p className={failed ? 'settings-modal__error' : 'colour-picker__message'}>{message}</p> : null}
    </div>
  );
}
