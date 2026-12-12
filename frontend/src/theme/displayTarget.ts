/**
 * Production target display — Panasonic LH-32SL5ND (32" SL Series).
 *
 * Native panel: 1920 × 1080 (Full HD, 16:9)
 * Installed orientation: PORTRAIT → CSS viewport 1080 × 1920
 *
 * Dev laptop (e.g. Dell Inspiron 15): usually 1920 × 1080 landscape.
 * Preview the kiosk in Chrome DevTools → Dimensions → 1080 × 1920.
 */
export const DISPLAY_TARGET = {
  model: 'Panasonic LH-32SL5ND',
  sizeInches: 32,
  nativeWidth: 1920,
  nativeHeight: 1080,
  portraitWidth: 1080,
  portraitHeight: 1920,
  orientation: 'portrait' as const,
};
