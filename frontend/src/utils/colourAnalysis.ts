import { LabValue, LchValue } from './inspections';

/** One master colour against the measured colour. Differences are measured minus master. */
export interface RankingRow {
  id: string;
  name: string;
  lab: LabValue;
  lch: LchValue;
  hex: string;
  tolerance: number | null;
  toleranceUsed: number;
  deltaE00: number;
  dL: number;
  dC: number;
  dH: number;
  dh: number;
  within: boolean;
}

export interface TextureBlock {
  pixels: number;
  meanGrey: number;
  grain: number;
  kurtosis: number;
  lab: LabValue | null;
  bands: { scale: string; std: number }[];
}

export interface CameraSnapshot {
  status?: string;
  model?: string;
  serialNumber?: string;
  pixelFormat?: string;
  measuredFps?: number;
  current?: Record<string, number | string | null>;
}

/** The analysis of one frame, as stored in `colour_analysis` (see backend `check.analysis_document`). */
export interface AnalysisSnapshot {
  vin?: string;
  position?: string;
  source?: string;
  status?: 'pass' | 'fail';
  reason?: string;
  algorithmVersion?: number;
  durationMs?: number;
  timings?: { measureMs: number; imagesMs: number; detailsMs: number };
  createdAt?: string;
  updatedAt?: string;
  frame?: {
    file: string;
    filename: string;
    width: number;
    height: number;
    camera: CameraSnapshot | null;
    brightness: { meanGrey: number; p99: number; clippedPct: number };
  };
  circle?: {
    cx: number;
    cy: number;
    r: number;
    areaPx: number;
    fractionX: number;
    fractionY: number;
    fractionR: number;
  };
  pixels?: {
    usedForColourPct: number;
    usedForGrainPct: number;
    classesPct: Record<string, number>;
    saturatedPct: Record<string, number>;
    validity: string;
    colourPixels: number;
  };
  colour?: {
    measured: { lab: LabValue; lch: LchValue; hex: string; rgb8: number[] } | null;
    stats: {
      labMedian?: number[];
      labMean?: number[];
      labStd?: number[];
      chromaStd?: number;
      rgbMean?: number[];
      rgbMedian?: number[];
      rgbStd?: number[];
    };
  };
  texture?: {
    grain: number | null;
    threshold: number;
    flakeDensityMin?: number;
    minGrainPctForPearl?: number;
    margin: number | null;
    decision: 'pearl' | 'candy' | null;
    estimator: string;
    flakes: {
      flakeCount: number;
      flakeDensityPer10k: number;
      flakeDensityFinePer10k?: number;
      contrast: number;
      grainStd: number;
      noiseSigma: number;
      flakeThreshold: number;
    } | null;
    validityGate?: {
      usedForGrainPct: number;
      minPct: number;
      status: string;
      passed: boolean;
    };
    circle: TextureBlock;
  };
  surround?: TextureBlock & { deltaE00ToCircle: number | null };
  match?: {
    status: string;
    name: string;
    note: string;
    toleranceDefault: number;
    ambiguityDeltaE: number;
    ranking: RankingRow[];
  };
  evaluation?: {
    expected?: { colour: string; finish: string; colourKnown?: boolean; finishKnown?: boolean };
    matches?: { colour: boolean | null; finish: boolean | null };
    valid?: boolean;
    warning?: string;
  };
  settingsUsed?: Record<string, unknown>;
  mastersUsed?: { id: string; name: string; lab: LabValue; tolerance: number | null; aliases: string[] }[];
  images?: { frame: string | null; analysisStrip: string | null; circleCrop: string | null };
}

export interface AnalysisDocument extends AnalysisSnapshot {
  inspectionId: string;
  revision: number;
  /** Earlier runs on the same frame, oldest first (kept when the check is re-run). */
  revisions: { replacedAt: string; analysis: AnalysisSnapshot }[];
}

/** Number with fixed decimals; a dash for a missing value. */
export function num(value: number | null | undefined, digits = 2): string {
  return value === null || value === undefined || Number.isNaN(value) ? '–' : value.toFixed(digits);
}

/** Same, with an explicit plus sign for positive values (for differences). */
export function signed(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '–';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;
}

/** "L 66.1  C 14.2  h 300°" */
export function lchText(lch: LchValue): string {
  return `L ${num(lch.L, 1)}  C ${num(lch.C, 1)}  h ${num(lch.h, 0)}°`;
}

/** "L 66.1  a 6.9  b -12.0" */
export function labText(lab: LabValue): string {
  return `L ${num(lab.L, 1)}  a ${num(lab.a, 1)}  b ${num(lab.b, 1)}`;
}
