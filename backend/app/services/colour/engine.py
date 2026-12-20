"""Hood colour & finish engine — Multi-ROI CIE L*a*b* + CIEDE2000 + Auto-ROI around glare.

Implements the exact inspection pipeline from `hood_colour_test.py`:
  1. Light 3x3 Gaussian denoise for colour & glare masking
  2. Multi-ROI placement: automatic around the largest red glare region, or manual/default grid
  3. Per-ROI glare, dark/shadow (with near-black paint fallback), and chroma-spread rejection
  4. Robust median CIE L*a*b* (D65) per ROI + multi-ROI aggregation (requires >= min_valid_rois)
  5. CIEDE2000 comparison against master colours
  6. White-master finish check (Pearl vs Candy) on raw unblurred pixels via local-median flake density
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

ALGORITHM_VERSION = 5  # 5: Multi-ROI + auto-glare placement + raw-pixel fine-mica finish check

GRAIN_ESTIMATORS = ("robust", "std")


@dataclass
class Settings:
    # ROI placement
    auto_roi_around_glare: bool = True
    roi_count: int = 4
    min_valid_rois: int = 3
    roi_size_pct: float = 10.0  # ROI square width as % of image width
    manual_rois: tuple[tuple[float, float], ...] = ()  # optional manual (cx, cy) fractions in 0..1
    # Legacy/manual fallback circle (used by colour picker or when manual single-circle is needed)
    roi_cx: float = 0.5
    roi_cy: float = 0.25
    roi_r: float = 0.05
    # Glare, dark & uniformity thresholds
    glare_thresh: int = 242       # >= 2 channels >= this -> glare
    dark_thresh: int = 18         # all channels <= this -> dark / shadow
    max_glare_pct: float = 20.0   # reject ROI if glare exceeds this %
    max_chroma_std: float = 7.0   # reject ROI if a*/b* MAD exceeds this (edge / fixture)
    # Colour matching
    tolerance_de: float = 3.0     # CIEDE2000 limit
    ambiguity_de: float = 1.0
    # Finish (Pearl vs Candy) — checked when matched master name contains a token in finish_masters
    finish_masters: str = "white"
    finish_min_density: float = 2.0  # flakes per 10,000 valid px
    # Compatibility fields used by diagnostic views
    sparkle_kernel: int = 7
    sparkle_grain_threshold: float = 1.86
    sparkle_min_flake_density: float = 2.0
    sparkle_min_grain_pct: float = 50.0
    grain_sigma_small: float = 0.7
    grain_sigma_flake: float = 2.0
    srgb_encoded: bool = True

    @property
    def clip_level(self) -> int:
        return self.glare_thresh

    @property
    def dark_level(self) -> int:
        return self.dark_thresh

    @property
    def max_clipped_fraction(self) -> float:
        return self.max_glare_pct / 100.0


# ----------------------------------------------------------------------------
# Colour science: sRGB <-> CIE L*a*b* (D65) and CIEDE2000
# ----------------------------------------------------------------------------

_M_RGB2XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ],
    dtype=np.float64,
)
_D65 = np.array([0.95047, 1.0, 1.08883], dtype=np.float64)


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1.0 / 2.4) - 0.055)


def rgb_linear_to_lab(rgb: np.ndarray) -> np.ndarray:
    xyz = np.asarray(rgb, dtype=np.float64) @ _M_RGB2XYZ.T / _D65
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def lab_to_rgb8(lab) -> tuple[int, int, int]:
    L, a, b = (float(v) for v in lab)
    fy = (L + 16.0) / 116.0
    f = np.array([fy + a / 500.0, fy, fy - b / 200.0], dtype=np.float64)
    xyz = np.where(f**3 > 216 / 24389, f**3, (116 * f - 16) / (24389 / 27)) * _D65
    rgb = linear_to_srgb(np.linalg.solve(_M_RGB2XYZ, xyz))
    r, g, bl = (int(round(v * 255)) for v in rgb)
    return r, g, bl


def bgr8_to_lab(bgr: np.ndarray, srgb_encoded: bool = True) -> np.ndarray:
    """(...,3) BGR uint8 -> (...,3) CIE L*a*b* (D65)."""
    rgb = np.asarray(bgr, dtype=np.float64)[..., ::-1] / 255.0
    if srgb_encoded:
        rgb = srgb_to_linear(rgb)
    return rgb_linear_to_lab(rgb)


def ciede2000(lab1, lab2) -> float:
    """Standard CIEDE2000 colour difference."""
    L1, a1, b1 = (float(v) for v in lab1)
    L2, a2, b2 = (float(v) for v in lab2)
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cm = 0.5 * (C1 + C2)
    G = 0.5 * (1.0 - math.sqrt(Cm**7 / (Cm**7 + 25.0**7)))
    a1p, a2p = (1.0 + G) * a1, (1.0 + G) * a2
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360.0 if C1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360.0 if C2p else 0.0
    dLp, dCp = L2 - L1, C2p - C1p
    if C1p * C2p == 0:
        dhp = 0.0
    else:
        dhp = h2p - h1p
        dhp -= 360.0 if dhp > 180.0 else -360.0 if dhp < -180.0 else 0.0
    dHp = 2.0 * math.sqrt(C1p * C2p) * math.sin(math.radians(dhp / 2.0))
    Lpm, Cpm = 0.5 * (L1 + L2), 0.5 * (C1p + C2p)
    if C1p * C2p == 0:
        hpm = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        hpm = 0.5 * (h1p + h2p)
    else:
        hpm = 0.5 * (h1p + h2p + 360.0) if h1p + h2p < 360.0 else 0.5 * (h1p + h2p - 360.0)
    T = (
        1.0
        - 0.17 * math.cos(math.radians(hpm - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * hpm))
        + 0.32 * math.cos(math.radians(3.0 * hpm + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * hpm - 63.0))
    )
    dTheta = 30.0 * math.exp(-(((hpm - 275.0) / 25.0) ** 2))
    Rc = 2.0 * math.sqrt(Cpm**7 / (Cpm**7 + 25.0**7))
    Sl = 1.0 + 0.015 * (Lpm - 50.0) ** 2 / math.sqrt(20.0 + (Lpm - 50.0) ** 2)
    Sc, Sh = 1.0 + 0.045 * Cpm, 1.0 + 0.015 * Cpm * T
    Rt = -math.sin(math.radians(2.0 * dTheta)) * Rc
    return math.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def lab_to_lch(lab) -> tuple[float, float, float]:
    L, a, b = (float(v) for v in lab)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360.0


def colour_deltas(sample, reference) -> dict[str, float]:
    L1, C1, h1 = lab_to_lch(sample)
    L2, C2, h2 = lab_to_lch(reference)
    dh = (h1 - h2 + 180.0) % 360.0 - 180.0
    dH = 2.0 * math.sqrt(C1 * C2) * math.sin(math.radians(dh / 2.0))
    return {"E00": ciede2000(reference, sample), "L": L1 - L2, "C": C1 - C2, "H": dH, "h": dh}


# ----------------------------------------------------------------------------
# Pixel masking, Auto-ROI around glare, and Finish (Pearl vs Candy)
# ----------------------------------------------------------------------------

CHANNELS = ("blue", "green", "red")


def pixel_masks(patch: np.ndarray, s: Settings):
    """Per-pixel usability: glare (>=2 channels >= glare_thresh), dark (max channel <= dark_thresh)."""
    sat = patch >= s.glare_thresh
    glare = sat.sum(axis=2) >= 2
    dark = patch.max(axis=2) <= s.dark_thresh
    valid = ~glare & ~dark
    return valid, valid, sat, glare


def default_roi_centers(count: int, cx: float = 0.50, cy: float = 0.25) -> list[tuple[float, float]]:
    """Spread `count` ROIs evenly around `(cx, cy)`."""
    if count <= 1:
        return [(cx, cy)]
    if count <= 4:
        span = 0.60
        lo = max(0.08, cx - span / 2)
        hi = min(0.92, cx + span / 2)
        xs = np.linspace(lo, hi, count)
        return [(float(x), cy) for x in xs]
    cols = math.ceil(count / 2)
    span = 0.60
    lo = max(0.08, cx - span / 2)
    hi = min(0.92, cx + span / 2)
    xs = np.linspace(lo, hi, cols)
    y_top = max(0.08, cy - 0.08)
    y_bot = min(0.92, cy + 0.08)
    pts = [(float(x), y_top) for x in xs] + [(float(x), y_bot) for x in xs]
    return pts[:count]


def _roi_half(width: int, s: Settings) -> int:
    return max(12, int(width * (s.roi_size_pct / 100.0) / 2.0))


def _clamp_roi_frac(cx: float, cy: float, half: int, w: int, h: int) -> tuple[float, float]:
    min_x, max_x = half / max(w, 1), 1.0 - half / max(w, 1)
    min_y, max_y = half / max(h, 1), 1.0 - half / max(h, 1)
    return float(min(max(cx / w, min_x), max_x)), float(min(max(cy / h, min_y), max_y))


def _roi_centers_overlap(a: tuple[float, float], b: tuple[float, float], half: int, w: int, h: int) -> bool:
    return abs(a[0] - b[0]) * w < half * 1.6 and abs(a[1] - b[1]) * h < half * 1.6


def _roi_center_usable(frame: np.ndarray, clean: np.ndarray, center: tuple[float, float], half: int, s: Settings) -> bool:
    """True when this auto ROI would pass the same glare/paint checks used for measurement."""
    h, w = clean.shape[:2]
    spot = _measure_roi_box(frame, clean, int(center[0] * w), int(center[1] * h), half, s)
    return bool(spot.good)


def auto_rois_around_glare(frame: np.ndarray, s: Settings, count: int) -> list[tuple[float, float]] | None:
    """Find the largest glare region and place `count` usable ROIs around it.

    Preferred order is left, above, right, then below. If the spot above the light
    is off the image or still on glare, that ROI is moved below the light.
    """
    clean = cv2.GaussianBlur(frame, (3, 3), 0)
    h, w = clean.shape[:2]
    _, _, _, glare = pixel_masks(clean, s)
    n_labels, _, stats, _ = cv2.connectedComponentsWithStats(glare.astype(np.uint8), connectivity=8)
    if n_labels <= 1:
        return None
    best_i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[best_i, cv2.CC_STAT_AREA] < 20:
        return None

    gx, gy, gw, gh, _ = stats[best_i]
    gcx = gx + gw / 2.0
    gcy = gy + gh / 2.0
    half = _roi_half(w, s)
    pad = max(8, int(half * 0.25))
    below_y = gy + gh + half + pad
    further_below_y = below_y + half

    candidates = [
        (gx - half - pad, gcy),
        (gcx, gy - half - pad),
        (gx + gw + half + pad, gcy),
        (gcx, below_y),
        (gx - half - pad, gy + gh + half + pad),
        (gx + gw + half + pad, gy + gh + half + pad),
        (gx + gw * 0.25, below_y),
        (gx + gw * 0.75, below_y),
        (gcx, further_below_y),
        (gx - half - pad, gy - half - pad),
        (gx + gw + half + pad, gy - half - pad),
        (gx + gw * 0.25, gy - half - pad),
        (gx + gw * 0.75, gy - half - pad),
    ]

    picked: list[tuple[float, float]] = []
    leftovers: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for cx, cy in candidates:
        center = _clamp_roi_frac(cx, cy, half, w, h)
        key = (round(center[0], 5), round(center[1], 5))
        if key in seen:
            continue
        seen.add(key)
        if any(_roi_centers_overlap(center, other, half, w, h) for other in picked):
            continue
        if _roi_center_usable(frame, clean, center, half, s):
            picked.append(center)
            if len(picked) >= count:
                return picked[:count]
        else:
            leftovers.append(center)

    for center in leftovers:
        if any(_roi_centers_overlap(center, other, half, w, h) for other in picked):
            continue
        picked.append(center)
        if len(picked) >= count:
            break
    return picked[:count] if picked else None


@dataclass
class Sparkle:
    count: int = 0
    density: float = 0.0       # coarse flakes per 10k valid px
    density_fine: float = 0.0  # fine mica flakes per 10k valid px
    contrast: float = 0.0
    grain: float = 0.0
    grain_std: float = 0.0
    noise_sigma: float = 0.0
    threshold: float = 0.0
    points: list = field(default_factory=list)


def measure_sparkle(raw_patch_bgr: np.ndarray, valid: np.ndarray, s: Settings) -> Sparkle:
    """Measure mica sparkle density from raw (unblurred) pixels inside one ROI."""
    gray = cv2.cvtColor(raw_patch_bgr, cv2.COLOR_BGR2GRAY)
    diff = gray.astype(np.float32) - cv2.medianBlur(gray, s.sparkle_kernel).astype(np.float32)
    safe = cv2.erode(valid.astype(np.uint8), np.ones((s.sparkle_kernel + 2,) * 2, np.uint8)).astype(bool)
    d = diff[safe]
    if d.size < 500:
        return Sparkle()
    noise = float(1.4826 * np.median(np.abs(d - np.median(d))))

    def count_flakes(thr: float) -> tuple[int, float]:
        cand = ((diff > thr) & safe).astype(np.uint8)
        n, _, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
        cnt = sum(1 for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] <= 40)
        return cnt, cnt / d.size * 10_000

    thr_coarse = max(10.0, 6.0 * noise)
    thr_fine = max(5.0, 3.5 * noise)
    cnt_c, dens_c = count_flakes(thr_coarse)
    _, dens_f = count_flakes(thr_fine)
    return Sparkle(
        count=cnt_c,
        density=dens_c,
        density_fine=dens_f,
        noise_sigma=noise,
        threshold=thr_coarse,
    )


def is_pearl_finish(
    grain: float,
    density: float,
    s: Settings,
    grain_pct: float | None = None,
    density_fine: float = 0.0,
    noise_sigma: float = 0.0,
    lightness: float | None = None,
) -> bool:
    """Classify PEARL vs CANDY from coarse or fine-mica flake density."""
    limit = s.finish_min_density
    if density >= limit:
        return True
    if density_fine >= limit and noise_sigma < 2.0 and lightness is not None and lightness >= 40.0:
        return True
    return False


def should_check_finish(master_name: str, s: Settings) -> bool:
    """Return True when the matched master name contains a token in `s.finish_masters` (default 'white')."""
    tokens = [t.strip().lower() for t in (s.finish_masters or "").split(",") if t.strip()]
    return bool(tokens and master_name and any(t in master_name.lower() for t in tokens))


# ----------------------------------------------------------------------------
# Multi-ROI Measurement
# ----------------------------------------------------------------------------


@dataclass
class Spot:
    x: int
    y: int
    size: int
    lab: np.ndarray | None = None
    rgb8: tuple = (0, 0, 0)
    clipped_fraction: float = 0.0
    chroma_std: float = 0.0
    sparkle: Sparkle = field(default_factory=Sparkle)
    good: bool = False
    reject_reason: str = ""
    warning: str = ""


@dataclass
class Measurement:
    spots: list[Spot]
    lab: np.ndarray | None
    rgb8: tuple
    density: float
    contrast: float
    grain: float
    sparkle: bool
    n_good: int
    ok: bool
    message: str
    warning: str = ""
    density_fine: float = 0.0
    noise_sigma: float = 0.0


def roi_pixels(shape, s: Settings) -> tuple[int, int, int]:
    h, w = shape[:2]
    r = _roi_half(w, s)
    return int(s.roi_cx * w), int(s.roi_cy * h), r


def _measure_roi_box(frame: np.ndarray, clean: np.ndarray, cx: int, cy: int, half: int, s: Settings) -> Spot:
    h, w = clean.shape[:2]
    x0, y0 = max(0, cx - half), max(0, cy - half)
    x1, y1 = min(w, cx + half), min(h, cy + half)
    spot = Spot(cx, cy, 2 * half)
    patch = clean[y0:y1, x0:x1]
    if patch.size == 0 or patch.shape[0] < 16 or patch.shape[1] < 16:
        spot.reject_reason = "outside image"
        return spot

    total = max(patch.shape[0] * patch.shape[1], 1)
    valid_m, _, _, glare_m = pixel_masks(patch, s)
    dark_m = patch.max(axis=2) <= s.dark_thresh
    glare_pct = 100.0 * float(glare_m.sum()) / total
    dark_pct = 100.0 * float(dark_m.sum()) / total
    spot.clipped_fraction = glare_pct / 100.0

    use_mask = valid_m
    if valid_m.sum() < 0.25 * total and glare_pct <= s.max_glare_pct and dark_pct >= 65.0:
        use_mask = ~glare_m
        spot.warning = "dark paint (near black)"

    if glare_pct > s.max_glare_pct:
        spot.reject_reason = f"Glare {glare_pct:.0f}%"
        return spot
    if use_mask.sum() < 0.25 * total:
        spot.reject_reason = "Too dark/invalid"
        return spot

    lab_px = bgr8_to_lab(patch[use_mask], s.srgb_encoded)
    spot.lab = np.median(lab_px, axis=0)
    ab = lab_px[:, 1:]
    spot.chroma_std = float(np.mean(1.4826 * np.median(np.abs(ab - np.median(ab, axis=0)), axis=0)))
    spot.rgb8 = lab_to_rgb8(spot.lab)
    # Raw (unblurred) pixels for fine-mica flake detection
    spot.sparkle = measure_sparkle(frame[y0:y1, x0:x1], use_mask, s)

    if spot.chroma_std > s.max_chroma_std:
        spot.reject_reason = f"Edge/mixed (std={spot.chroma_std:.1f})"
    else:
        spot.good = True
    return spot


def measure_circle(frame: np.ndarray, s: Settings, circle=None) -> Measurement:
    """Measure the frame using multi-ROI (auto around glare or default grid), or a single explicit `circle`."""
    clean = cv2.GaussianBlur(frame, (3, 3), 0)
    h, w = clean.shape[:2]

    if circle is not None:
        cx, cy, r = (int(v) for v in circle)
        spot = _measure_roi_box(frame, clean, cx, cy, max(8, r), s)
        return combine([spot], s, min_required=1)

    half = _roi_half(w, s)
    centers = auto_rois_around_glare(frame, s, s.roi_count) if s.auto_roi_around_glare else None
    if not centers:
        if not s.auto_roi_around_glare and len(s.manual_rois) == s.roi_count:
            centers = list(s.manual_rois)
        else:
            centers = default_roi_centers(s.roi_count, s.roi_cx, s.roi_cy)

    spots = [_measure_roi_box(frame, clean, int(xf * w), int(yf * h), half, s) for xf, yf in centers]
    return combine(spots, s, min_required=min(s.min_valid_rois, len(spots)))


def combine(spots: list[Spot], s: Settings, min_required: int | None = None) -> Measurement:
    good = [p for p in spots if p.good and p.lab is not None]
    need = min_required if min_required is not None else min(s.min_valid_rois, max(1, len(spots)))
    if len(good) < need:
        msg = (
            spots[0].reject_reason
            if len(spots) == 1 and spots[0].reject_reason
            else f"Poor image quality: only {len(good)}/{len(spots)} valid ROIs (need {need})"
        )
        return Measurement(spots, None, (0, 0, 0), 0.0, 0.0, 0.0, False, len(good), False, msg)

    lab = np.median(np.stack([p.lab for p in good]), axis=0)
    dens = float(np.median([p.sparkle.density for p in good]))
    dens_fine = float(np.median([p.sparkle.density_fine for p in good]))
    noise = float(np.median([p.sparkle.noise_sigma for p in good]))
    warning = next((p.warning for p in good if p.warning), "")
    pearl = is_pearl_finish(0.0, dens, s, density_fine=dens_fine, noise_sigma=noise, lightness=float(lab[0]))
    return Measurement(
        spots, lab, lab_to_rgb8(lab), dens, 0.0, 0.0, pearl, len(good), True, "", warning, dens_fine, noise
    )


# ----------------------------------------------------------------------------
# Masters and matching
# ----------------------------------------------------------------------------


@dataclass
class Master:
    name: str
    lab: list
    tolerance: float | None = None
    aliases: list = field(default_factory=list)
    id: str = ""
    applies_to: str = "both"  # hood | roof | both


@dataclass
class MatchResult:
    status: str  # MATCH | AMBIGUOUS | NO MATCH | NO READING
    name: str
    delta_e: float
    tolerance: float
    candidates: list
    note: str


def identify(masters: list[Master], m: Measurement, s: Settings) -> MatchResult:
    """Nearest master colour by CIEDE2000, accepted only inside tolerance."""
    if not m.ok or m.lab is None or not masters:
        note = m.message if not m.ok else "no active master colours"
        return MatchResult("NO READING", "", 0.0, s.tolerance_de, [], note)
    scored = sorted(((ciede2000(m.lab, x.lab), x) for x in masters), key=lambda t: t[0])
    cands = [(x.name, round(d, 2)) for d, x in scored[:3]]
    d, best = scored[0]
    tol = best.tolerance if best.tolerance is not None else s.tolerance_de
    if d > tol:
        return MatchResult("NO MATCH", "", d, tol, cands, f"nearest is {best.name} at dE {d:.2f} > tolerance {tol:.1f}")
    other = next(((od, ox) for od, ox in scored[1:] if ox.name.lower() != best.name.lower()), None)
    if other is not None and other[0] - d < s.ambiguity_de and other[0] <= tol:
        return MatchResult("AMBIGUOUS", best.name, d, tol, cands, f"also close to {other[1].name} (dE {other[0]:.2f})")
    return MatchResult("MATCH", best.name, d, tol, cands, "")


# ----------------------------------------------------------------------------
# Visual diagnostics (Validity mask, Paint / Grain strip, Stats)
# ----------------------------------------------------------------------------

GRAIN_VIEW_GAIN = 12.0
TEXTURE_SIGMAS = (0.7, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0)

VALIDITY_CLASSES = {
    1: ("valid paint", (0, 200, 0)),
    5: ("GLARE (excluded)", (0, 0, 255)),
    6: ("dark / shadow (excluded)", (170, 0, 170)),
}


@dataclass
class Texture:
    n: int = 0
    mean: float = 0.0
    lab: np.ndarray | None = None
    bands: list = field(default_factory=list)
    grain: float = 0.0
    kurtosis: float = 0.0


def classify_pixels(box: np.ndarray, inside: np.ndarray, s: Settings) -> np.ndarray:
    valid, _, _, glare = pixel_masks(box, s)
    dark = box.max(axis=2) <= s.dark_thresh
    lab = np.zeros(box.shape[:2], np.uint8)
    lab[inside & valid] = 1
    lab[inside & dark & ~glare] = 6
    lab[inside & glare] = 5
    return lab


def validity_overlay(box: np.ndarray, lab: np.ndarray, alpha: float = 0.5) -> np.ndarray:
    img = box.astype(np.float32)
    out = img * 0.3
    for key, (_, col) in VALIDITY_CLASSES.items():
        m = lab == key
        out[m] = img[m] * (1 - alpha) + np.array(col, np.float32) * alpha
    return out.astype(np.uint8)


def validity_report(frame: np.ndarray, s: Settings, circle=None) -> dict:
    h, w = frame.shape[:2]
    cx, cy, r = (int(v) for v in circle) if circle else roi_pixels(frame.shape, s)
    x0, y0, x1, y1 = max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1)
    box = frame[y0:y1, x0:x1]
    if box.shape[0] < 16 or box.shape[1] < 16:
        return {"status": "FAIL", "text": "ROI outside image", "pct": {}, "sat": {}, "colour_pct": 0.0, "grain_pct": 0.0}
    inside = np.ones(box.shape[:2], bool)
    lab = classify_pixels(box, inside, s)
    sat = box >= s.glare_thresh
    n = max(int(inside.sum()), 1)
    pct = {k: 100.0 * float((lab == k).sum()) / n for k in VALIDITY_CLASSES}
    satp = {name: 100.0 * float(sat[..., i].sum()) / n for i, name in enumerate(CHANNELS)}
    colour_pct = pct[1]
    status = "FAIL" if pct[5] > s.max_glare_pct else "OK"
    text = f"Glare check: {status}\n  valid {pct[1]:.1f}%   glare {pct[5]:.1f}%   dark {pct[6]:.1f}%"
    return {"status": status, "text": text, "pct": pct, "sat": satp, "colour_pct": colour_pct, "grain_pct": colour_pct}


def grain_images(frame: np.ndarray, s: Settings, circle=None, size: int = 400):
    h, w = frame.shape[:2]
    cx, cy, r = (int(v) for v in circle) if circle else roi_pixels(frame.shape, s)
    x0, y0, x1, y1 = max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1)
    box = frame[y0:y1, x0:x1]
    if box.size == 0:
        return None, None
    gray = cv2.cvtColor(box, cv2.COLOR_BGR2GRAY).astype(np.float32)
    resid = gray - cv2.medianBlur(gray.astype(np.uint8), s.sparkle_kernel).astype(np.float32)
    view = np.clip(128 + resid * GRAIN_VIEW_GAIN, 0, 255).astype(np.uint8)
    z = size / max(box.shape[:2])
    paint = cv2.resize(box, None, fx=z, fy=z, interpolation=cv2.INTER_NEAREST)
    view = cv2.resize(cv2.cvtColor(view, cv2.COLOR_GRAY2BGR), None, fx=z, fy=z, interpolation=cv2.INTER_NEAREST)
    return paint, view


def validity_image(frame: np.ndarray, s: Settings, circle=None, size: int = 400):
    h, w = frame.shape[:2]
    cx, cy, r = (int(v) for v in circle) if circle else roi_pixels(frame.shape, s)
    x0, y0, x1, y1 = max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1)
    box = frame[y0:y1, x0:x1]
    if box.size == 0:
        return None
    img = validity_overlay(box, classify_pixels(box, np.ones(box.shape[:2], bool), s))
    z = size / max(box.shape[:2])
    return cv2.resize(img, None, fx=z, fy=z, interpolation=cv2.INTER_NEAREST)


def colour_stats(frame: np.ndarray, s: Settings, circle=None) -> dict:
    h, w = frame.shape[:2]
    cx, cy, r = (int(v) for v in circle) if circle else roi_pixels(frame.shape, s)
    x0, y0, x1, y1 = max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1)
    box = frame[y0:y1, x0:x1]
    if box.shape[0] < 16 or box.shape[1] < 16:
        return {}
    valid, _, _, _ = pixel_masks(box, s)
    if valid.sum() < 50:
        return {"pixels": int(valid.sum())}
    px = box[valid]
    lab_px = bgr8_to_lab(px, s.srgb_encoded)
    rgb = px[:, ::-1].astype(np.float64)
    return {
        "pixels": int(valid.sum()),
        "areaPx": int(box.shape[0] * box.shape[1]),
        "labMedian": np.median(lab_px, axis=0).tolist(),
        "labMean": lab_px.mean(axis=0).tolist(),
        "labStd": lab_px.std(axis=0).tolist(),
        "rgbMean": rgb.mean(axis=0).tolist(),
        "rgbMedian": np.median(rgb, axis=0).tolist(),
        "rgbStd": rgb.std(axis=0).tolist(),
    }


def frame_brightness(frame: np.ndarray, s: Settings, step: int = 8) -> dict:
    small = frame[::step, ::step]
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return {
        "meanGrey": float(grey.mean()),
        "p99": float(np.percentile(grey, 99)),
        "clippedPct": 100.0 * float(((small >= s.glare_thresh).sum(axis=2) >= 2).mean()),
    }


def texture_profile(frame: np.ndarray, s: Settings, circle, region: str = "inside") -> Texture:
    return Texture()


def zoom_view(frame: np.ndarray, centre, window: int, out: int, mode: str = "stretch", s: Settings | None = None,
              circle=None, ref_circle=None):
    s = s or Settings()
    h, w = frame.shape[:2]
    cx, cy = int(centre[0]), int(centre[1])
    half = max(8, min(window // 2, h // 2, w // 2))
    x0, y0 = min(max(0, cx - half), max(0, w - 2 * half)), min(max(0, cy - half), max(0, h - 2 * half))
    box = frame[y0:y0 + 2 * half, x0:x0 + 2 * half]
    if mode == "validity":
        img = validity_overlay(box, classify_pixels(box, np.ones(box.shape[:2], bool), s))
    elif mode == "grain":
        g = cv2.cvtColor(box, cv2.COLOR_BGR2GRAY).astype(np.float32)
        res = g - cv2.medianBlur(g.astype(np.uint8), s.sparkle_kernel).astype(np.float32)
        img = cv2.cvtColor(np.clip(128 + res * GRAIN_VIEW_GAIN, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    elif mode == "stretch":
        f = box.astype(np.float32)
        lo, hi = np.percentile(f, 0.5), np.percentile(f, 99.5)
        img = np.clip((f - lo) / max(hi - lo, 1) * 255, 0, 255).astype(np.uint8)
    else:
        img = box.copy()
    z = out / img.shape[0]
    img = cv2.resize(img, (out, int(img.shape[1] * z)), interpolation=cv2.INTER_NEAREST if z >= 1 else cv2.INTER_AREA)
    return img, x0, y0, z
