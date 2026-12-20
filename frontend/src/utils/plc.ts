export type TriggerPointName = 'hood' | 'roof';

export const TRIGGER_POINTS: { name: TriggerPointName; label: string }[] = [
  { name: 'hood', label: 'Hood' },
  { name: 'roof', label: 'Roof' },
];

export interface TriggerPoint {
  /** Sensor value the point is centred on; null until calibrated. */
  setpoint: number | null;
  tolMinus: number;
  tolPlus: number;
}

export interface PlcSettings {
  ip: string;
  slot: number;
  /** Analog tag with the SICK DT35 distance. */
  tag: string;
  /** Samples in a row inside the range that make a trigger. */
  stableSamples: number;
  points: Record<TriggerPointName, TriggerPoint>;
}

export interface PlcPointState {
  count: number;
  inRange: boolean;
  captured: { id: string; at: string } | null;
  error: string | null;
  /** True while the camera is still saving this point's frame. */
  capturing?: boolean;
  /** Sensor already saw this point, even if the photo was not taken. */
  passed?: boolean;
  /** True when this point fired with no TraceID scan. */
  unscanned?: boolean;
  /** Roof trigger was seen, but no photo was taken because the vehicle is not dual tone. */
  skippedCapture?: boolean;
}

export interface PlcCycle {
  armed: boolean;
  /** Auto mode: the last vehicle is done and the next cycle waits for the station to clear. */
  waitingClear: boolean;
  startedAt: string | null;
  message: string;
  values: Record<string, unknown> | null;
  points: Record<TriggerPointName, PlcPointState>;
}

export interface PlcStatus {
  connected: boolean;
  message: string;
  ip: string;
  tag: string;
  value: number | null;
  /** Mean of the last few samples, used when calibrating. */
  average: number | null;
  rateHz: number;
  settings: PlcSettings;
  cycle: PlcCycle;
  /** True after a roof capture until the sensor reaches the empty/reset reading (~13000). */
  roofLockedUntilReset?: boolean;
  /** Set when the empty-floor spots reset the cycle. */
  vehicleReset?: { id: number; message: string; at: string } | null;
  /** Live match of each empty-floor spot. Green when that spot is identified. */
  resetSpots?: ResetSpotsStatus | null;
}

export interface ResetSpotSignal {
  n: number;
  identified: boolean;
}

export interface ResetSpotsStatus {
  total: number;
  identified: number;
  minValid: number;
  points: ResetSpotSignal[];
}

const EMPTY_POINT: TriggerPoint = { setpoint: null, tolMinus: 100, tolPlus: 100 };

export const DEFAULT_PLC_SETTINGS: PlcSettings = {
  ip: '',
  slot: 0,
  tag: 'Local:1:I.Ch0Data',
  stableSamples: 5,
  points: { hood: EMPTY_POINT, roof: EMPTY_POINT },
};

function num(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function point(data: unknown): TriggerPoint {
  const value = (data && typeof data === 'object' ? data : {}) as Partial<TriggerPoint>;
  return {
    setpoint: typeof value.setpoint === 'number' && Number.isFinite(value.setpoint) ? value.setpoint : null,
    tolMinus: num(value.tolMinus, EMPTY_POINT.tolMinus),
    tolPlus: num(value.tolPlus, EMPTY_POINT.tolPlus),
  };
}

export function parsePlcSettings(data: Record<string, unknown>): PlcSettings {
  const points = (data.points && typeof data.points === 'object' ? data.points : {}) as Record<string, unknown>;
  return {
    ip: typeof data.ip === 'string' ? data.ip : '',
    slot: num(data.slot, 0),
    tag: typeof data.tag === 'string' && data.tag ? data.tag : DEFAULT_PLC_SETTINGS.tag,
    stableSamples: num(data.stableSamples, DEFAULT_PLC_SETTINGS.stableSamples),
    points: { hood: point(points.hood), roof: point(points.roof) },
  };
}

export function parsePlcStatus(data: Record<string, unknown>): PlcStatus {
  return {
    ...(data as unknown as PlcStatus),
    connected: data.connected === true,
    message: typeof data.message === 'string' ? data.message : '',
    value: typeof data.value === 'number' ? data.value : null,
    average: typeof data.average === 'number' ? data.average : null,
    rateHz: num(data.rateHz, 0),
    settings: parsePlcSettings((data.settings ?? {}) as Record<string, unknown>),
    vehicleReset: vehicleResetNotice(data.vehicleReset),
    resetSpots: parseResetSpots(data.resetSpots),
  };
}

function parseResetSpots(data: unknown): ResetSpotsStatus | null {
  if (!data || typeof data !== 'object') return null;
  const value = data as { minValid?: unknown; points?: unknown };
  if (!Array.isArray(value.points)) return null;
  const points = value.points.flatMap((item) => {
    if (!item || typeof item !== 'object') return [];
    const point = item as { n?: unknown; identified?: unknown };
    const n = num(point.n, 0);
    if (!n) return [];
    return [{ n, identified: point.identified === true }];
  });
  if (!points.length) return null;
  return {
    total: points.length,
    identified: points.filter((point) => point.identified).length,
    minValid: num(value.minValid, 1),
    points,
  };
}

function vehicleResetNotice(data: unknown): PlcStatus['vehicleReset'] {
  if (!data || typeof data !== 'object') return null;
  const notice = data as { id?: unknown; message?: unknown; at?: unknown };
  const id = num(notice.id, 0);
  if (!id) return null;
  return {
    id,
    message: typeof notice.message === 'string' && notice.message ? notice.message : 'Awaiting new vehicle.',
    at: typeof notice.at === 'string' ? notice.at : '',
  };
}

export function pointRange(value: TriggerPoint): [number, number] | null {
  return value.setpoint === null ? null : [value.setpoint - value.tolMinus, value.setpoint + value.tolPlus];
}

export function formatRange(value: TriggerPoint): string {
  const range = pointRange(value);
  return range ? `${range[0]} – ${range[1]}` : 'Not calibrated';
}

export function validatePlcSettings(settings: PlcSettings): string | null {
  if (settings.ip && !/^(\d{1,3})(\.\d{1,3}){3}$/.test(settings.ip)) {
    return 'Enter the PLC IP address, for example 192.168.1.50';
  }
  if (!settings.tag.trim()) return 'Enter the sensor tag';
  if (!Number.isInteger(settings.stableSamples) || settings.stableSamples < 1 || settings.stableSamples > 1000) {
    return 'Samples in range must be a whole number from 1 to 1000';
  }
  for (const { name, label } of TRIGGER_POINTS) {
    const value = settings.points[name];
    if (value.tolMinus < 0 || value.tolPlus < 0) return `${label} tolerances cannot be negative`;
  }
  return null;
}
