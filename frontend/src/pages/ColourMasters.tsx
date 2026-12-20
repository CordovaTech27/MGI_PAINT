import { FormEvent, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { api, MASTER_APPLIES_TO, MasterAppliesTo, MasterColour, numberOrNull, parseMasterAppliesTo } from '../utils/colour';

interface Props {
  token: string;
  masters: MasterColour[];
  onChanged: () => void;
}

/** Edit a master. Lab and hex are the measured values: shown, never editable. */
function MasterDialog({
  token,
  master,
  onClose,
  onSaved,
  onDelete,
}: {
  token: string;
  master: MasterColour;
  onClose: () => void;
  onSaved: () => void;
  onDelete: (master: MasterColour) => Promise<boolean>;
}) {
  const [name, setName] = useState(master.name);
  const [tolerance, setTolerance] = useState(master.tolerance === null ? '' : String(master.tolerance));
  const [aliases, setAliases] = useState(master.aliases.join(', '));
  const [active, setActive] = useState(master.active);
  const [appliesTo, setAppliesTo] = useState<MasterAppliesTo>(parseMasterAppliesTo(master.appliesTo));
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      await api(token, `/api/colour/masters/${master.id}`, 'PUT', {
        name,
        active,
        tolerance: numberOrNull(tolerance),
        aliases: aliases.split(',').map((alias) => alias.trim()).filter(Boolean),
        appliesTo,
      });
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the colour');
    } finally {
      setSaving(false);
    }
  }

  return createPortal(
    <>
      <div className="colour-dialog-backdrop" onClick={onClose} aria-hidden="true" />
      <form className="colour-dialog" role="dialog" aria-modal="true" aria-label="Master colour" onSubmit={submit}>
        <h3>Edit master colour</h3>
        <label className="colour-dialog__field">
          <span>Name</span>
          <input className="settings-input" value={name} autoFocus maxLength={60} onChange={(e) => setName(e.target.value)} />
        </label>

        <div className="colour-dialog__measured">
          <span className="colour-swatch colour-swatch--big" style={{ background: master.hex }} />
          <div className="colour-dialog__row">
            <label className="colour-dialog__field">
              <span>L (lightness 0–100)</span>
              <input className="settings-input" value={master.lab[0].toFixed(2)} readOnly tabIndex={-1} />
            </label>
            <label className="colour-dialog__field">
              <span>a (green − / red +)</span>
              <input className="settings-input" value={master.lab[1].toFixed(2)} readOnly tabIndex={-1} />
            </label>
            <label className="colour-dialog__field">
              <span>b (blue − / yellow +)</span>
              <input className="settings-input" value={master.lab[2].toFixed(2)} readOnly tabIndex={-1} />
            </label>
            <label className="colour-dialog__field">
              <span>Hex</span>
              <input className="settings-input" value={master.hex} readOnly tabIndex={-1} />
            </label>
          </div>
        </div>
        <p className="colour-form__hint">
          Lab and hex are measured from the paint and cannot be edited.
          {master.samples > 1 ? ` This entry was built from ${master.samples} samples.` : null}
        </p>

        <label className="colour-dialog__field">
          <span>Tolerance ΔE (empty = the global tolerance)</span>
          <input className="settings-input" type="number" step="0.1" value={tolerance} onChange={(e) => setTolerance(e.target.value)} />
        </label>
        <label className="colour-dialog__field">
          <span>Other names (comma separated, e.g. the MES colour name)</span>
          <input className="settings-input" value={aliases} onChange={(e) => setAliases(e.target.value)} />
        </label>
        <label className="colour-dialog__field">
          <span>Used for</span>
          <select className="settings-input" value={appliesTo} onChange={(e) => setAppliesTo(e.target.value as MasterAppliesTo)}>
            {MASTER_APPLIES_TO.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="colour-dialog__check">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
          <span>Active — only active colours are used when identifying a colour</span>
        </label>
        {error ? (
          <p className="settings-modal__error" role="alert">
            {error}
          </p>
        ) : null}
        <div className="settings-modal__actions colour-dialog__actions">
          <button
            type="button"
            className="settings-btn settings-btn--ghost colour-masters__delete"
            disabled={saving || deleting}
            onClick={() => {
              void (async () => {
                setDeleting(true);
                setError('');
                try {
                  if (await onDelete(master)) onClose();
                } catch (err) {
                  setError(err instanceof Error ? err.message : 'Could not delete the colour');
                } finally {
                  setDeleting(false);
                }
              })();
            }}
          >
            {deleting ? 'Deleting…' : 'Delete'}
          </button>
          <button type="button" className="settings-btn settings-btn--ghost" onClick={onClose} disabled={deleting}>
            Cancel
          </button>
          <button type="submit" className="settings-btn settings-btn--primary" disabled={saving || deleting}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </>,
    document.body,
  );
}

export function ColourMasters({ token, masters, onChanged }: Props) {
  const [editing, setEditing] = useState<MasterColour | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const [toggling, setToggling] = useState<string | null>(null);
  const current = masters.find((master) => master.id === selected) ?? null;
  const activeCount = masters.filter((master) => master.active).length;

  async function remove(master: MasterColour): Promise<boolean> {
    if (!window.confirm(`Delete the master colour "${master.name}"? This cannot be undone.`)) return false;
    setError('');
    try {
      await api(token, `/api/colour/masters/${master.id}`, 'DELETE');
      setSelected((id) => (id === master.id ? null : id));
      onChanged();
      return true;
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not delete the colour';
      setError(message);
      throw err instanceof Error ? err : new Error(message);
    }
  }

  async function setActive(master: MasterColour, active: boolean) {
    setToggling(master.id);
    setError('');
    try {
      await api(token, `/api/colour/masters/${master.id}`, 'PUT', { active });
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not change the colour');
    } finally {
      setToggling(null);
    }
  }

  return (
    <div className="colour-masters">
      <div className="colour-masters__toolbar">
        <button type="button" className="settings-btn settings-btn--primary" disabled={!current} onClick={() => setEditing(current)}>
          Edit
        </button>
        <button type="button" className="settings-btn settings-btn--ghost" disabled={!current} onClick={() => current && void remove(current)}>
          Delete
        </button>
        <span className="colour-masters__count">
          {masters.length} colours · {activeCount} active
        </span>
      </div>
      <p className="colour-form__hint">
        A master is only a colour: name, measured Lab / hex values and a tolerance. The same name may be used more than once
        when Lab / hex differ (for example two Whites). Pearl or candy is detected separately from the grain. Only{' '}
        <b>active</b> colours are compared with the measured colour. <b>Used for</b> chooses Hood, Roof, or Both. To add one,
        load a test image on the left and use “Add to master colours”.
      </p>

      <div className="colour-masters__scroll">
        <table className="colour-table">
          <thead>
            <tr>
              <th title="Only active colours are used when identifying a colour">Active</th>
              <th>Name</th>
              <th />
              <th>Hex</th>
              <th title="Lightness: 0 = black, 100 = white">L</th>
              <th title="Green (negative) to red (positive)">a</th>
              <th title="Blue (negative) to yellow (positive)">b</th>
              <th title="Largest colour difference that still counts as this colour. — = the global tolerance">Tol ΔE</th>
              <th title="Hood, roof, or both inspections">Used for</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {masters.length === 0 ? (
              <tr>
                <td colSpan={10} className="colour-table__empty">
                  No master colours yet
                </td>
              </tr>
            ) : (
              masters.map((master) => (
                <tr
                  key={master.id}
                  className={[master.id === selected ? 'colour-table__row--selected' : '', master.active ? '' : 'colour-table__row--off']
                    .filter(Boolean)
                    .join(' ') || undefined}
                  onClick={() => setSelected(master.id)}
                  onDoubleClick={() => setEditing(master)}
                  title={master.aliases.length ? `Also known as: ${master.aliases.join(', ')}` : undefined}
                >
                  <td onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={master.active}
                      disabled={toggling === master.id}
                      aria-label={`${master.name} active`}
                      onChange={(e) => void setActive(master, e.target.checked)}
                    />
                  </td>
                  <td>{master.name}</td>
                  <td>
                    <span className="colour-swatch" style={{ background: master.hex }} />
                  </td>
                  <td>{master.hex}</td>
                  <td>{master.lab[0].toFixed(1)}</td>
                  <td>{master.lab[1].toFixed(1)}</td>
                  <td>{master.lab[2].toFixed(1)}</td>
                  <td>{master.tolerance === null ? '—' : master.tolerance}</td>
                  <td>{MASTER_APPLIES_TO.find((option) => option.value === parseMasterAppliesTo(master.appliesTo))?.label ?? 'Both'}</td>
                  <td className="colour-table__actions" onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      className="settings-btn settings-btn--ghost colour-masters__row-delete"
                      title={`Delete ${master.name}`}
                      aria-label={`Delete ${master.name}`}
                      onClick={() => void remove(master)}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <p className="colour-form__hint">
        <b>L, a, b</b> is how the colour is stored (CIE Lab, the way the eye sees colour): <b>L</b> lightness, 0 black to 100
        white; <b>a</b> green (−) to red (+); <b>b</b> blue (−) to yellow (+). <b>Tol ΔE</b> is how far a measured colour may
        differ from the master and still match; “—” uses the global tolerance. Lab and hex cannot be edited. Use{' '}
        <b>Delete</b> on a row (or in Edit) to remove a colour permanently.
      </p>

      {error ? (
        <p className="settings-modal__error" role="alert">
          {error}
        </p>
      ) : null}
      {editing ? (
        <MasterDialog
          token={token}
          master={editing}
          onClose={() => setEditing(null)}
          onSaved={onChanged}
          onDelete={remove}
        />
      ) : null}
    </div>
  );
}