import { useEffect, useRef, useState } from 'react';
import {
  CAMERA_CONTROL_GROUPS,
  CameraControl,
  CameraControlField,
  CameraParamKey,
  CameraParamValue,
  CameraParams,
} from '../utils/cameraSettings';

const SLIDER_COMMIT_MS = 400;
const SLIDER_STEPS = 1000;

type Controls = Partial<Record<CameraParamKey, CameraControl>>;
type Commit = (key: CameraParamKey, value: CameraParamValue) => Promise<void>;

function decimalsFor(field: CameraControlField, control: CameraControl): number {
  return control.inc ? 0 : field.decimals ?? 2;
}

function format(value: number, decimals: number): string {
  return value.toFixed(decimals);
}

function toSlider(value: number, min: number, max: number, log: boolean): number {
  if (max <= min) return 0;
  const ratio = log && min > 0 ? Math.log(value / min) / Math.log(max / min) : (value - min) / (max - min);
  return Math.round(Math.min(Math.max(ratio, 0), 1) * SLIDER_STEPS);
}

function fromSlider(position: number, min: number, max: number, log: boolean): number {
  const ratio = position / SLIDER_STEPS;
  return log && min > 0 ? min * Math.pow(max / min, ratio) : min + ratio * (max - min);
}

function SavedMark({ saved }: { saved: boolean }) {
  return (
    <span
      className={`camera-control__saved${saved ? ' camera-control__saved--on' : ''}`}
      title={saved ? 'Saved: written to the camera every time it connects' : 'Not saved: camera keeps its own value'}
    />
  );
}

function NumberControl({
  field,
  control,
  disabled,
  onCommit,
}: {
  field: CameraControlField;
  control: CameraControl;
  disabled: boolean;
  onCommit: Commit;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const min = control.min ?? 0;
  const max = control.max ?? 0;
  const decimals = decimalsFor(field, control);
  const live = typeof control.value === 'number' ? control.value : min;
  const shown = draft ?? format(live, decimals);
  const numeric = draft !== null && Number.isFinite(Number(draft)) ? Number(draft) : live;

  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function commit(text: string) {
    window.clearTimeout(timer.current);
    const value = Number(text);
    if (text.trim() === '' || !Number.isFinite(value)) {
      setDraft(null);
      return;
    }
    const clamped = Math.min(Math.max(value, min), max);
    const rounded = Number(clamped.toFixed(decimals));
    if (rounded !== Number(format(live, decimals))) await onCommit(field.key, rounded);
    setDraft(null);
  }

  return (
    <div className="camera-control__number">
      <input
        type="range"
        className="camera-control__slider"
        min={0}
        max={SLIDER_STEPS}
        value={toSlider(numeric, min, max, Boolean(field.log))}
        disabled={disabled}
        onChange={(event) => {
          const text = format(fromSlider(Number(event.target.value), min, max, Boolean(field.log)), decimals);
          setDraft(text);
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => void commit(text), SLIDER_COMMIT_MS);
        }}
      />
      <input
        type="number"
        className="settings-input camera-control__input"
        value={shown}
        min={min}
        max={max}
        step={control.inc ?? 10 ** -decimals}
        disabled={disabled}
        title={`${format(min, decimals)} – ${format(max, decimals)}${field.unit ? ` ${field.unit}` : ''}`}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={(event) => void commit(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') void commit(event.currentTarget.value);
          if (event.key === 'Escape') setDraft(null);
        }}
      />
      <span className="camera-control__unit">{field.unit ?? ''}</span>
    </div>
  );
}

function ControlRow({
  field,
  controls,
  saved,
  disabled,
  onCommit,
}: {
  field: CameraControlField;
  controls: Controls;
  saved: CameraParams;
  disabled: boolean;
  onCommit: Commit;
}) {
  const control = controls[field.key];
  const isSaved = saved[field.key] !== undefined;
  const switchedOff = field.enabledBy ? controls[field.enabledBy]?.value === false : false;
  const autoMode = field.auto ? controls[field.auto]?.value : undefined;
  const autoOn = autoMode !== undefined && autoMode !== 'Off';
  const locked = disabled || !control || !control.writable || switchedOff || autoOn;

  let input;
  if (!control) {
    input = <span className="camera-control__missing">{disabled ? '—' : 'Not available'}</span>;
  } else if (field.kind === 'auto') {
    input = (
      <select
        className="settings-input camera-control__select"
        value={String(control.value)}
        disabled={locked}
        onChange={(event) => void onCommit(field.key, event.target.value)}
      >
        {(control.options ?? [String(control.value)]).map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    );
  } else if (field.kind === 'toggle') {
    input = (
      <label className="camera-control__toggle">
        <input
          type="checkbox"
          checked={control.value === true}
          disabled={locked}
          onChange={(event) => void onCommit(field.key, event.target.checked)}
        />
        <span>{control.value === true ? 'On' : 'Off'}</span>
      </label>
    );
  } else {
    input = <NumberControl field={field} control={control} disabled={locked} onCommit={onCommit} />;
  }

  return (
    <div
      className={`camera-control${locked ? ' camera-control--locked' : ''}`}
      title={autoOn ? `Set by ${String(autoMode).toLowerCase()} auto` : undefined}
    >
      <span className="camera-control__label">
        <SavedMark saved={isSaved} />
        {field.label}
      </span>
      {input}
    </div>
  );
}

export function CameraControls({
  controls,
  saved,
  disabled,
  onCommit,
  extra,
}: {
  controls: Controls;
  saved: CameraParams;
  disabled: boolean;
  onCommit: Commit;
  /** Extra read-only rows appended to the last group. */
  extra?: { label: string; value: string | null }[];
}) {
  return (
    <div className="settings-camera__columns">
      {CAMERA_CONTROL_GROUPS.map((group, index) => (
        <div key={group.title} className="settings-group">
          <h3 className="settings-group__title">{group.title}</h3>
          {group.fields.map((field) => (
            <ControlRow
              key={field.key}
              field={field}
              controls={controls}
              saved={saved}
              disabled={disabled}
              onCommit={onCommit}
            />
          ))}
          {index === CAMERA_CONTROL_GROUPS.length - 1
            ? extra?.map((row) => (
                <div key={row.label} className="settings-value">
                  <span className="settings-value__label">{row.label}</span>
                  <span className="settings-value__value">{row.value ?? '—'}</span>
                </div>
              ))
            : null}
        </div>
      ))}
    </div>
  );
}
