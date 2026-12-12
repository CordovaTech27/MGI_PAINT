import { NumberInput } from '../components/NumberInput';
import { POSITIONS, Position } from '../utils/colour';
import { ModelRoiSettings as ModelRoiConfig, VehicleModel } from '../utils/modelRoi';

interface Props {
  draft: ModelRoiConfig;
  onChange: (next: ModelRoiConfig) => void;
  selected: string;
  onSelectedChange: (name: VehicleModel) => void;
  disabled?: boolean;
}

const percent = (value: number) => Math.round(value * 10000) / 100;
const fromPercent = (value: number) => Math.min(99.9, Math.max(0.1, value)) / 100;
const radiusFromPercent = (value: number) => Math.min(50, Math.max(0.5, value)) / 100;

/** Numeric editor for default + per-model hood/roof ROIs (shared draft with the image tester). */
export function ModelRoiSettings({ draft, onChange, selected, onSelectedChange, disabled }: Props) {
  const model = draft.models[selected];
  const activeCircles = model?.useDefault ? draft.default : model?.circles;

  function setDefaultCircle(position: Position, patch: Partial<{ cx: number; cy: number; r: number }>) {
    onChange({
      ...draft,
      default: { ...draft.default, [position]: { ...draft.default[position], ...patch } },
    });
  }

  function setModelCircle(position: Position, patch: Partial<{ cx: number; cy: number; r: number }>) {
    if (!model) return;
    onChange({
      ...draft,
      models: {
        ...draft.models,
        [selected]: {
          ...model,
          useDefault: false,
          circles: { ...model.circles, [position]: { ...model.circles[position], ...patch } },
        },
      },
    });
  }

  function setUseDefault(useDefault: boolean) {
    if (!model) return;
    onChange({
      ...draft,
      models: {
        ...draft.models,
        [selected]: { ...model, useDefault },
      },
    });
  }

  return (
    <div className="colour-form model-roi">
      <p className="colour-form__hint">
        {draft.note ||
          'Live colour checks still use Colour setup circles / Default ROI. Model ROIs are stored for MES.'}
        {' '}
        Place circles on the loaded image (left) after choosing Default or a model.
      </p>

      <fieldset className="colour-form__group">
        <legend>Default ROI</legend>
        <CircleTable circles={draft.default} disabled={disabled} onChange={setDefaultCircle} />
      </fieldset>

      <fieldset className="colour-form__group">
        <legend>Model</legend>
        <div className="model-roi__models" role="tablist">
          {draft.modelNames.map((name) => (
            <button
              key={name}
              type="button"
              role="tab"
              className={selected === name ? 'is-on' : ''}
              aria-selected={selected === name}
              onClick={() => onSelectedChange(name as VehicleModel)}
            >
              {name}
              {draft.models[name]?.useDefault ? '' : ' · own'}
            </button>
          ))}
        </div>

        {model ? (
          <>
            <label className="colour-form__check" style={{ marginTop: 12 }}>
              <input
                type="checkbox"
                checked={model.useDefault}
                disabled={disabled}
                onChange={(event) => setUseDefault(event.target.checked)}
              />
              <span>Follow default ROI for {selected}</span>
            </label>
            <p className="colour-form__hint">
              {model.useDefault
                ? `${selected} will use the default hood/roof circles. Editing on the image while this model is selected turns on its own ROI.`
                : `${selected} uses its own hood/roof circles.`}
            </p>
            <CircleTable
              circles={activeCircles ?? draft.default}
              disabled={disabled || model.useDefault}
              onChange={setModelCircle}
            />
          </>
        ) : null}
      </fieldset>
    </div>
  );
}

function CircleTable({
  circles,
  disabled,
  onChange,
}: {
  circles: Record<Position, { cx: number; cy: number; r: number }>;
  disabled?: boolean;
  onChange: (position: Position, patch: Partial<{ cx: number; cy: number; r: number }>) => void;
}) {
  return (
    <table className="colour-form__circles">
      <thead>
        <tr>
          <th />
          <th>Centre X %</th>
          <th>Centre Y %</th>
          <th>Radius %</th>
        </tr>
      </thead>
      <tbody>
        {POSITIONS.map(({ name, label }) => (
          <tr key={name}>
            <th scope="row">{label}</th>
            <td>
              <NumberInput
                value={percent(circles[name].cx)}
                min={0.1}
                max={99.9}
                step={0.1}
                disabled={disabled}
                onChange={(value) => onChange(name, { cx: fromPercent(value) })}
              />
            </td>
            <td>
              <NumberInput
                value={percent(circles[name].cy)}
                min={0.1}
                max={99.9}
                step={0.1}
                disabled={disabled}
                onChange={(value) => onChange(name, { cy: fromPercent(value) })}
              />
            </td>
            <td>
              <NumberInput
                value={percent(circles[name].r)}
                min={0.5}
                max={50}
                step={0.1}
                disabled={disabled}
                onChange={(value) => onChange(name, { r: radiusFromPercent(value) })}
              />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
