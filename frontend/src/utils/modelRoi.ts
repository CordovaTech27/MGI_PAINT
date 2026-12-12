import { Circle, Position, api } from './colour';

export const VEHICLE_MODELS = ['Hector', 'Comet', 'Tomhawk', 'Windsor'] as const;
export type VehicleModel = (typeof VEHICLE_MODELS)[number];

/** Who the circle on the test image is being edited for. */
export type RoiTarget = 'default' | VehicleModel;

export interface ModelRoiEntry {
  name: string;
  useDefault: boolean;
  circles: Record<Position, Circle>;
}

export interface ModelRoiSettings {
  default: Record<Position, Circle>;
  models: Record<string, ModelRoiEntry>;
  modelNames: string[];
  note?: string;
}

const FALLBACK_CIRCLE: Circle = { cx: 0.5, cy: 0.35, r: 0.06 };

function circle(value: unknown): Circle {
  const raw = value && typeof value === 'object' ? (value as Record<string, unknown>) : {};
  const num = (key: keyof Circle, fallback: number) => {
    const n = Number(raw[key]);
    return Number.isFinite(n) ? n : fallback;
  };
  return {
    cx: num('cx', FALLBACK_CIRCLE.cx),
    cy: num('cy', FALLBACK_CIRCLE.cy),
    r: num('r', FALLBACK_CIRCLE.r),
  };
}

function circles(value: unknown): Record<Position, Circle> {
  const raw = value && typeof value === 'object' ? (value as Record<string, unknown>) : {};
  return {
    hood: circle(raw.hood),
    roof: circle(raw.roof),
  };
}

export function parseModelRoi(data: unknown): ModelRoiSettings {
  const raw = data && typeof data === 'object' ? (data as Record<string, unknown>) : {};
  const defaultCircles = circles(raw.default);
  const modelsRaw = raw.models && typeof raw.models === 'object' ? (raw.models as Record<string, unknown>) : {};
  const modelNames = Array.isArray(raw.modelNames)
    ? (raw.modelNames as string[])
    : [...VEHICLE_MODELS];
  const models: Record<string, ModelRoiEntry> = {};
  for (const name of modelNames) {
    const entry = modelsRaw[name] && typeof modelsRaw[name] === 'object' ? (modelsRaw[name] as Record<string, unknown>) : {};
    models[name] = {
      name,
      useDefault: entry.useDefault !== false,
      circles: circles(entry.circles ?? entry),
    };
  }
  return {
    default: defaultCircles,
    models,
    modelNames,
    note: typeof raw.note === 'string' ? raw.note : undefined,
  };
}

export function sameModelRoi(a: ModelRoiSettings, b: ModelRoiSettings): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export async function loadModelRoi(token: string): Promise<ModelRoiSettings> {
  return parseModelRoi(await api(token, '/api/settings/model-roi'));
}

export async function saveModelRoi(token: string, settings: ModelRoiSettings): Promise<ModelRoiSettings> {
  const body = {
    default: settings.default,
    models: Object.fromEntries(
      settings.modelNames.map((name) => [
        name,
        {
          useDefault: settings.models[name]?.useDefault ?? true,
          circles: settings.models[name]?.circles ?? settings.default,
        },
      ]),
    ),
  };
  return parseModelRoi(await api(token, '/api/settings/model-roi', 'PUT', body));
}

/** Circles currently shown/edited for a ROI target (model with Follow default → default circles). */
export function circlesForTarget(settings: ModelRoiSettings, target: RoiTarget): Record<Position, Circle> {
  if (target === 'default') return settings.default;
  const model = settings.models[target];
  if (!model || model.useDefault) return settings.default;
  return model.circles;
}

/** Apply a circle patch for hood/roof onto default or a named model (forces own ROI). */
export function withCirclePatch(
  settings: ModelRoiSettings,
  target: RoiTarget,
  position: Position,
  patch: Partial<Circle>,
): ModelRoiSettings {
  if (target === 'default') {
    return {
      ...settings,
      default: {
        ...settings.default,
        [position]: { ...settings.default[position], ...patch },
      },
    };
  }
  const model = settings.models[target] ?? {
    name: target,
    useDefault: true,
    circles: { ...settings.default },
  };
  const baseCircles = model.useDefault ? settings.default : model.circles;
  return {
    ...settings,
    models: {
      ...settings.models,
      [target]: {
        ...model,
        useDefault: false,
        circles: {
          ...baseCircles,
          [position]: { ...baseCircles[position], ...patch },
        },
      },
    },
  };
}

export type { Position, Circle };
