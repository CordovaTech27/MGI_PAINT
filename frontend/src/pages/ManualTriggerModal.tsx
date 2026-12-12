import { FormEvent, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { InspectionRecord } from '../utils/inspections';

const TIMEOUT_MS = 15000;

interface DetailRow {
  id: number;
  key: string;
  value: string;
}

let nextRowId = 1;

function row(key = '', value = ''): DetailRow {
  return { id: nextRowId++, key, value };
}

/** Keys of the last trigger's simple extra details, so repeated fields only need values. */
function initialRows(latest: InspectionRecord | null): DetailRow[] {
  const keys = Object.entries(latest?.details ?? {})
    .filter(([, value]) => value === null || typeof value !== 'object')
    .map(([key]) => key);
  return keys.length ? keys.map((key) => row(key)) : [row()];
}

export function ManualTriggerModal({
  token,
  latest,
  onClose,
  onDone,
}: {
  token: string;
  latest: InspectionRecord | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [vin, setVin] = useState('');
  const [colour, setColour] = useState('');
  const [finish, setFinish] = useState('');
  const [rows, setRows] = useState<DetailRow[]>(() => initialRows(latest));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const vinRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    vinRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !submitting) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, submitting]);

  const setRow = (id: number, patch: Partial<DetailRow>) =>
    setRows((current) => current.map((item) => (item.id === id ? { ...item, ...patch } : item)));

  const missing = [
    !vin.trim() && 'VIN',
    !colour.trim() && 'colour',
    !finish.trim() && 'finish',
  ].filter(Boolean) as string[];

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (missing.length) {
      setError(`Fill in ${missing.join(', ')}`);
      return;
    }
    const details: Record<string, string> = {};
    for (const item of rows) {
      const key = item.key.trim();
      const value = item.value.trim();
      if (!key || !value) continue;
      if (['vin', 'colour', 'finish'].includes(key.toLowerCase()) || key in details) {
        setError(`Detail "${key}" is used twice`);
        return;
      }
      details[key] = value;
    }

    setSubmitting(true);
    setError('');
    try {
      const res = await fetch('/api/triggers/manual', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ vin: vin.trim(), colour: colour.trim(), finish: finish.trim(), ...details }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Trigger failed');
      onDone();
      onClose();
    } catch (err) {
      setError(
        err instanceof DOMException && err.name === 'TimeoutError'
          ? 'The backend did not answer the trigger'
          : err instanceof Error
            ? err.message
            : 'Trigger failed',
      );
      setSubmitting(false);
    }
  };

  return createPortal(
    <div className="trigger-modal" role="dialog" aria-modal="true" aria-label="Manual trigger">
      <form className="trigger-modal__panel" onSubmit={submit}>
        <header className="trigger-modal__header">
          <h2>Manual trigger</h2>
          <span>The frame is captured as soon as you press Capture.</span>
        </header>

        <label className="trigger-modal__field trigger-modal__field--vin">
          <span>VIN</span>
          <input
            ref={vinRef}
            value={vin}
            maxLength={40}
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => setVin(event.target.value.toUpperCase())}
          />
        </label>
        <div className="trigger-modal__pair">
          <label className="trigger-modal__field">
            <span>Expected colour</span>
            <input value={colour} maxLength={80} autoComplete="off" onChange={(event) => setColour(event.target.value)} />
          </label>
          <label className="trigger-modal__field">
            <span>Expected finish</span>
            <input value={finish} maxLength={80} autoComplete="off" onChange={(event) => setFinish(event.target.value)} />
          </label>
        </div>

        <div className="trigger-modal__details">
          <span className="trigger-modal__label">Other details (optional)</span>
          {rows.map((item) => (
            <div key={item.id} className="trigger-modal__row">
              <input
                placeholder="Name, e.g. model"
                value={item.key}
                maxLength={40}
                autoComplete="off"
                onChange={(event) => setRow(item.id, { key: event.target.value })}
              />
              <input
                placeholder="Value"
                value={item.value}
                maxLength={120}
                autoComplete="off"
                onChange={(event) => setRow(item.id, { value: event.target.value })}
              />
              <button
                type="button"
                className="trigger-modal__remove"
                aria-label="Remove detail"
                onClick={() => setRows((current) => current.filter((other) => other.id !== item.id))}
              >
                ×
              </button>
            </div>
          ))}
          <button type="button" className="trigger-modal__add" onClick={() => setRows((current) => [...current, row()])}>
            + Add detail
          </button>
        </div>

        {error ? <p className="trigger-modal__error">{error}</p> : null}

        <footer className="trigger-modal__footer">
          <button type="button" className="trigger-modal__button" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button type="submit" className="trigger-modal__button trigger-modal__button--primary" disabled={submitting}>
            {submitting ? 'Capturing…' : 'Capture'}
          </button>
        </footer>
      </form>
    </div>,
    document.body,
  );
}
