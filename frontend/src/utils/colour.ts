// Colour + pearl identification: types and helpers shared by Settings, Home and Reports.

export type Position = 'hood' | 'roof';
export const POSITIONS: { name: Position; label: string }[] = [
  { name: 'hood', label: 'Hood' },
  { name: 'roof', label: 'Roof' },
];

export interface Circle {
  /** Centre x / image width */
  cx: number;
  /** Centre y / image height */
  cy: number;
  /** Radius / image width */
  r: number;
}

export interface ColourSettings {
  circles: Record<Position, Circle>;
  autoRoiAroundGlare: boolean;
  manualRois: { cx: number; cy: number }[];
  glareThresh: number;
  darkThresh: number;
  maxGlarePct: number;
  roiSizePct: number;
  toleranceDe: number;
  roiCount: number;
  minValidRois: number;
  maxChromaStd: number;
  finishMasters: string;
  finishMinDensity: number;
  srgbEncoded: boolean;
}

export const DEFAULT_COLOUR_SETTINGS: ColourSettings = {
  circles: {
    hood: { cx: 0.5, cy: 0.25, r: 0.05 },
    roof: { cx: 0.5, cy: 0.25, r: 0.05 },
  },
  autoRoiAroundGlare: true,
  manualRois: [],
  glareThresh: 242,
  darkThresh: 18,
  maxGlarePct: 20,
  roiSizePct: 10,
  toleranceDe: 3,
  roiCount: 4,
  minValidRois: 3,
  maxChromaStd: 7,
  finishMasters: 'white',
  finishMinDensity: 2,
  srgbEncoded: true,
};

export type NumberSettingKey =
  | 'glareThresh'
  | 'darkThresh'
  | 'maxGlarePct'
  | 'roiSizePct'
  | 'toleranceDe'
  | 'roiCount'
  | 'minValidRois'
  | 'maxChromaStd'
  | 'finishMinDensity';

export interface NumberField {
  key: NumberSettingKey;
  label: string;
  hint: string;
  min: number;
  max: number;
  step: number;
}

export const SETTING_GROUPS: { title: string; fields: NumberField[] }[] = [
  {
    title: 'Inspection Parameters',
    fields: [
      {
        key: 'glareThresh',
        label: 'Glare Thresh (0–255)',
        hint: 'Pixel with 2+ channels at or above this is glare and excluded.',
        min: 0,
        max: 255,
        step: 1,
      },
      {
        key: 'darkThresh',
        label: 'Dark Thresh (0–255)',
        hint: 'Pixel with all channels at or below this is excluded as shadow/gap.',
        min: 0,
        max: 255,
        step: 1,
      },
      {
        key: 'maxGlarePct',
        label: 'Max Glare % (0–100)',
        hint: 'An ROI is rejected if glare exceeds this percentage.',
        min: 0,
        max: 100,
        step: 1,
      },
      {
        key: 'roiSizePct',
        label: 'ROI Size % (1–50)',
        hint: 'Width of each square ROI as a percentage of image width.',
        min: 1,
        max: 50,
        step: 0.5,
      },
      {
        key: 'toleranceDe',
        label: 'ΔE00 Tol (0.1–50)',
        hint: 'Maximum CIEDE2000 colour difference allowed for a match.',
        min: 0.1,
        max: 50,
        step: 0.5,
      },
      {
        key: 'roiCount',
        label: 'Number of ROIs (1–12)',
        hint: 'Total number of ROIs placed on the hood.',
        min: 1,
        max: 12,
        step: 1,
      },
      {
        key: 'minValidRois',
        label: 'Min Valid ROIs',
        hint: 'Minimum valid ROIs required before deciding (otherwise RECHECK/NO READING).',
        min: 1,
        max: 12,
        step: 1,
      },
      {
        key: 'maxChromaStd',
        label: 'Max Colour Spread',
        hint: 'ROI is rejected if a*/b* spread exceeds this (panel edge or fixture).',
        min: 1,
        max: 30,
        step: 0.5,
      },
      {
        key: 'finishMinDensity',
        label: 'Pearl Flake Min (/10k px)',
        hint: 'Flake density per 10,000 valid pixels required to classify as Pearl.',
        min: 0,
        max: 50,
        step: 0.5,
      },
    ],
  },
];

export type MasterAppliesTo = 'hood' | 'roof' | 'both';

export const MASTER_APPLIES_TO: { value: MasterAppliesTo; label: string }[] = [
  { value: 'hood', label: 'Hood' },
  { value: 'roof', label: 'Roof' },
  { value: 'both', label: 'Both' },
];

export interface MasterColour {
  id: string;
  name: string;
  lab: [number, number, number];
  hex: string;
  /** Only active masters are compared with the measured colour. */
  active: boolean;
  /** Hood, roof, or both. Missing values count as both. */
  appliesTo: MasterAppliesTo;
  tolerance: number | null;
  aliases: string[];
  samples: number;
}

export function parseMasterAppliesTo(value: unknown): MasterAppliesTo {
  return value === 'hood' || value === 'roof' ? value : 'both';
}

export function parseMasterColour(data: unknown): MasterColour {
  const value = (data && typeof data === 'object' ? data : {}) as Partial<MasterColour>;
  return {
    id: String(value.id ?? ''),
    name: String(value.name ?? ''),
    lab: (Array.isArray(value.lab) ? value.lab : [0, 0, 0]) as [number, number, number],
    hex: String(value.hex ?? ''),
    active: value.active !== false,
    appliesTo: parseMasterAppliesTo(value.appliesTo),
    tolerance: value.tolerance ?? null,
    aliases: Array.isArray(value.aliases) ? value.aliases.map(String) : [],
    samples: Number(value.samples) || 1,
  };
}

export interface LegendItem {
  id: number;
  label: string;
  colour: string;
}

export type ValidityStatus = 'OK' | 'WARNING' | 'FAIL';

export interface RoiBox {
  x: number;
  y: number;
  size: number;
  good: boolean;
  reason: string;
  glarePct: number;
  fineFlakes: number;
  coarseFlakes?: number;
  noiseSigma?: number;
  lab?: [number, number, number] | null;
}

export interface ColourReading {
  ok: boolean;
  message: string;
  warning: string;
  circle: { cx: number; cy: number; r: number };
  rois?: RoiBox[];
  /** Optional specular-highlight marker from the sample measure response. */
  light?: { cx: number; cy: number } | null;
  sparkle: boolean | null;
  finish: string;
  grain: number | null;
  flakeDensity: number | null;
  flakeDensityFine?: number | null;
  flakeDensityMin?: number | null;
  minGrainPctForPearl?: number | null;
  lab: [number, number, number] | null;
  hex: string | null;
  match: {
    status: 'MATCH' | 'AMBIGUOUS' | 'NO MATCH' | 'NO READING';
    name: string;
    deltaE: number;
    tolerance: number;
    candidates: { name: string; deltaE: number }[];
    note: string;
  };
  validity: {
    status: ValidityStatus;
    text: string;
    classes: { id: number; label: string; pct: number }[];
    saturated: Record<string, number>;
    colourPct: number;
    grainPct: number;
  };
}

export interface PickResult {
  ok: boolean;
  message: string;
  lab?: [number, number, number];
  hex?: string;
  grain?: number;
  sparkle?: boolean;
  finish?: string;
  warning?: string;
}

export function errorText(data: unknown, fallback: string): string {
  const value = data as { error?: string; detail?: { error?: string } } | null;
  return value?.error || value?.detail?.error || fallback;
}

/** JSON call to the backend; throws an Error with the backend's message. */
export async function api<T>(token: string, path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorText(data, `Request failed (${res.status})`));
  return data as T;
}

export function parseColourSettings(data: unknown): ColourSettings {
  const value = (data && typeof data === 'object' ? data : {}) as Partial<ColourSettings>;
  const circle = (name: Position): Circle => ({ ...DEFAULT_COLOUR_SETTINGS.circles[name], ...(value.circles?.[name] ?? {}) });
  return {
    ...DEFAULT_COLOUR_SETTINGS,
    ...value,
    circles: { hood: circle('hood'), roof: circle('roof') },
  };
}

export function sameSettings(a: ColourSettings, b: ColourSettings): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export function formatLab(lab: readonly number[] | null | undefined): string {
  return lab ? lab.map((v) => v.toFixed(1)).join('  ') : '—';
}

export function numberOrNull(text: string): number | null {
  if (text.trim() === '') return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}
