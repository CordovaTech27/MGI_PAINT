import type { RoiBox } from './colour';

export type InspectionStatus = 'pending' | 'pass' | 'fail';

export interface InspectionImage {
  id: string;
  capturedAt: string;
  folder: string;
  filename: string;
  path: string;
  previewPath: string;
  thumbPath: string;
  width: number;
  height: number;
  camera: string;
  saved: boolean;
  saveError: string | null;
}

/** Filled in by the colour check. */
export interface InspectionResult {
  finish?: string;
  colour?: string;
  actualColour?: string;
  /** CSS colour for the actual-colour swatch. */
  swatch?: string;
  sparkle?: boolean | null;
  grain?: number | null;
  deltaE?: number | null;
  tolerance?: number | null;
  /** MATCH | AMBIGUOUS | NO MATCH | NO READING */
  matchStatus?: string;
  /** Why the check failed; empty when it passed. */
  reason?: string;
  warning?: string;
  /** False when the circle could not be read (glare, dark, outside the image). */
  valid?: boolean;
  validity?: {
    status?: 'OK' | 'WARNING' | 'FAIL';
    glarePct?: number;
    usedForGrainPct?: number;
    usableForColourPct?: number;
    saturated?: Record<string, number>;
  } | null;
  expected?: { colour: string; finish: string; colourKnown?: boolean; finishKnown?: boolean };
  matches?: { colour: boolean | null; finish: boolean | null };
  position?: string;
  /** Set when the picture of the circle (paint | grain | validity) was saved. */
  analysisImage?: string;
  /** Set when the raw circle crop (lossless PNG) was saved. */
  circleCropImage?: string;
  /** Measured colour of the circle: Lab, LCH and hex. Null when the circle could not be read. */
  measured?: { lab: LabValue; lch: LchValue; hex: string; rgb8: [number, number, number] } | null;
  /** The nearest master colour (even when it is outside its tolerance). */
  master?: {
    id: string;
    name: string;
    lab: LabValue;
    lch: LchValue;
    hex: string;
    tolerance: number | null;
    toleranceUsed: number;
    within: boolean;
  } | null;
  /** Measured minus nearest master: E00 (CIEDE2000), L, C, H* (visual hue) and h (hue angle, degrees). */
  delta?: { E00: number; L: number; C: number; H: number; h: number } | null;
  grainThreshold?: number | null;
  flakeDensity?: number | null;
  flakeDensityFine?: number | null;
  noiseSigma?: number | null;
  flakeDensityMin?: number | null;
  finishChecked?: boolean;
  minGrainPctForPearl?: number | null;
  rois?: RoiBox[];
  validRoiCount?: number;
  totalRoiCount?: number;
  minValidRois?: number;
  recheckedAt?: string;
  durationMs?: number;
}

export interface LabValue {
  L: number;
  a: number;
  b: number;
}

export interface LchValue {
  L: number;
  C: number;
  h: number;
}

/** One inspection record from MongoDB: the trigger values plus the image captured for it. */
export interface InspectionRecord {
  id: string;
  vin: string;
  colour: string;
  finish: string;
  /** Any other fields sent with the trigger. */
  details: Record<string, unknown>;
  source: 'manual' | 'api' | 'plc' | string;
  triggeredAt: string;
  status: InspectionStatus;
  result: InspectionResult | null;
  image: InspectionImage | null;
  captureError: string | null;
  storeError?: string | null;
}

export interface InspectionCounts {
  total: number;
  pending: number;
  pass: number;
  fail: number;
}

export interface TriggerState {
  latest: InspectionRecord | null;
  today: InspectionCounts | null;
}

export interface InspectionPage {
  items: InspectionRecord[];
  counts: InspectionCounts;
  matched: number;
  hasMore: boolean;
  colours: string[];
  types: string[];
}

export const STATUS_LABEL: Record<InspectionStatus, string> = {
  pending: 'PENDING',
  pass: 'PASS',
  fail: 'FAIL',
};

export const EMPTY_COUNTS: InspectionCounts = { total: 0, pending: 0, pass: 0, fail: 0 };

export function text(value: unknown): string | null {
  if (typeof value === 'string') return value.trim() || null;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return null;
}

/** Report type from the stored record: a false hood, otherwise the trigger position. */
export function inspectionType(record: InspectionRecord): string | null {
  if (record.details?.falseHood === true) return 'false hood';
  return text(record.details?.position);
}

/** First letter only, so a value from the database reads as a label. */
export function typeLabel(value: string): string {
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : value;
}

export function sourceLabel(source: string): string {
  if (source === 'manual') return 'Manual';
  if (source === 'api') return 'MES';
  if (source === 'plc') return 'PLC';
  if (source === 'file') return 'File';
  return source;
}

/**
 * URL of a saved picture of an inspection, usable in an <img> tag: `analysis` = paint | grain | validity,
 * `crop` = the raw circle at full resolution. `revision` picks an older re-run; `version` (for example the
 * time of the last re-run) makes the browser load the new picture instead of its cached one.
 */
export function analysisImageUrl(
  id: string,
  token: string,
  options: { kind?: 'analysis' | 'crop'; revision?: number; version?: string } = {},
): string {
  const { kind = 'analysis', revision, version } = options;
  const query = [`token=${encodeURIComponent(token)}`];
  if (revision !== undefined) query.push(`revision=${revision}`);
  if (version) query.push(`v=${encodeURIComponent(version)}`);
  const path = kind === 'crop' ? 'crop' : 'analysis';
  return `/api/colour/${path}/${encodeURIComponent(id)}?${query.join('&')}`;
}

/** Image URL usable directly in an <img> tag. */
export function inspectionImageUrl(id: string, size: 'thumb' | 'preview' | 'full', token: string): string {
  return `/api/inspections/${encodeURIComponent(id)}/image?size=${size}&token=${encodeURIComponent(token)}`;
}

/** Glare / valid pixel mask URL for a stored inspection. */
export function inspectionGlareMaskUrl(id: string, token: string, version?: string): string {
  const q = [`token=${encodeURIComponent(token)}`];
  if (version) q.push(`v=${encodeURIComponent(version)}`);
  return `/api/colour/glare-mask/${encodeURIComponent(id)}?${q.join('&')}`;
}

/** Extra trigger details as label/value pairs; nested objects are flattened one level. */
export function extraDetails(details: Record<string, unknown> | null | undefined): {
  key: string;
  label: string;
  value: string;
}[] {
  const rows: { key: string; label: string; value: string }[] = [];
  const add = (key: string, name: string, value: unknown) => {
    const shown = text(value);
    if (shown) rows.push({ key, label: name.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]+/g, ' '), value: shown });
  };
  Object.entries(details ?? {}).forEach(([key, value]) => {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      Object.entries(value as Record<string, unknown>).forEach(([inner, innerValue]) =>
        add(`${key}.${inner}`, inner, innerValue),
      );
    } else {
      add(key, key, value);
    }
  });
  return rows;
}

function counts(data: unknown): InspectionCounts | null {
  if (!data || typeof data !== 'object') return null;
  const value = data as Partial<InspectionCounts>;
  return {
    total: value.total ?? 0,
    pending: value.pending ?? 0,
    pass: value.pass ?? 0,
    fail: value.fail ?? 0,
  };
}

export function parseTriggerState(data: Record<string, unknown>): TriggerState {
  return {
    latest: data.latest && typeof data.latest === 'object' ? (data.latest as InspectionRecord) : null,
    today: counts(data.today),
  };
}

export function parseInspectionPage(data: Record<string, unknown>): InspectionPage {
  return {
    items: Array.isArray(data.items) ? (data.items as InspectionRecord[]) : [],
    counts: counts(data.counts) ?? EMPTY_COUNTS,
    matched: typeof data.matched === 'number' ? data.matched : 0,
    hasMore: data.hasMore === true,
    colours: Array.isArray(data.colours) ? data.colours.filter((c): c is string => typeof c === 'string') : [],
    types: Array.isArray(data.types) ? data.types.filter((item): item is string => typeof item === 'string' && item.trim() !== '') : [],
  };
}
