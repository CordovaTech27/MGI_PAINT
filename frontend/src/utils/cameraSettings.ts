export type CameraParamKey =
  | 'exposureAuto'
  | 'exposureUs'
  | 'gainAuto'
  | 'gainDb'
  | 'balanceWhiteAuto'
  | 'balanceRed'
  | 'balanceGreen'
  | 'balanceBlue'
  | 'gamma'
  | 'blackLevel'
  | 'frameRateLimit'
  | 'frameRate';

export type CameraParamValue = number | string | boolean;

/** Saved in MongoDB and written to the camera every time it connects. */
export type CameraParams = Partial<Record<CameraParamKey, CameraParamValue>>;

export interface CameraSettings {
  /** Which camera to open; empty means the first USB camera found. */
  serialNumber: string;
  params: CameraParams;
}

/** A camera feature as the camera reports it right now. */
export interface CameraControl {
  value: CameraParamValue;
  writable: boolean;
  min?: number;
  max?: number;
  /** Step for integer features. */
  inc?: number;
  /** Auto modes the camera supports. */
  options?: string[];
}

export interface CameraControlField {
  key: CameraParamKey;
  label: string;
  kind: 'auto' | 'number' | 'toggle';
  unit?: string;
  decimals?: number;
  /** Slider on a log scale, for ranges over several decades. */
  log?: boolean;
  /** Disabled unless this toggle is on. */
  enabledBy?: CameraParamKey;
  /** Auto mode that sets this value itself unless it is Off. */
  auto?: CameraParamKey;
}

export const CAMERA_CONTROL_GROUPS: { title: string; fields: CameraControlField[] }[] = [
  {
    title: 'Exposure',
    fields: [
      { key: 'exposureAuto', label: 'Exposure auto', kind: 'auto' },
      { key: 'exposureUs', label: 'Exposure time', kind: 'number', unit: 'µs', decimals: 0, log: true, auto: 'exposureAuto' },
      { key: 'gainAuto', label: 'Gain auto', kind: 'auto' },
      { key: 'gainDb', label: 'Gain', kind: 'number', unit: 'dB', decimals: 2, auto: 'gainAuto' },
    ],
  },
  {
    title: 'White balance',
    fields: [
      { key: 'balanceWhiteAuto', label: 'Balance white auto', kind: 'auto' },
      { key: 'balanceRed', label: 'Red', kind: 'number', decimals: 3, auto: 'balanceWhiteAuto' },
      { key: 'balanceGreen', label: 'Green', kind: 'number', decimals: 3, auto: 'balanceWhiteAuto' },
      { key: 'balanceBlue', label: 'Blue', kind: 'number', decimals: 3, auto: 'balanceWhiteAuto' },
    ],
  },
  {
    title: 'Image',
    fields: [
      { key: 'gamma', label: 'Gamma', kind: 'number', decimals: 2 },
      { key: 'blackLevel', label: 'Black level', kind: 'number', decimals: 2 },
      { key: 'frameRateLimit', label: 'Frame rate limit', kind: 'toggle' },
      { key: 'frameRate', label: 'Frame rate', kind: 'number', unit: 'FPS', decimals: 2, log: true, enabledBy: 'frameRateLimit' },
    ],
  },
];

export type CameraState = 'online' | 'connecting' | 'offline' | 'error';

export interface CameraDevice {
  serialNumber: string;
  model: string;
}

/** Values the camera is running with. Read only. */
export interface CameraCurrentValues {
  exposureUs?: number | null;
  exposureAuto?: string | null;
  gainDb?: number | null;
  gainAuto?: string | null;
  balanceWhiteAuto?: string | null;
  gamma?: number | null;
  blackLevel?: number | null;
  fps?: number | null;
  offsetX?: number | null;
  offsetY?: number | null;
  width?: number | null;
  height?: number | null;
}

export interface CameraStatus {
  status: CameraState;
  message: string;
  model?: string;
  serialNumber?: string;
  pixelFormat?: string;
  sensorWidth?: number | null;
  sensorHeight?: number | null;
  measuredFps: number;
  frameId: number;
  devices: CameraDevice[];
  current?: CameraCurrentValues;
  controls?: Partial<Record<CameraParamKey, CameraControl>>;
  /** Saved features the camera rejected when it connected. */
  paramErrors?: Partial<Record<CameraParamKey, string>>;
}

export const DEFAULT_CAMERA_SETTINGS: CameraSettings = { serialNumber: '', params: {} };

export function parseCameraSettings(data: Record<string, unknown>): CameraSettings {
  return {
    serialNumber: typeof data.serialNumber === 'string' ? data.serialNumber.trim() : '',
    params: data.params && typeof data.params === 'object' ? (data.params as CameraParams) : {},
  };
}

export function parseCameraStatus(data: Record<string, unknown>): CameraStatus {
  const state = data.status;
  return {
    ...(data as Partial<CameraStatus>),
    status: state === 'online' || state === 'connecting' || state === 'error' ? state : 'offline',
    message: typeof data.message === 'string' ? data.message : '',
    measuredFps: typeof data.measuredFps === 'number' ? data.measuredFps : 0,
    frameId: typeof data.frameId === 'number' ? data.frameId : 0,
    devices: Array.isArray(data.devices) ? (data.devices as CameraDevice[]) : [],
  };
}

export const CAMERA_STATE_LABEL: Record<CameraState, string> = {
  online: 'Live',
  connecting: 'Connecting',
  offline: 'Offline',
  error: 'Error',
};
