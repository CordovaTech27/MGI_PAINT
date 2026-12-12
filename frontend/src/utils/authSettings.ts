export interface AuthSettings {
  jwtExpiryHours: number;
}

export const DEFAULT_AUTH_SETTINGS: AuthSettings = {
  jwtExpiryHours: 8760,
};

export function parseAuthSettings(data: Record<string, unknown>): AuthSettings {
  const hours =
    typeof data.jwtExpiryHours === 'number' && Number.isFinite(data.jwtExpiryHours)
      ? data.jwtExpiryHours
      : DEFAULT_AUTH_SETTINGS.jwtExpiryHours;
  return { jwtExpiryHours: hours };
}

export function validateAuthSettings(settings: AuthSettings): string | null {
  const hours = settings.jwtExpiryHours;
  if (!Number.isFinite(hours) || hours < 1 || hours > 8760) {
    return 'JWT expiry must be between 1 and 8760 hours';
  }
  return null;
}

export function formatJwtExpirySummary(hours: number): string {
  if (hours === 8760) return '1 year';
  if (hours >= 24 && hours % 24 === 0) {
    const days = hours / 24;
    return `${days} day${days === 1 ? '' : 's'}`;
  }
  return `${hours} hour${hours === 1 ? '' : 's'}`;
}
