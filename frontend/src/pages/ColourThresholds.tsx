import { NumberInput } from '../components/NumberInput';
import { ColourSettings, SETTING_GROUPS } from '../utils/colour';

interface Props {
  draft: ColourSettings;
  onChange: (next: ColourSettings) => void;
  disabled?: boolean;
}

/** Inspection parameters matching hood_colour_test. Every change is a draft until saved. */
export function ColourThresholds({ draft, onChange, disabled }: Props) {
  return (
    <div className="colour-form">
      <fieldset className="colour-form__group">
        <legend>ROI Mode</legend>
        <label className="colour-form__check">
          <input
            type="checkbox"
            checked={draft.autoRoiAroundGlare}
            disabled={disabled}
            onChange={(event) => onChange({ ...draft, autoRoiAroundGlare: event.target.checked })}
          />
          <span>Auto-place ROIs around red glare (off = default upper-hood grid)</span>
        </label>
      </fieldset>

      {SETTING_GROUPS.map((group) => (
        <fieldset key={group.title} className="colour-form__group">
          <legend>{group.title}</legend>
          {group.fields.map((field) => (
            <label key={field.key} className="colour-form__field" title={field.hint}>
              <span className="colour-form__label">{field.label}</span>
              <NumberInput
                value={draft[field.key]}
                min={field.min}
                max={field.max}
                step={field.step}
                disabled={disabled}
                onChange={(value) => onChange({ ...draft, [field.key]: value })}
              />
              <span className="colour-form__hint">{field.hint}</span>
            </label>
          ))}
          <label
            className="colour-form__field"
            title="Comma-separated master name keywords that trigger the Pearl / Candy finish check (e.g. white)."
          >
            <span className="colour-form__label">Finish check for (masters)</span>
            <input
              type="text"
              className="settings-input"
              value={draft.finishMasters}
              disabled={disabled}
              onChange={(event) => onChange({ ...draft, finishMasters: event.target.value })}
            />
            <span className="colour-form__hint">
              Pearl / Candy is checked only when the matched master name contains one of these words (default: white).
            </span>
          </label>
        </fieldset>
      ))}
    </div>
  );
}
