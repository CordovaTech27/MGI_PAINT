import { FormEvent, Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { PageBackground } from '../components/PageBackground';
import './ConfigurationPage.css';

const STORAGE_KEY = 'mgi-paint-vehicle-recipes';
const OTHER = '__other__';

interface VehicleRecipe {
  id: string;
  model: string;
  variant: string;
  vsn: string;
}

const SEED_ROWS: { model: string; variant: string; vsn: string }[] = [
  { model: 'WINDSOR', variant: 'LV0 Minus', vsn: '4101' },
  { model: 'WINDSOR', variant: 'LV0', vsn: '4102' },
  { model: 'WINDSOR', variant: 'LV1', vsn: '4103' },
  { model: 'WINDSOR', variant: 'LV2', vsn: '4116' },
  { model: 'WINDSOR', variant: 'LV2', vsn: '4105' },
  { model: 'WINDSOR', variant: 'LV1 Plus', vsn: '4104' },
  { model: 'WINDSOR', variant: 'LV3', vsn: '4106' },
  { model: 'Tomohawk', variant: '7 setaer EV LV1', vsn: '7001' },
  { model: 'Tomohawk', variant: '5 setaer EV LV2', vsn: '7002' },
  { model: 'Tomohawk', variant: '7 setaer EV LV2', vsn: '7003' },
  { model: 'Tomohawk', variant: '5 setaer EV LV3', vsn: '7004' },
  { model: 'Tomohawk', variant: '7 setaer EV LV3', vsn: '7005' },
  { model: 'Tomohawk', variant: '7 setaer PHEV LV1', vsn: '7006' },
  { model: 'Tomohawk', variant: '7 setaer PHEV LV2', vsn: '7007' },
  { model: 'Tomohawk', variant: '7 setaer PHEV LV3', vsn: '7008' },
  { model: 'Hector', variant: 'MY25-5S-LV0-PET-6MT-1Tone', vsn: '6001' },
  { model: 'Hector', variant: 'MY25-6S-LV0-DSL-6MT-1Tone-D', vsn: '6006' },
  { model: 'Hector', variant: 'MY25-7S-LV0-DSL-6MT-1Tone-D', vsn: '6007' },
  { model: 'Hector', variant: 'MY25-6S-LV0-DSL-6MT-1Tone-N', vsn: '6008' },
  { model: 'Hector', variant: 'MY25-7S-LV0-DSL-6MT-1Tone-N', vsn: '6009' },
  { model: 'Hector', variant: 'MY25-5S-LV1 Plus-PET-6MT-1Tone', vsn: '6012' },
  { model: 'Hector', variant: 'MY25-5S-LV1 Plus-PET-CVT-1Tone', vsn: '6013' },
  { model: 'Hector', variant: 'MY25-7S-LV1 Plus-DSL-6MT-1Tone', vsn: '6014' },
  { model: 'Hector', variant: 'MY25-7S-LV1 Plus-PET-6MT-1Tone', vsn: '6015' },
  { model: 'Hector', variant: 'MY25-7S-LV1 Plus-PET-CVT-1Tone', vsn: '6016' },
  { model: 'Hector', variant: 'MY25-7S-LV2 Minus-DSL-6MT-1Tone', vsn: '6022' },
  { model: 'Hector', variant: 'MY25-5S-LV2 Minus-PET-6MT-1Tone', vsn: '6023' },
  { model: 'Hector', variant: 'MY25-7S-LV2 Minus-PET-6MT-1Tone', vsn: '6024' },
  { model: 'Hector', variant: 'MY25-5S-LV2 Minus-PET-CVT-1Tone', vsn: '6025' },
  { model: 'Hector', variant: 'MY25-7S-LV2 Minus-PET-CVT-1Tone', vsn: '6026' },
  { model: 'Hector', variant: 'MY25-5S-LV3MIN-N15T-6MT-1Tone', vsn: '6031' },
  { model: 'Hector', variant: 'MY25-7S-LV3MIN-PET-6MT-1Tone', vsn: '6033' },
  { model: 'Hector', variant: 'MY25-5S-LV3MIN-PET-CVT-1Tone', vsn: '6034' },
  { model: 'Hector', variant: 'MY25-6S-LV3MIN-PET-CVT-1Tone', vsn: '6035' },
  { model: 'Hector', variant: 'MY25-7S-LV3MIN-PET-CVT-1Tone', vsn: '6036' },
  { model: 'Hector', variant: 'MY25-5S-LV3MIN-DSL-6MT-1Tone', vsn: '6037' },
  { model: 'Hector', variant: 'MY25-7S-LV3MIN-DSL-6MT-1Tone', vsn: '6039' },
  { model: 'Hector', variant: 'MY25-5S-LV3MIN-DSL-6MT-1Tone_B', vsn: '6040' },
  { model: 'Hector', variant: 'MY25-7S-LV3MIN-DSL-6MT-1Tone_B', vsn: '6042' },
  { model: 'Hector', variant: 'MY25-5S-LV3MIN-PET-CVT-1Tone_B', vsn: '6043' },
  { model: 'Hector', variant: 'MY25-7S-LV3MIN-PET-CVT-1Tone_B', vsn: '6044' },
  { model: 'Hector', variant: 'MY25-5S-LV3-DSL-6MT-1Tone', vsn: '6051' },
  { model: 'Hector', variant: 'MY25-7S-LV3-DSL-6MT-1Tone', vsn: '6053' },
  { model: 'Hector', variant: 'MY25-5S-LV4-PET-CVT-1Tone_N', vsn: '6061' },
  { model: 'Hector', variant: 'MY25-6S-LV4-PET-CVT-1Tone_N', vsn: '6062' },
  { model: 'Hector', variant: 'MY25-7S-LV4-PET-CVT-1Tone_N', vsn: '6063' },
  { model: 'Hector', variant: 'MY25-5S-LV4-PET-CVT-1Tone_D', vsn: '6064' },
  { model: 'Hector', variant: 'MY25-6S-LV4-PET-CVT-1Tone_D', vsn: '6065' },
  { model: 'Hector', variant: 'MY25-7S-LV4-PET-CVT-1Tone_D', vsn: '6066' },
  { model: 'Hector', variant: 'MY25-5S-LV4-PET-CVT-N_B', vsn: '6067' },
  { model: 'Hector', variant: 'MY25-5S-LV4-PET-CVT-D_B', vsn: '6068' },
  { model: 'Hector', variant: 'MY25-5S-LV4-PET-CVT-N_S', vsn: '6069' },
  { model: 'Hector', variant: 'MY25-5S-LV4-PET-CVT-D_S', vsn: '6070' },
  { model: 'Majestor', variant: 'LV3, 4-WD, 7-S', vsn: '1432' },
  { model: 'Majestor', variant: 'LV4, 4-WD, 6-S', vsn: '1434' },
  { model: 'Majestor', variant: 'LV4, 4-WD, 7-S', vsn: '1435' },
  { model: 'Majestor', variant: 'LV4, 2-WD, 6-S', vsn: '1436' },
  { model: 'Majestor', variant: 'LV3, 2-WD, 7-S', vsn: '1433' },
  { model: 'Majestor', variant: 'LV4, 2-WD, 7-S', vsn: '1437' },
  { model: 'M9', variant: 'Flagship 7-S', vsn: '5502' },
];

function recipeKey(model: string, vsn: string): string {
  return `${model.trim().toLowerCase()}|${vsn.trim().toLowerCase()}`;
}

function seedRecipes(): VehicleRecipe[] {
  return SEED_ROWS.map((row) => ({
    id: recipeKey(row.model, row.vsn),
    model: row.model,
    variant: row.variant,
    vsn: row.vsn,
  }));
}

function readStoredRecipes(): VehicleRecipe[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is VehicleRecipe =>
        !!item &&
        typeof item === 'object' &&
        typeof item.id === 'string' &&
        typeof item.model === 'string' &&
        typeof item.variant === 'string' &&
        typeof item.vsn === 'string',
    );
  } catch {
    return [];
  }
}

function loadRecipes(): VehicleRecipe[] {
  const seed = seedRecipes();
  const seedKeys = new Set(seed.map((recipe) => recipeKey(recipe.model, recipe.vsn)));
  const extras = readStoredRecipes().filter(
    (recipe) => !seedKeys.has(recipeKey(recipe.model, recipe.vsn)),
  );
  return [...seed, ...extras];
}

function uniqueValues(recipes: VehicleRecipe[], key: 'model' | 'variant'): string[] {
  const seen = new Map<string, string>();
  for (const recipe of recipes) {
    const value = recipe[key].trim();
    if (!value) continue;
    const lookup = value.toLowerCase();
    if (!seen.has(lookup)) seen.set(lookup, value);
  }
  return [...seen.values()];
}

function variantsForModel(recipes: VehicleRecipe[], model: string): string[] {
  const key = model.trim().toLowerCase();
  if (!key) return [];
  return uniqueValues(
    recipes.filter((recipe) => recipe.model.toLowerCase() === key),
    'variant',
  );
}

interface ModelGroup {
  model: string;
  variants: { variant: string; recipes: VehicleRecipe[] }[];
}

function groupRecipes(recipes: VehicleRecipe[]): ModelGroup[] {
  const models = new Map<
    string,
    { label: string; variants: Map<string, { label: string; recipes: VehicleRecipe[] }> }
  >();

  for (const recipe of recipes) {
    const modelKey = recipe.model.toLowerCase();
    const variantKey = recipe.variant.toLowerCase();
    let model = models.get(modelKey);
    if (!model) {
      model = { label: recipe.model, variants: new Map() };
      models.set(modelKey, model);
    }
    let variant = model.variants.get(variantKey);
    if (!variant) {
      variant = { label: recipe.variant, recipes: [] };
      model.variants.set(variantKey, variant);
    }
    variant.recipes.push(recipe);
  }

  return [...models.values()].map((model) => ({
    model: model.label,
    variants: [...model.variants.values()].map((variant) => ({
      variant: variant.label,
      recipes: variant.recipes,
    })),
  }));
}

function resolveChoice(choice: string, other: string, existing: string[]): string {
  const typed = (choice === OTHER ? other : choice).trim();
  if (!typed) return '';
  const match = existing.find((value) => value.toLowerCase() === typed.toLowerCase());
  return match ?? typed;
}

function matchesQuery(value: string, query: string): boolean {
  return value.toLowerCase().includes(query.toLowerCase());
}

function newId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `recipe-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function ConfigurationPage() {
  const [recipes, setRecipes] = useState<VehicleRecipe[]>(() => loadRecipes());
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [modelChoice, setModelChoice] = useState('');
  const [modelOther, setModelOther] = useState('');
  const [variantChoice, setVariantChoice] = useState('');
  const [variantOther, setVariantOther] = useState('');
  const [vsn, setVsn] = useState('');
  const [error, setError] = useState('');
  const [searchText, setSearchText] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const tableWrapRef = useRef<HTMLDivElement>(null);

  const models = useMemo(() => uniqueValues(recipes, 'model'), [recipes]);
  const groups = useMemo(() => groupRecipes(recipes), [recipes]);
  const visibleGroups = useMemo(() => {
    const query = searchQuery.trim();
    if (!query) return groups;

    return groups
      .map((modelGroup) => {
        const modelHit = matchesQuery(modelGroup.model, query);
        const variants = modelGroup.variants
          .map((variantGroup) => {
            const variantHit = matchesQuery(variantGroup.variant, query);
            const visibleRecipes =
              modelHit || variantHit
                ? variantGroup.recipes
                : variantGroup.recipes.filter((recipe) => matchesQuery(recipe.vsn, query));
            return { ...variantGroup, recipes: visibleRecipes };
          })
          .filter((variantGroup) => variantGroup.recipes.length > 0);
        return { ...modelGroup, variants };
      })
      .filter((modelGroup) => modelGroup.variants.length > 0);
  }, [groups, searchQuery]);
  const selectedModel = resolveChoice(modelChoice, modelOther, models);
  const modelVariants = useMemo(
    () => variantsForModel(recipes, selectedModel),
    [recipes, selectedModel],
  );

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(recipes));
  }, [recipes]);

  useEffect(() => {
    if (!searchQuery) return;
    const hit = tableWrapRef.current?.querySelector('.is-hit');
    if (hit instanceof HTMLElement) {
      hit.scrollIntoView({ block: 'nearest' });
    }
  }, [searchQuery, groups]);

  function runSearch(event?: FormEvent) {
    event?.preventDefault();
    setSearchQuery(searchText.trim());
  }

  useEffect(() => {
    if (!modalOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeModal();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [modalOpen]);

  function closeModal() {
    setModalOpen(false);
    setEditingId(null);
    setError('');
  }

  function keepVariantForModel(nextModel: string) {
    if (!nextModel) {
      setVariantChoice('');
      setVariantOther('');
      return;
    }
    if (variantChoice === OTHER || !variantChoice) return;
    const allowed = variantsForModel(recipes, nextModel);
    const stillValid = allowed.some((value) => value.toLowerCase() === variantChoice.toLowerCase());
    if (!stillValid) {
      setVariantChoice('');
      setVariantOther('');
    }
  }

  function handleModelChoice(next: string) {
    setModelChoice(next);
    keepVariantForModel(resolveChoice(next, next === OTHER ? modelOther : '', models));
  }

  function handleModelOther(next: string) {
    setModelOther(next);
    keepVariantForModel(resolveChoice(OTHER, next, models));
  }

  function openAdd() {
    setEditingId(null);
    setModelChoice('');
    setModelOther('');
    setVariantChoice('');
    setVariantOther('');
    setVsn('');
    setError('');
    setModalOpen(true);
  }

  function openEdit(recipe: VehicleRecipe) {
    setEditingId(recipe.id);
    setModelChoice(recipe.model);
    setModelOther('');
    setVariantChoice(recipe.variant);
    setVariantOther('');
    setVsn(recipe.vsn);
    setError('');
    setModalOpen(true);
  }

  function handleSave(event?: FormEvent) {
    event?.preventDefault();

    const model = selectedModel;
    const variant = resolveChoice(variantChoice, variantOther, modelVariants);
    const nextVsn = vsn.trim().toUpperCase();

    if (!modelChoice) {
      setError('Select a model');
      return;
    }
    if (!model) {
      setError('Enter a model');
      return;
    }
    if (!variantChoice) {
      setError('Select a variant');
      return;
    }
    if (!variant) {
      setError('Enter a variant');
      return;
    }
    if (!nextVsn) {
      setError('VSN code is required');
      return;
    }

    const duplicate = recipes.some(
      (recipe) =>
        recipe.id !== editingId &&
        recipe.model.toLowerCase() === model.toLowerCase() &&
        recipe.vsn.toLowerCase() === nextVsn.toLowerCase(),
    );
    if (duplicate) {
      setError('This VSN code is already used for this model');
      return;
    }

    const next: VehicleRecipe = {
      id: editingId ?? newId(),
      model,
      variant,
      vsn: nextVsn,
    };

    setRecipes((current) =>
      editingId ? current.map((recipe) => (recipe.id === editingId ? next : recipe)) : [...current, next],
    );
    closeModal();
  }

  return (
    <PageBackground>
      <div className="config-page">
        <section className="config-card">
          <h2 className="config-card__title">Vehicle Info</h2>
          <form className="config-search" onSubmit={runSearch}>
            <input
              type="search"
              className="config-search__input"
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              placeholder="Search model, variant, or VSN"
              aria-label="Search vehicle info"
            />
            <button type="submit" className="config-search__btn">
              Search
            </button>
          </form>
          {searchQuery && !recipes.some((recipe) =>
            matchesQuery(recipe.model, searchQuery) ||
            matchesQuery(recipe.variant, searchQuery) ||
            matchesQuery(recipe.vsn, searchQuery),
          ) ? (
            <p className="config-search__empty">No matching row.</p>
          ) : null}
          <div className="config-card__body">
          {groups.length === 0 ? (
            <p className="config-empty">No vehicles added yet.</p>
          ) : visibleGroups.length === 0 ? null : (
            <div className="config-table-wrap" ref={tableWrapRef}>
              <table className="config-table">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Variant</th>
                    <th>VSN Code</th>
                    <th className="config-table__action" />
                  </tr>
                </thead>
                <tbody>
                  {visibleGroups.map((modelGroup) => {
                    const modelRows = modelGroup.variants.reduce(
                      (count, variantGroup) => count + variantGroup.recipes.length,
                      0,
                    );

                    return (
                      <Fragment key={modelGroup.model}>
                        {modelGroup.variants.map((variantGroup, variantIndex) =>
                          variantGroup.recipes.map((recipe, recipeIndex) => {
                            const query = searchQuery;
                            const modelHit = !!query && matchesQuery(modelGroup.model, query);
                            const variantHit =
                              !!query &&
                              (modelHit ||
                                matchesQuery(variantGroup.variant, query) ||
                                variantGroup.recipes.some((item) => matchesQuery(item.vsn, query)));
                            const rowHit =
                              !!query &&
                              (modelHit ||
                                matchesQuery(variantGroup.variant, query) ||
                                matchesQuery(recipe.vsn, query));
                            return (
                              <tr key={recipe.id}>
                                {variantIndex === 0 && recipeIndex === 0 && (
                                  <td
                                    className={`config-table__model${modelHit ? ' is-hit' : ''}`}
                                    rowSpan={modelRows}
                                  >
                                    {modelGroup.model}
                                  </td>
                                )}
                                {recipeIndex === 0 && (
                                  <td
                                    className={`config-table__variant${variantHit ? ' is-hit' : ''}`}
                                    rowSpan={variantGroup.recipes.length}
                                  >
                                    {variantGroup.variant}
                                  </td>
                                )}
                                <td className={`config-table__vsn${rowHit ? ' is-hit' : ''}`}>{recipe.vsn}</td>
                                <td className={`config-table__action${rowHit ? ' is-hit' : ''}`}>
                                  <button type="button" className="config-edit" onClick={() => openEdit(recipe)}>
                                    Edit
                                  </button>
                                </td>
                              </tr>
                            );
                          }),
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          </div>

          <button type="button" className="config-add" onClick={openAdd}>
            Add row
          </button>
        </section>

        <section className="config-card config-card--reserved" aria-label="Configuration section 2" />
        <section className="config-card config-card--reserved" aria-label="Configuration section 3" />
      </div>

      {modalOpen && (
        <>
          <div className="config-modal-backdrop" onClick={closeModal} aria-hidden="true" />
          <div
            className="config-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="vehicle-recipe-title"
          >
            <h2 id="vehicle-recipe-title" className="config-modal__title">
              {editingId ? 'Edit vehicle' : 'Add vehicle'}
            </h2>

            <form className="config-modal__form" onSubmit={handleSave}>
              <ChoiceField
                id="vehicle-model"
                label="Model"
                placeholder="Select model"
                options={models}
                choice={modelChoice}
                otherValue={modelOther}
                onChoice={handleModelChoice}
                onOther={handleModelOther}
                autoFocus
              />
              <ChoiceField
                id="vehicle-variant"
                label="Variant"
                placeholder={selectedModel ? 'Select variant' : 'Select a model first'}
                options={modelVariants}
                choice={variantChoice}
                otherValue={variantOther}
                onChoice={setVariantChoice}
                onOther={setVariantOther}
                disabled={!selectedModel}
              />

              <label className="config-field__label" htmlFor="vehicle-vsn">
                VSN Code
              </label>
              <input
                id="vehicle-vsn"
                type="text"
                className="config-field__input config-field__input--code"
                value={vsn}
                onChange={(event) => setVsn(event.target.value.toUpperCase())}
                placeholder="Enter VSN code"
                maxLength={32}
                autoComplete="off"
              />

              {error ? (
                <p className="config-modal__error" role="alert">
                  {error}
                </p>
              ) : null}

              <div className="config-modal__actions">
                <button type="button" className="config-btn config-btn--ghost" onClick={closeModal}>
                  Cancel
                </button>
                <button type="submit" className="config-btn config-btn--primary">
                  {editingId ? 'Save' : 'Add'}
                </button>
              </div>
            </form>
          </div>
        </>
      )}
    </PageBackground>
  );
}

function ChoiceField({
  id,
  label,
  placeholder,
  options,
  choice,
  otherValue,
  onChoice,
  onOther,
  autoFocus,
  disabled,
}: {
  id: string;
  label: string;
  placeholder: string;
  options: string[];
  choice: string;
  otherValue: string;
  onChoice: (value: string) => void;
  onOther: (value: string) => void;
  autoFocus?: boolean;
  disabled?: boolean;
}) {
  const otherId = `${id}-other`;
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const selectedLabel = choice === OTHER ? 'Other' : choice;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, [open]);

  function pick(value: string) {
    onChoice(value);
    setOpen(false);
  }

  return (
    <div className="config-field">
      <label className="config-field__label" htmlFor={id}>
        {label}
      </label>
      <div className="config-select-wrap" ref={rootRef}>
        <button
          id={id}
          type="button"
          className={`config-field__input config-select${selectedLabel ? '' : ' config-select--empty'}`}
          aria-haspopup="listbox"
          aria-expanded={open}
          disabled={disabled}
          autoFocus={autoFocus}
          onClick={() => {
            if (!disabled) setOpen((current) => !current);
          }}
        >
          {selectedLabel || placeholder}
        </button>
        {open && (
          <ul className="config-select__menu" role="listbox" aria-labelledby={id}>
            {options.map((option) => (
              <li key={option}>
                <button
                  type="button"
                  role="option"
                  aria-selected={choice === option}
                  className={`config-select__option${choice === option ? ' is-selected' : ''}`}
                  onClick={() => pick(option)}
                >
                  {option}
                </button>
              </li>
            ))}
            <li>
              <button
                type="button"
                role="option"
                aria-selected={choice === OTHER}
                className={`config-select__option${choice === OTHER ? ' is-selected' : ''}`}
                onClick={() => pick(OTHER)}
              >
                Other
              </button>
            </li>
          </ul>
        )}
      </div>
      {choice === OTHER && (
        <input
          id={otherId}
          type="text"
          className="config-field__input"
          value={otherValue}
          onChange={(event) => onOther(event.target.value)}
          placeholder={`Enter ${label.toLowerCase()}`}
          autoComplete="off"
          autoFocus
        />
      )}
    </div>
  );
}
