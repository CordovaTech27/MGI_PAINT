export interface GeneralSettings {
  captureDir: string;
}

export type GeneralPathKey = keyof GeneralSettings;

export const DEFAULT_GENERAL_SETTINGS: GeneralSettings = {
  captureDir: '',
};

export const GENERAL_PATH_FIELDS: { key: GeneralPathKey; label: string; hint: string }[] = [
  {
    key: 'captureDir',
    label: 'Capture folder',
    hint: 'Images saved on each trigger, in one folder per day',
  },
];

function readText(data: Record<string, unknown>, key: GeneralPathKey): string {
  const value = data[key];
  return typeof value === 'string' ? value.trim() : '';
}

export function parseGeneralSettings(data: Record<string, unknown>): {
  settings: GeneralSettings;
  defaults: GeneralSettings;
} {
  const defaults = (data.defaults && typeof data.defaults === 'object' ? data.defaults : {}) as Record<
    string,
    unknown
  >;
  const read = (source: Record<string, unknown>): GeneralSettings => ({
    captureDir: readText(source, 'captureDir'),
  });
  return { settings: read(data), defaults: read(defaults) };
}

export function validateFolderPath(path: string): string | null {
  if (path.length > 1024) return 'Path must be 1024 characters or less';
  if (path && !/^([a-zA-Z]:[\\/]|\\\\|\/)/.test(path)) {
    return 'Enter a full folder path, for example D:\\MG-Paint\\captures';
  }
  return null;
}
