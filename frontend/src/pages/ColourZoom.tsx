import { MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { NumberInput } from '../components/NumberInput';
import { api, ColourSettings, Position } from '../utils/colour';

const VIEW = 720;
const MIN_ZOOM = 0.25;
const MAX_ZOOM = 24;

type Mode = 'plain' | 'stretch' | 'grain' | 'validity';
const MODES: { value: Mode; label: string }[] = [
  { value: 'plain', label: 'Plain' },
  { value: 'stretch', label: 'Contrast' },
  { value: 'grain', label: 'Grain' },
  { value: 'validity', label: 'Validity (glare)' },
];

interface TextureSide {
  pixels: number;
  grain: number;
  kurtosis: number;
  lab: [number, number, number] | null;
  bands: number[];
}

interface TextureResult {
  scales: string[];
  selected: TextureSide;
  reference: TextureSide;
  deltaE: number | null;
  threshold: number;
}

interface Props {
  token: string;
  sampleId: string;
  position: Position;
  draft: ColourSettings;
  /** Measured circle in image pixels: x, y, radius. */
  circle: [number, number, number];
  onClose: () => void;
}

function verdict(texture: TextureResult): string {
  const { selected, reference, deltaE, threshold } = texture;
  const dg = selected.grain - reference.grain;
  const dk = Math.abs(selected.kurtosis - reference.kurtosis);
  if (Math.abs(dg) < 0.1 && dk < 0.5) {
    return `No measurable texture difference. Neither area shows resolved flakes at this camera scale; they differ only in colour (ΔE ${deltaE?.toFixed(1) ?? '—'}), so grain cannot tell them apart on this image.`;
  }
  const side = dg >= 0.1 ? `GRAINIER than the reference (${dg >= 0 ? '+' : ''}${dg.toFixed(2)}): sparkle is likely in the selection.` : `SMOOTHER than the reference (${dg.toFixed(2)}).`;
  return `Selected area is ${side}\n(threshold ${threshold.toFixed(2)}: selected grain ${selected.grain >= threshold ? '≥' : '<'} threshold)`;
}

export function ColourZoom({ token, sampleId, position, draft, circle: circleProp, onClose }: Props) {
  const circle = useMemo<[number, number, number]>(
    () => [circleProp[0], circleProp[1], circleProp[2]],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [circleProp[0], circleProp[1], circleProp[2]],
  );
  const [centre, setCentre] = useState<[number, number]>([circle[0], circle[1]]);
  const [zoom, setZoom] = useState(() => Math.max(1, Math.min(16, Math.round(VIEW / (circle[2] * 2.6)))));
  const [mode, setMode] = useState<Mode>('stretch');
  const [showCircle, setShowCircle] = useState(true);
  const [reference, setReference] = useState<[number, number, number] | null>(null);
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [texture, setTexture] = useState<TextureResult | null>(null);
  const viewRef = useRef({ x0: 0, y0: 0, scale: 1 });
  const dragRef = useRef<{ x: number; y: number } | null>(null);
  const requestRef = useRef(0);
  const urlRef = useRef<string | null>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  useEffect(() => () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
  }, []);

  // picture
  useEffect(() => {
    const mine = ++requestRef.current;
    const timer = window.setTimeout(async () => {
      try {
        const res = await fetch(`/api/colour/sample/${sampleId}/view`, {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({
            position,
            settings: draft,
            mode,
            centre,
            window: Math.max(16, Math.round(VIEW / zoom)),
            out: VIEW,
            circle: showCircle || mode === 'validity' ? circle : null,
            reference,
          }),
        });
        if (!res.ok) throw new Error((await res.json().catch(() => null))?.error || 'Could not draw the view');
        const meta = {
          x0: Number(res.headers.get('X-View-X0')),
          y0: Number(res.headers.get('X-View-Y0')),
          scale: Number(res.headers.get('X-View-Scale')) || 1,
        };
        const url = URL.createObjectURL(await res.blob());
        if (mine !== requestRef.current) {
          URL.revokeObjectURL(url);
          return;
        }
        if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        urlRef.current = url;
        viewRef.current = meta;
        setSrc(url);
        setError('');
      } catch (err) {
        if (mine === requestRef.current) setError(err instanceof Error ? err.message : 'Could not draw the view');
      }
    }, 80);
    return () => window.clearTimeout(timer);
  }, [sampleId, token, position, draft, mode, centre, zoom, showCircle, circle, reference]);

  // texture table: selected circle against the reference circle (or the ring around it)
  useEffect(() => {
    let cancelled = false;
    void api<TextureResult>(token, `/api/colour/sample/${sampleId}/texture`, 'POST', {
      position,
      settings: draft,
      circle,
      reference,
    })
      .then((data) => !cancelled && setTexture(data))
      .catch(() => !cancelled && setTexture(null));
    return () => {
      cancelled = true;
    };
  }, [sampleId, token, position, draft, circle, reference]);

  const clampZoom = (value: number) => Math.round(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value)) * 100) / 100;

  function onPointerDown(event: ReactPointerEvent<HTMLImageElement>) {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = { x: event.clientX, y: event.clientY };
  }

  function onPointerMove(event: ReactPointerEvent<HTMLImageElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const k = VIEW / rect.width / viewRef.current.scale; // screen px -> image px
    const dx = (event.clientX - drag.x) * k;
    const dy = (event.clientY - drag.y) * k;
    dragRef.current = { x: event.clientX, y: event.clientY };
    setCentre(([x, y]) => [x - dx, y - dy]);
  }

  function setReferenceAt(event: ReactMouseEvent<HTMLImageElement>) {
    event.preventDefault();
    const rect = event.currentTarget.getBoundingClientRect();
    const { x0, y0, scale } = viewRef.current;
    const px = (event.clientX - rect.left) * (VIEW / rect.width);
    const py = (event.clientY - rect.top) * (VIEW / rect.height);
    setReference([x0 + px / scale, y0 + py / scale, circle[2]]);
  }

  return createPortal(
    <>
      <div className="colour-dialog-backdrop" onClick={onClose} aria-hidden="true" />
      <div className="colour-zoom" role="dialog" aria-modal="true" aria-label="Zoom inspector">
        <div className="settings-modal__header">
          <h2>Zoom inspector — selected area vs surroundings</h2>
          <button type="button" className="settings-modal__close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </div>
        <div className="colour-zoom__body">
          <div className="colour-zoom__view" style={{ width: VIEW, height: VIEW }}>
            {src ? (
              <img
                src={src}
                alt="Zoomed view"
                draggable={false}
                style={{ width: VIEW, height: VIEW }}
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={() => (dragRef.current = null)}
                onContextMenu={setReferenceAt}
                onWheel={(event) => setZoom((z) => clampZoom(z * (event.deltaY < 0 ? 1.25 : 0.8)))}
              />
            ) : null}
          </div>
          <div className="colour-zoom__side">
            <label className="colour-zoom__zoom">
              Zoom (screen px per image px)
              <NumberInput value={zoom} min={MIN_ZOOM} max={MAX_ZOOM} step={0.25} onChange={(value) => setZoom(clampZoom(value))} />
            </label>
            <p className="colour-form__hint">
              Drag = pan, wheel = zoom. RIGHT-CLICK = set a reference circle of the same radius (for example on the hood); it is
              drawn in orange.
            </p>
            <div className="colour-tester__seg" role="group" aria-label="View mode">
              {MODES.map((item) => (
                <button key={item.value} type="button" className={mode === item.value ? 'is-on' : ''} onClick={() => setMode(item.value)}>
                  {item.label}
                </button>
              ))}
            </div>
            <label className="colour-form__check">
              <input type="checkbox" checked={showCircle} onChange={(event) => setShowCircle(event.target.checked)} />
              <span>Show measurement circle</span>
            </label>
            <div className="colour-zoom__buttons">
              <button type="button" className="settings-btn settings-btn--ghost" onClick={() => setCentre([circle[0], circle[1]])}>
                Re-centre on circle
              </button>
              <button type="button" className="settings-btn settings-btn--ghost" disabled={!reference} onClick={() => setReference(null)}>
                Reference = ring around circle
              </button>
            </div>
            {error ? <p className="settings-modal__error">{error}</p> : null}

            {texture ? (
              <pre className="colour-zoom__text">
                {[
                  `Selected circle (green): centre (${Math.round(circle[0])}, ${Math.round(circle[1])}) radius ${Math.round(circle[2])} px`,
                  reference
                    ? `Reference circle (orange): centre (${Math.round(reference[0])}, ${Math.round(reference[1])})`
                    : 'Reference: ring around the circle (1.15r – 2r). If the object is bigger than the ring (a plate) the ring is on the same object: right-click the surrounding paint.',
                  `valid px  selected ${texture.selected.pixels}   reference ${texture.reference.pixels}`,
                  '',
                  texture.selected.bands.length && texture.reference.bands.length
                    ? [
                        'Texture by scale (std of grey levels; px = flake size)',
                        `${'scale px'.padStart(9)} ${'selected'.padStart(9)} ${'reference'.padStart(9)} ${'ratio'.padStart(7)}`,
                        ...texture.scales.map((label, i) => {
                          const a = texture.selected.bands[i];
                          const b = texture.reference.bands[i];
                          return `${label.padStart(9)} ${a.toFixed(2).padStart(9)} ${b.toFixed(2).padStart(9)} ${(a / Math.max(b, 1e-6)).toFixed(2).padStart(7)}`;
                        }),
                        '',
                        `grain     selected ${texture.selected.grain.toFixed(2)}   reference ${texture.reference.grain.toFixed(2)}   diff ${(texture.selected.grain - texture.reference.grain).toFixed(2)}`,
                        `kurtosis  selected ${texture.selected.kurtosis.toFixed(2)}   reference ${texture.reference.kurtosis.toFixed(2)}   (3.0 = plain noise)`,
                        `colour difference ΔE2000 = ${texture.deltaE?.toFixed(2) ?? '—'}`,
                        '',
                        'VERDICT',
                        verdict(texture),
                      ].join('\n')
                    : 'Not enough usable pixels (glare / dark / edge). Move or resize the circle, or pick another reference.',
                ].join('\n')}
              </pre>
            ) : null}
          </div>
        </div>
      </div>
    </>,
    document.body,
  );
}
