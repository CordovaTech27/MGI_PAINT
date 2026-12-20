import { CSSProperties, FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';

interface Mapping {
  id: string;
  code: string;
  traceId: string;
  sampleTraceId: string;
  digits: number[];
  colour: string;
  finish?: string;
  displayColour?: string;
  dualTone: boolean;
  roofColour: string;
  roofFinish?: string;
  displayRoofColour?: string;
  active?: boolean;
}

interface ModelMapping {
  id: string;
  code: string;
  sampleTraceId: string;
  digits: number[];
  model: string;
}

interface Master {
  name: string;
  active?: boolean;
}

interface Reference {
  sampleTraceId: string;
  digits: number[];
  modelDigits: number[];
}

interface ExcelRow {
  traceId: string;
  colour: string;
  model: string;
  dualTone: boolean;
  roofColour: string;
}

function matchName(value: string, options: string[]): string {
  const key = value.trim().toLowerCase();
  if (!key) return '';
  return options.find((item) => item.trim().toLowerCase() === key) || '';
}

function plainWhite(name: string): boolean {
  const key = name.trim().toLowerCase();
  return Boolean(key) && key.includes('white') && !key.includes('pearl') && !key.includes('candy');
}

function whiteFinish(name: string, finish = ''): 'Pearl' | 'Candy' | '' {
  const chosen = finish.trim().toLowerCase();
  if (chosen === 'pearl') return 'Pearl';
  if (chosen === 'candy') return 'Candy';
  const key = name.trim().toLowerCase().replace(/\s+/g, ' ');
  if (key === 'pearl white' || key === 'pearlwhite') return 'Pearl';
  if (key === 'candy white' || key === 'candywhite') return 'Candy';
  return '';
}

function masterWhite(name: string, options: string[]): string {
  const finish = whiteFinish(name);
  if (!finish) return name;
  return matchName('White', options) || (options.some((item) => plainWhite(item)) ? options.find((item) => plainWhite(item)) || name : 'White');
}

function shownPaint(colour: string, finish = ''): string {
  const chosen = whiteFinish(colour, finish);
  if (chosen && plainWhite(colour)) return colour.trim().toLowerCase() === 'white' ? `${chosen} White` : `${chosen} ${colour.trim()}`;
  if (chosen && whiteFinish(colour)) return `${chosen} White`;
  return colour;
}

const DEFAULT_SAMPLE = 'ABBE2510A06384SB000B';
const DEFAULT_DIGITS = [15, 16];
const DEFAULT_MODEL_DIGITS = [3, 4];
const DEFAULT_ROOF = 'Starry Black';
const MAX_DIGITS = 8;

function cleanTrace(raw: string): string {
  return raw.replace(/[\s-]/g, '').toUpperCase();
}

function charAtDigit(traceId: string, digit: number): string {
  if (!digit || digit < 1 || digit > traceId.length) return '';
  return traceId[digit - 1] || '';
}

function sampleForCode(sample: string, digits: number[], code: string): string {
  const chars = cleanTrace(sample).split('');
  digits.forEach((digit, index) => {
    const next = code[index];
    if (!next || digit < 1) return;
    while (chars.length < digit) chars.push('0');
    chars[digit - 1] = next;
  });
  return chars.join('');
}

function HighlightedTraceId({
  value,
  colourDigits = [],
  modelDigits = [],
  compact = false,
}: {
  value: string;
  colourDigits?: number[];
  modelDigits?: number[];
  compact?: boolean;
}) {
  const colour = new Set(colourDigits.filter((digit) => digit > 0));
  const model = new Set(modelDigits.filter((digit) => digit > 0));
  if (!value) return <p className="settings-modal__help">Enter a TraceID to preview the selected digits.</p>;
  return (
    <p className={`trace-ref-full${compact ? ' trace-ref-full--table' : ''}`} aria-label="Full TraceID">
      {value.split('').map((char, index) => {
        const digit = index + 1;
        const classes = [
          colour.has(digit) ? 'trace-ref-full__on' : '',
          model.has(digit) ? 'trace-ref-full__model' : '',
        ]
          .filter(Boolean)
          .join(' ');
        return (
          <span key={`full-${digit}`} className={classes || undefined}>
            {char}
          </span>
        );
      })}
    </p>
  );
}

function ColourSelect({
  value,
  options,
  disabled,
  placeholder,
  emptyLabel,
  onChange,
}: {
  value: string;
  options: string[];
  disabled: boolean;
  placeholder: string;
  emptyLabel: string;
  onChange: (next: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const [menuStyle, setMenuStyle] = useState<CSSProperties>({});

  useEffect(() => {
    if (!open) return;
    const place = () => {
      const rect = buttonRef.current?.getBoundingClientRect();
      if (!rect) return;
      setMenuStyle({
        position: 'fixed',
        left: rect.left,
        top: rect.bottom + 4,
        width: rect.width,
        zIndex: 600,
      });
    };
    const onPointer = (event: MouseEvent) => {
      const target = event.target as Node | null;
      if (buttonRef.current?.contains(target)) return;
      if (target instanceof Element && target.closest('.colour-select__menu')) return;
      setOpen(false);
    };
    place();
    window.addEventListener('mousedown', onPointer);
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => {
      window.removeEventListener('mousedown', onPointer);
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
    };
  }, [open]);

  return (
    <div className="colour-select">
      <button
        ref={buttonRef}
        type="button"
        className="settings-input colour-select__button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <span>{value || placeholder}</span>
        <span aria-hidden="true">▾</span>
      </button>
      {open
        ? createPortal(
            <div className="colour-select__menu" role="listbox" style={menuStyle}>
              {options.length ? (
                options.map((name) => (
                  <button
                    key={name}
                    type="button"
                    role="option"
                    aria-selected={name === value}
                    className={`colour-select__option${name === value ? ' colour-select__option--on' : ''}`}
                    onClick={() => {
                      onChange(name);
                      setOpen(false);
                    }}
                  >
                    {name}
                  </button>
                ))
              ) : (
                <p className="colour-select__empty">{emptyLabel}</p>
              )}
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

function DigitEditor({
  digits,
  sample,
  canEdit,
  saving,
  tone = 'colour',
  onChange,
}: {
  digits: number[];
  sample: string;
  canEdit: boolean;
  saving: boolean;
  tone?: 'colour' | 'model';
  onChange: (next: number[]) => void;
}) {
  function setDigitAt(index: number, value: string) {
    const next = [...digits];
    next[index] = Number(value) || 0;
    onChange(next);
  }

  function addDigit() {
    if (digits.length >= MAX_DIGITS) return;
    const used = new Set(digits);
    const maxDigit = Math.max(sample.length, 1);
    const start = (digits[digits.length - 1] || 0) + 1;
    let candidate = start;
    while (candidate <= maxDigit && used.has(candidate)) candidate += 1;
    if (candidate > maxDigit) {
      candidate = 1;
      while (candidate <= maxDigit && used.has(candidate)) candidate += 1;
    }
    if (candidate > maxDigit) return;
    onChange([...digits, candidate]);
  }

  function removeDigit(index: number) {
    if (digits.length <= 1) return;
    onChange(digits.filter((_, item) => item !== index));
  }

  return (
    <div className="trace-digit-list">
      {digits.map((digit, index) => (
        <div key={`digit-${index}`} className="trace-digit-row">
          <label className="settings-field">
            Digit
            <input
              className="settings-input"
              type="number"
              min={1}
              max={Math.max(sample.length, 1)}
              value={digit || ''}
              disabled={!canEdit || saving}
              onChange={(event) => setDigitAt(index, event.target.value)}
            />
          </label>
          <div
            className={`trace-digit-row__char${tone === 'model' ? ' trace-digit-row__char--model' : ''}`}
            aria-label={`Character at digit ${digit || index + 1}`}
          >
            {charAtDigit(sample, digit) || '—'}
          </div>
          <button
            type="button"
            className="settings-btn settings-btn--ghost"
            onClick={() => removeDigit(index)}
            disabled={!canEdit || saving || digits.length <= 1}
          >
            Remove
          </button>
        </div>
      ))}
      <button
        type="button"
        className="settings-btn settings-btn--ghost"
        onClick={addDigit}
        disabled={!canEdit || saving || digits.length >= MAX_DIGITS}
      >
        Add digit
      </button>
    </div>
  );
}

export function TraceColourSettingsCard() {
  const { token, user } = useAuth();
  const canEdit = user?.role === 'admin';
  const [mappings, setMappings] = useState<Mapping[]>([]);
  const [modelMappings, setModelMappings] = useState<ModelMapping[]>([]);
  const [colours, setColours] = useState<string[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [reference, setReference] = useState<Reference>({
    sampleTraceId: DEFAULT_SAMPLE,
    digits: DEFAULT_DIGITS,
    modelDigits: DEFAULT_MODEL_DIGITS,
  });
  const [formOpen, setFormOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [editingColourId, setEditingColourId] = useState<string | null>(null);
  const [editingModelId, setEditingModelId] = useState<string | null>(null);
  const [sampleTraceId, setSampleTraceId] = useState(DEFAULT_SAMPLE);
  const [colourDigits, setColourDigits] = useState<number[]>(DEFAULT_DIGITS);
  const [modelDigits, setModelDigits] = useState<number[]>(DEFAULT_MODEL_DIGITS);
  const [colour, setColour] = useState('');
  const [finish, setFinish] = useState<'Pearl' | 'Candy' | ''>('');
  const [model, setModel] = useState('');
  const [dualTone, setDualTone] = useState(false);
  const [roofColour, setRoofColour] = useState('');
  const [mappingActive, setMappingActive] = useState(true);
  const [ready, setReady] = useState(false);
  const [excelRows, setExcelRows] = useState<ExcelRow[]>([]);
  const [excelName, setExcelName] = useState('');
  const [excelTraceId, setExcelTraceId] = useState('');
  const [excelNote, setExcelNote] = useState('');
  const [excelLoading, setExcelLoading] = useState(false);

  const cleanedSample = cleanTrace(sampleTraceId);
  const colourCode = useMemo(
    () => colourDigits.map((digit) => charAtDigit(cleanedSample, digit)).join(''),
    [cleanedSample, colourDigits],
  );
  const modelCode = useMemo(
    () => modelDigits.map((digit) => charAtDigit(cleanedSample, digit)).join(''),
    [cleanedSample, modelDigits],
  );

  const applyReference = useCallback((nextReference: Reference) => {
    setEditingColourId(null);
    setEditingModelId(null);
    setSampleTraceId(nextReference.sampleTraceId || DEFAULT_SAMPLE);
    setColourDigits(nextReference.digits.length ? [...nextReference.digits] : [...DEFAULT_DIGITS]);
    setModelDigits(nextReference.modelDigits.length ? [...nextReference.modelDigits] : [...DEFAULT_MODEL_DIGITS]);
    setColour('');
    setFinish('');
    setModel('');
    setDualTone(false);
    setRoofColour('');
    setMappingActive(true);
    setError('');
    setExcelRows([]);
    setExcelName('');
    setExcelTraceId('');
    setExcelNote('');
  }, []);

  const load = useCallback(async (quiet = false) => {
    if (!token) return null;
    if (!quiet) setLoading(true);
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const [mapRes, masterRes] = await Promise.all([
        fetch('/api/settings/trace-colours', { headers }),
        quiet ? Promise.resolve(null) : fetch('/api/colour/masters', { headers }),
      ]);
      const mapData = await mapRes.json();
      const masterData = masterRes ? await masterRes.json() : { masters: null };
      if (!mapRes.ok) throw new Error(mapData.error || mapData.detail?.error || 'Could not load TraceID colours');
      if (masterRes && !masterRes.ok) throw new Error(masterData.error || masterData.detail?.error || 'Could not load master colours');
      const rows = Array.isArray(mapData.mappings) ? mapData.mappings : [];
      setMappings(
        rows
          .filter(
            (row: unknown): row is Mapping =>
              Boolean(row && typeof row === 'object' && typeof (row as Mapping).id === 'string'),
          )
          .map((row: Mapping) => ({
            ...row,
            code: row.code || row.traceId,
            sampleTraceId: row.sampleTraceId || DEFAULT_SAMPLE,
            digits: Array.isArray(row.digits) && row.digits.length ? row.digits : DEFAULT_DIGITS,
            dualTone: Boolean(row.dualTone),
            roofColour: row.roofColour || (row.dualTone ? DEFAULT_ROOF : ''),
            finish: row.finish || '',
            roofFinish: row.roofFinish || '',
            displayColour: row.displayColour || shownPaint(row.colour, row.finish),
            displayRoofColour: row.displayRoofColour || row.roofColour || '',
            active: row.active !== false,
          })),
      );
      const modelRows = Array.isArray(mapData.modelMappings) ? mapData.modelMappings : [];
      setModelMappings(
        modelRows
          .filter(
            (row: unknown): row is ModelMapping =>
              Boolean(row && typeof row === 'object' && typeof (row as ModelMapping).id === 'string'),
          )
          .map((row: ModelMapping) => ({
            ...row,
            code: row.code,
            sampleTraceId: row.sampleTraceId || DEFAULT_SAMPLE,
            digits: Array.isArray(row.digits) && row.digits.length ? row.digits : DEFAULT_MODEL_DIGITS,
            model: row.model || '',
          })),
      );
      const nextReference = mapData.reference && typeof mapData.reference === 'object' ? mapData.reference : {};
      const loadedReference = {
        sampleTraceId:
          typeof nextReference.sampleTraceId === 'string' && nextReference.sampleTraceId
            ? nextReference.sampleTraceId
            : DEFAULT_SAMPLE,
        digits: Array.isArray(nextReference.digits) && nextReference.digits.length ? nextReference.digits : DEFAULT_DIGITS,
        modelDigits:
          Array.isArray(nextReference.modelDigits) && nextReference.modelDigits.length
            ? nextReference.modelDigits
            : DEFAULT_MODEL_DIGITS,
      };
      setReference(loadedReference);
      if (!quiet) {
        const masters = Array.isArray(masterData.masters) ? (masterData.masters as Master[]) : [];
        const names = Array.from(
          new Set(
            masters
              .filter((item) => item.active !== false)
              .map((item) => item.name?.trim())
              .filter((name): name is string => Boolean(name)),
          ),
        ).sort((left, right) => left.localeCompare(right));
        setColours(names);
      }
      setModels(Array.isArray(mapData.models) ? mapData.models.map((item: unknown) => String(item)) : []);
      return loadedReference;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load TraceID colours');
      return null;
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load().then((loaded) => {
      if (loaded) applyReference(loaded);
      setReady(true);
    });
  }, [applyReference, load]);

  function closeForm() {
    if (saving) return;
    setFormOpen(false);
    applyReference(reference);
  }

  function openAdd() {
    applyReference(reference);
    setFormOpen(true);
  }

  function applyExcelRow(row: ExcelRow) {
    const bodyFinish = whiteFinish(row.colour);
    const roofKind = whiteFinish(row.roofColour);
    const matchedColour = matchName(row.colour, colours) || (bodyFinish ? matchName(masterWhite(row.colour, colours), colours) : '');
    const matchedModel = matchName(row.model, models);
    const matchedRoof = matchName(row.roofColour, colours) || (roofKind ? matchName(masterWhite(row.roofColour, colours), colours) : '');
    const nextColour = matchedColour || (bodyFinish ? masterWhite(row.colour, colours) : row.colour.trim());
    const nextModel = matchedModel || row.model.trim();
    const nextRoof = matchedRoof || (roofKind ? masterWhite(row.roofColour, colours) : row.roofColour.trim());
    setExcelTraceId(row.traceId);
    setSampleTraceId(row.traceId);
    setColour(nextColour);
    setFinish(plainWhite(nextColour) ? bodyFinish : '');
    setModel(nextModel);
    setDualTone(Boolean(row.dualTone));
    const roofValue = row.dualTone ? nextRoof || (colours.includes(DEFAULT_ROOF) ? DEFAULT_ROOF : '') : '';
    setRoofColour(roofValue);
    const notes: string[] = [];
    if (colours.length && row.colour && !matchedColour) notes.push(`Colour "${row.colour}" is not a master colour`);
    if (models.length && row.model && !matchedModel) notes.push(`Model "${row.model}" is not in the model list`);
    if (colours.length && row.dualTone && row.roofColour && !matchedRoof) {
      notes.push(`Rooftop colour "${row.roofColour}" is not a master colour`);
    }
    setExcelNote(notes.join('. '));
    setError('');
  }

  async function uploadExcel(file: File) {
    if (!token || !canEdit) return;
    setExcelLoading(true);
    setError('');
    setExcelNote('');
    try {
      const res = await fetch('/api/settings/trace-reference/excel', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': file.type || 'application/octet-stream',
          'X-Filename': file.name,
        },
        body: await file.arrayBuffer(),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not read the Excel file');
      const rows = Array.isArray(data.rows)
        ? data.rows
            .filter((row: unknown): row is ExcelRow => Boolean(row && typeof row === 'object' && typeof (row as ExcelRow).traceId === 'string'))
            .map((row: ExcelRow) => ({
              traceId: cleanTrace(row.traceId),
              colour: String(row.colour || ''),
              model: String(row.model || ''),
              dualTone: Boolean(row.dualTone),
              roofColour: String(row.roofColour || ''),
            }))
        : [];
      if (!rows.length) throw new Error('No TraceID rows found in the Excel file');
      setExcelRows(rows);
      setExcelName(file.name);
      applyExcelRow(rows[0]);
    } catch (err) {
      setExcelRows([]);
      setExcelName('');
      setExcelTraceId('');
      setError(err instanceof Error ? err.message : 'Could not read the Excel file');
    } finally {
      setExcelLoading(false);
    }
  }

  function fillColour(row: Mapping | undefined) {
    if (!row) {
      setEditingColourId(null);
      setColour('');
      setFinish('');
      setDualTone(false);
      setRoofColour('');
      setMappingActive(true);
      return;
    }
    const nextColour = masterWhite(row.colour, colours);
    const nextRoof = row.roofColour || (row.dualTone ? DEFAULT_ROOF : '');
    setEditingColourId(row.id);
    setColour(plainWhite(nextColour) || matchName(nextColour, colours) ? nextColour : row.colour);
    setFinish(whiteFinish(row.colour, row.finish));
    setDualTone(Boolean(row.dualTone));
    setRoofColour(row.dualTone ? masterWhite(nextRoof, colours) : '');
    setMappingActive(row.active !== false);
  }

  function fillModel(row: ModelMapping | undefined) {
    if (!row) {
      setEditingModelId(null);
      setModel('');
      return;
    }
    setEditingModelId(row.id);
    setModel(row.model);
  }

  function startColourEdit(row: Mapping) {
    const rowColourDigits = row.digits?.length ? [...row.digits] : [...reference.digits];
    const rowModelDigits = reference.modelDigits.length ? [...reference.modelDigits] : [...DEFAULT_MODEL_DIGITS];
    const baseSample = row.sampleTraceId || reference.sampleTraceId || DEFAULT_SAMPLE;
    const nextSample = sampleForCode(baseSample, rowColourDigits, row.code);
    const nextModelCode = rowModelDigits.map((digit) => charAtDigit(cleanTrace(nextSample), digit)).join('');
    setSampleTraceId(nextSample);
    setColourDigits(rowColourDigits);
    setModelDigits(rowModelDigits);
    fillColour(row);
    fillModel(modelMappings.find((item) => item.code === nextModelCode));
    setError('');
    setFormOpen(true);
  }

  function chooseColour(next: string) {
    setColour(next);
    if (!plainWhite(next)) setFinish('');
  }

  function chooseRoofColour(next: string) {
    setRoofColour(next);
  }

  function chooseDualTone(next: boolean) {
    setDualTone(next);
    if (next && !roofColour) {
      const fallback = colours.includes(DEFAULT_ROOF) ? DEFAULT_ROOF : colours[0] || '';
      setRoofColour(fallback);
    }
    if (!next) {
      setRoofColour('');
    }
  }

  async function saveMapping(base: string, mappingId: string | null, payload: Record<string, unknown>) {
    if (!token) throw new Error('Sign in to save the reference');
    const res = await fetch(mappingId ? `${base}/${mappingId}` : base, {
      method: mappingId ? 'PUT' : 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not save the reference');
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!token || !canEdit || !formOpen) return;
    setSaving(true);
    setError('');
    try {
      const colourId = editingColourId || mappings.find((row) => row.code === colourCode)?.id || null;
      const modelId = editingModelId || modelMappings.find((row) => row.code === modelCode)?.id || null;
      await saveMapping('/api/settings/trace-colours', colourId, {
        sampleTraceId: cleanedSample,
        traceId: cleanedSample,
        digits: colourDigits,
        colour,
        finish: plainWhite(colour) ? finish : '',
        dualTone,
        roofColour: dualTone ? roofColour : '',
        roofFinish: '',
        active: mappingActive,
      });
      await saveMapping('/api/settings/trace-models', modelId, {
        sampleTraceId: cleanedSample,
        traceId: cleanedSample,
        digits: modelDigits,
        model,
      });
      const loaded = await load(true);
      applyReference(loaded || { ...reference, sampleTraceId: cleanedSample });
      setFormOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the reference');
    } finally {
      setSaving(false);
    }
  }

  async function setRowActive(row: Mapping, active: boolean) {
    if (!token || !canEdit || saving || row.active === active) return;
    setSaving(true);
    setError('');
    try {
      const res = await fetch(`/api/settings/trace-colours/${row.id}/active`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ active }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not update the TraceID reference');
      await load(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update the TraceID reference');
    } finally {
      setSaving(false);
    }
  }

  async function removeColour(row: Mapping) {
    if (!token || !canEdit) return;
    setSaving(true);
    setError('');
    try {
      const res = await fetch(`/api/settings/trace-colours/${row.id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || data.detail?.error || 'Could not delete the colour mapping');
      if (editingColourId === row.id) {
        setFormOpen(false);
        applyReference(reference);
      }
      await load(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete the colour mapping');
    } finally {
      setSaving(false);
    }
  }

  function digitsReady(digits: number[], code: string) {
    return (
      Boolean(cleanedSample) &&
      Boolean(code) &&
      digits.length >= 1 &&
      digits.every((digit) => digit >= 1 && Boolean(charAtDigit(cleanedSample, digit)))
    );
  }
  const colourOptions = useMemo(() => {
    const names = [...colours];
    for (const row of excelRows) {
      if (row.colour && !names.some((name) => name.toLowerCase() === row.colour.toLowerCase())) names.push(row.colour);
      if (row.roofColour && !names.some((name) => name.toLowerCase() === row.roofColour.toLowerCase())) names.push(row.roofColour);
    }
    return names;
  }, [colours, excelRows]);
  const modelOptions = useMemo(() => {
    const names = [...models];
    for (const row of excelRows) {
      if (row.model && !names.some((name) => name.toLowerCase() === row.model.toLowerCase())) names.push(row.model);
    }
    return names;
  }, [excelRows, models]);

  const canSave =
    canEdit &&
    !saving &&
    digitsReady(colourDigits, colourCode) &&
    digitsReady(modelDigits, modelCode) &&
    Boolean(colour.trim()) &&
    Boolean(model.trim()) &&
    (!plainWhite(colour) || Boolean(finish)) &&
    (!dualTone || Boolean(roofColour.trim()));

  return (
    <section className="settings-panel reference-panel">
      <div className="reference-toolbar">
        <div>
          <h2 className="settings-panel__title">TraceID reference</h2>
          <p className="settings-modal__help">
            Add the TraceID once. Blue characters are the model digits. Yellow characters are the colour digits.
          </p>
        </div>
        <button type="button" className="settings-btn settings-btn--primary" onClick={openAdd} disabled={!canEdit || loading}>
          Add
        </button>
      </div>
      <HighlightedTraceId
        value={reference.sampleTraceId}
        colourDigits={reference.digits}
        modelDigits={reference.modelDigits}
      />

      <div className="trace-colour-table-wrap">
        <table className="trace-colour-table">
          <thead>
            <tr>
              <th>TraceID</th>
              <th>Colour</th>
              <th>Model</th>
              <th>Tone</th>
              <th>Status</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {loading && !ready ? (
              <tr>
                <td colSpan={6}>Loading…</td>
              </tr>
            ) : mappings.length === 0 ? (
              <tr>
                <td colSpan={6}>No TraceID references yet. Click Add to save a TraceID.</td>
              </tr>
            ) : (
              mappings.map((row) => {
                const rowColourDigits = row.digits?.length ? row.digits : reference.digits;
                const rowModelDigits = reference.modelDigits.length ? reference.modelDigits : DEFAULT_MODEL_DIGITS;
                const rowTrace = sampleForCode(
                  row.sampleTraceId || reference.sampleTraceId || DEFAULT_SAMPLE,
                  rowColourDigits,
                  row.code,
                );
                const rowModelCode = rowModelDigits.map((digit) => charAtDigit(cleanTrace(rowTrace), digit)).join('');
                const rowModel = modelMappings.find((item) => item.code === rowModelCode)?.model || '—';
                return (
                  <tr key={row.id} className={row.active === false ? 'trace-colour-table__row--off' : undefined}>
                    <td>
                      <HighlightedTraceId
                        value={rowTrace}
                        colourDigits={rowColourDigits}
                        modelDigits={rowModelDigits}
                        compact
                      />
                    </td>
                    <td>{row.displayColour || shownPaint(row.colour, row.finish)}</td>
                    <td>{rowModel}</td>
                    <td>
                      {row.dualTone
                        ? `Dual tone · ${row.displayRoofColour || row.roofColour || DEFAULT_ROOF}`
                        : 'Single tone'}
                    </td>
                    <td>
                      <div className="traceid-active__switch" role="group" aria-label={`${row.code} active or inactive`}>
                        <button
                          type="button"
                          className={`traceid-active__btn${row.active !== false ? ' traceid-active__btn--on' : ''}`}
                          disabled={!canEdit || saving}
                          onClick={() => void setRowActive(row, true)}
                        >
                          Active
                        </button>
                        <button
                          type="button"
                          className={`traceid-active__btn${row.active === false ? ' traceid-active__btn--off' : ''}`}
                          disabled={!canEdit || saving}
                          onClick={() => void setRowActive(row, false)}
                        >
                          Inactive
                        </button>
                      </div>
                    </td>
                    <td className="trace-colour-table__actions">
                      <button
                        type="button"
                        className="settings-btn settings-btn--ghost"
                        onClick={() => startColourEdit(row)}
                        disabled={!canEdit || saving}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="settings-btn settings-btn--ghost"
                        onClick={() => void removeColour(row)}
                        disabled={!canEdit || saving}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {error && !formOpen ? (
        <p className="settings-modal__error" role="alert">
          {error}
        </p>
      ) : null}

      {formOpen
        ? createPortal(
            <>
              <div className="settings-modal-backdrop" onClick={closeForm} aria-hidden="true" />
              <div className="settings-modal settings-modal--mes" role="dialog" aria-modal="true" aria-labelledby="trace-colour-title">
                <div className="settings-modal__header">
                  <h2 id="trace-colour-title">{editingColourId || editingModelId ? 'Edit TraceID reference' : 'Add TraceID reference'}</h2>
                  <button type="button" className="settings-modal__close" aria-label="Close" disabled={saving} onClick={closeForm}>
                    ×
                  </button>
                </div>
                <div className="settings-modal__body">
                  <form id="trace-colour-form" className="reference-form" onSubmit={save}>
                    {editingColourId || editingModelId ? null : (
                      <div className="reference-excel">
                        <div className="reference-excel__row">
                          <label className="settings-btn settings-btn--ghost reference-excel__upload">
                            {excelLoading ? 'Reading Excel…' : 'Upload Excel'}
                            <input
                              type="file"
                              accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
                              hidden
                              disabled={!canEdit || saving || excelLoading}
                              onChange={(event) => {
                                const file = event.target.files?.[0];
                                event.target.value = '';
                                if (file) void uploadExcel(file);
                              }}
                            />
                          </label>
                          {excelRows.length ? (
                            <label className="settings-field reference-excel__pick">
                              From Excel
                              <select
                                className="settings-input"
                                value={excelTraceId}
                                disabled={!canEdit || saving || excelLoading}
                                onChange={(event) => {
                                  const row = excelRows.find((item) => item.traceId === event.target.value);
                                  if (row) applyExcelRow(row);
                                }}
                              >
                                {excelRows.map((row) => (
                                  <option key={row.traceId} value={row.traceId}>
                                    {row.traceId}
                                    {row.colour ? ` · ${row.colour}` : ''}
                                    {row.model ? ` · ${row.model}` : ''}
                                  </option>
                                ))}
                              </select>
                            </label>
                          ) : null}
                        </div>
                        <p className="settings-modal__help">
                          {excelRows.length
                            ? `${excelRows.length} TraceID row${excelRows.length === 1 ? '' : 's'} loaded from ${excelName}. Choose a row to fill this form.`
                            : 'Upload an .xlsx or .csv with TraceID, Colour, Model, and Tone columns. The form fills from the selected row.'}
                        </p>
                        {excelNote ? (
                          <p className="settings-modal__help" role="status">
                            {excelNote}
                          </p>
                        ) : null}
                      </div>
                    )}
                    <label className="settings-field">
                      TraceID
                      <input
                        className="settings-input"
                        value={sampleTraceId}
                        disabled={!canEdit || saving}
                        onChange={(event) => setSampleTraceId(event.target.value.toUpperCase())}
                        placeholder={DEFAULT_SAMPLE}
                      />
                    </label>
                    <HighlightedTraceId value={cleanedSample} colourDigits={colourDigits} modelDigits={modelDigits} />
                    <div className="reference-form-split">
                      <div className="reference-form-pane">
                        <h3 className="reference-section__title">Model</h3>
                        <DigitEditor
                          digits={modelDigits}
                          sample={cleanedSample}
                          canEdit={canEdit}
                          saving={saving}
                          tone="model"
                          onChange={setModelDigits}
                        />
                        <div className="settings-field">
                          Model
                          <ColourSelect
                            value={model}
                            options={modelOptions}
                            disabled={!canEdit || saving}
                            placeholder="Select model"
                            emptyLabel="No vehicle models"
                            onChange={setModel}
                          />
                        </div>
                        <p className="settings-modal__help">Model code: {modelCode || '—'}.</p>
                      </div>
                      <div className="reference-form-pane">
                        <h3 className="reference-section__title">Colour</h3>
                        <DigitEditor
                          digits={colourDigits}
                          sample={cleanedSample}
                          canEdit={canEdit}
                          saving={saving}
                          tone="colour"
                          onChange={setColourDigits}
                        />
                        <div className="settings-field">
                          Colour
                          <ColourSelect
                            value={colour}
                            options={colourOptions}
                            disabled={!canEdit || saving}
                            placeholder="Select master colour"
                            emptyLabel="No master colours"
                            onChange={chooseColour}
                          />
                        </div>
                        {plainWhite(colour) ? (
                          <div className="reference-tone">
                            <span className="reference-tone__label">White finish</span>
                            <div className="reference-tone__toggle" role="group" aria-label="Pearl White or Candy White">
                              <button
                                type="button"
                                className={`reference-tone__btn${finish === 'Pearl' ? ' reference-tone__btn--on' : ''}`}
                                onClick={() => setFinish('Pearl')}
                                disabled={!canEdit || saving}
                              >
                                {finish === 'Pearl' ? '✓ ' : ''}Pearl White
                              </button>
                              <button
                                type="button"
                                className={`reference-tone__btn${finish === 'Candy' ? ' reference-tone__btn--on' : ''}`}
                                onClick={() => setFinish('Candy')}
                                disabled={!canEdit || saving}
                              >
                                {finish === 'Candy' ? '✓ ' : ''}Candy White
                              </button>
                            </div>
                          </div>
                        ) : null}
                        <div className="reference-tone">
                          <span className="reference-tone__label">Status</span>
                          <div className="traceid-active__switch" role="group" aria-label="TraceID reference active or inactive">
                            <button
                              type="button"
                              className={`traceid-active__btn${mappingActive ? ' traceid-active__btn--on' : ''}`}
                              onClick={() => setMappingActive(true)}
                              disabled={!canEdit || saving}
                            >
                              Active
                            </button>
                            <button
                              type="button"
                              className={`traceid-active__btn${!mappingActive ? ' traceid-active__btn--off' : ''}`}
                              onClick={() => setMappingActive(false)}
                              disabled={!canEdit || saving}
                            >
                              Inactive
                            </button>
                          </div>
                        </div>
                        <div className="reference-tone">
                          <span className="reference-tone__label">Tone</span>
                          <div className="reference-tone__toggle" role="group" aria-label="Single tone or dual tone">
                            <button
                              type="button"
                              className={`reference-tone__btn${!dualTone ? ' reference-tone__btn--on' : ''}`}
                              onClick={() => chooseDualTone(false)}
                              disabled={!canEdit || saving}
                            >
                              Single tone
                            </button>
                            <button
                              type="button"
                              className={`reference-tone__btn${dualTone ? ' reference-tone__btn--on' : ''}`}
                              onClick={() => chooseDualTone(true)}
                              disabled={!canEdit || saving}
                            >
                              {dualTone ? '✓ ' : ''}Dual tone
                            </button>
                          </div>
                          <label className="reference-tone__check">
                            <input
                              type="checkbox"
                              checked={dualTone}
                              disabled={!canEdit || saving}
                              onChange={(event) => chooseDualTone(event.target.checked)}
                            />
                            Dual tone — check rooftop colour
                          </label>
                          {dualTone ? (
                            <div className="settings-field">
                              Rooftop colour to check
                              <ColourSelect
                                value={roofColour}
                                options={colourOptions}
                                disabled={!canEdit || saving}
                                placeholder="Select master colour"
                                emptyLabel="No master colours"
                                onChange={chooseRoofColour}
                              />
                            </div>
                          ) : null}
                        </div>
                        <p className="settings-modal__help">Colour code: {colourCode || '—'}.</p>
                      </div>
                    </div>
                    <p className="settings-modal__help">
                      Enter the TraceID once. Model digits are on the left and colour digits are on the right. Up to {MAX_DIGITS}{' '}
                      digits each.
                    </p>
                    {error ? (
                      <p className="settings-modal__error" role="alert">
                        {error}
                      </p>
                    ) : null}
                  </form>
                </div>
                <div className="settings-modal__actions">
                  <button type="button" className="settings-btn settings-btn--ghost" onClick={closeForm} disabled={saving}>
                    Close
                  </button>
                  <button type="submit" form="trace-colour-form" className="settings-btn settings-btn--primary" disabled={!canSave}>
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                </div>
              </div>
            </>,
            document.body,
          )
        : null}
    </section>
  );
}
