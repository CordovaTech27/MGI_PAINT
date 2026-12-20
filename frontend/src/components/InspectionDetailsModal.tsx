import { ReactNode, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useAuth } from '../context/AuthContext';
import { api, formatLab } from '../utils/colour';
import { labText, num } from '../utils/colourAnalysis';
import {
  extraDetails,
  inspectionGlareMaskUrl,
  InspectionRecord,
  inspectionImageUrl,
  inspectionShowsFinish,
  inspectionStatusLabel,
  inspectionStatusTone,
  isProcessedWithoutScanning,
  isRoofWithoutColourCheck,
  isSingleToneRoofNotApplicable,
  sourceLabel,
} from '../utils/inspections';
import { Pairs, Section, Swatch } from './ColourAnalysisPanel';
import './InspectionDetailsModal.css';

type Row = [string, ReactNode];

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : '–');

function shown(rows: (Row | null)[]): Row[] {
  return rows.filter((row): row is Row => row !== null);
}

function optional(label: string, value: ReactNode): Row | null {
  return value === null || value === undefined || value === '' ? null : [label, value];
}

function triggerRows(record: InspectionRecord): Row[] {
  return shown([
    ['TraceID', typeof record.details?.traceId === 'string' && record.details.traceId ? record.details.traceId : record.vin],
    ['Source', sourceLabel(record.source)],
    ['Triggered', when(record.triggeredAt)],
    optional('VSN', typeof record.details?.vsn === 'string' ? record.details.vsn : null),
    optional('Expected colour', record.colour),
    ...extraDetails(record.details)
      .filter((row) => !['traceId', 'vsn', 'finish'].includes(row.key) && !row.key.startsWith('mes'))
      .map((row): Row => [row.label, row.value]),
  ]);
}

function resultRows(record: InspectionRecord): Row[] {
  const result = record.result;
  if (!result) return [];
  if (isProcessedWithoutScanning(record) || isSingleToneRoofNotApplicable(record) || isRoofWithoutColourCheck(record)) {
    return shown([
      ['Decision', <b>{inspectionStatusLabel(record)}</b>],
      isRoofWithoutColourCheck(record) ? null : optional('Actual colour', result.colour),
      optional('Expected colour', record.colour || (typeof result.expected?.colour === 'string' ? result.expected.colour : null)),
      optional('Position', typeof record.details?.position === 'string' ? record.details.position : result.position),
      ['Result', inspectionStatusLabel(record)],
    ]);
  }
  const rois = result.rois ?? [];
  const validRois = rois.filter((r) => r.good).length;
  return shown([
    ['Decision', <b>{inspectionStatusLabel(record)}</b>],
    [
      'Matched colour',
      <>
        {result.colour || '–'}
        {result.masterMatched === true || result.matchStatus === 'MATCH' || result.matchStatus === 'AMBIGUOUS'
          ? ' · PASS'
          : result.matchStatus
            ? ' · FAIL'
            : ''}
      </>,
    ],
    inspectionShowsFinish(record) ? optional('Finish', result.finish) : null,
    ['ΔE00 / tolerance', `${num(result.deltaE)} / ${result.tolerance ?? '–'}`],
    rois.length ? ['Valid ROIs', `${validRois} / ${rois.length}`] : null,
    inspectionShowsFinish(record)
      ? [
          'Flakes (/10k px)',
          `fine ${num(result.flakeDensityFine, 1)} / coarse ${num(result.flakeDensity, 1)} (min ${num(result.flakeDensityMin ?? 2, 1)})`,
        ]
      : null,
    optional('Reason', result.reason),
    optional('Warning', result.warning),
    optional('Re-checked', result.recheckedAt ? when(result.recheckedAt) : null),
  ]);
}

function colourRows(record: InspectionRecord): Row[] {
  const result = record.result;
  if (!result) return [];
  const { measured, master } = result;
  return shown([
    measured
      ? ['Measured', <><Swatch hex={measured.hex} /> {measured.hex}</>]
      : ['Measured', 'Could not be read'],
    measured ? ['Measured Lab', labText(measured.lab)] : null,
    master ? ['Nearest master', <><Swatch hex={master.hex} /> {master.name}</>] : null,
    master ? ['Master Lab', labText(master.lab)] : null,
    master ? ['Tolerance', `${num(master.toleranceUsed, 1)} ${master.within ? '✓ within' : '✗ outside'}`] : null,
  ]);
}

interface Props {
  record: InspectionRecord;
  token: string;
  onClose: () => void;
  onRechecked: (record: InspectionRecord) => void;
}

/** Inspection details aligned with hood_colour_test: ROI overlay, Glare mask, Result, Colour, and Per-ROI Breakdown. */
export function InspectionDetailsModal({ record, token, onClose, onRechecked }: Props) {
  const { user } = useAuth();
  const [rechecking, setRechecking] = useState(false);
  const [recheckError, setRecheckError] = useState('');
  const [brokenImage, setBrokenImage] = useState(false);
  const [viewMode, setViewMode] = useState<'roi' | 'mask'>('roi');

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  async function recheck() {
    setRechecking(true);
    setRecheckError('');
    try {
      onRechecked(await api<InspectionRecord>(token, `/api/colour/recheck/${encodeURIComponent(record.id)}`, 'POST'));
    } catch (err) {
      setRecheckError(err instanceof Error ? err.message : 'Could not run the colour check again');
    } finally {
      setRechecking(false);
    }
  }

  const hideRoofColour = isRoofWithoutColourCheck(record);
  const rois = hideRoofColour ? [] : (record.result?.rois ?? []);
  const imgW = record.image?.width ?? 0;
  const imgH = record.image?.height ?? 0;
  const stroke = imgW ? Math.max(2, imgW / 500) : 2;
  const result = resultRows(record);
  const colour = colourRows(record);

  return createPortal(
    <div className="inspection-modal" role="dialog" aria-modal="true" aria-label="Inspection details" onClick={onClose}>
      <div className="inspection-modal__panel" onClick={(event) => event.stopPropagation()}>
        <header className="inspection-modal__header">
          <div className="inspection-modal__title">
            <h2>Inspection details</h2>
            <span>
              {record.vin} · {when(record.triggeredAt)}
            </span>
          </div>
          <span className={`report-card__status report-card__status--${inspectionStatusTone(record)}`}>
            {inspectionStatusLabel(record)}
          </span>
          {user?.role === 'admin' && record.image ? (
            <button
              type="button"
              className="analysis-button"
              disabled={rechecking}
              onClick={() => void recheck()}
              title="Re-run with the current multi-ROI logic, settings and master colours"
            >
              {rechecking ? 'Checking…' : 'Re-run colour check'}
            </button>
          ) : null}
          {record.image ? (
            <a
              className="analysis-button"
              href={inspectionImageUrl(record.id, 'full', token)}
              target="_blank"
              rel="noreferrer"
            >
              Full resolution
            </a>
          ) : null}
          <button type="button" className="analysis-button" onClick={onClose}>
            Close
          </button>
        </header>

        <div className="inspection-modal__body">
          {recheckError ? <p className="inspection-modal__error">{recheckError}</p> : null}

          <div className="inspection-modal__top">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {record.image ? (
                <div style={{ display: 'flex', gap: 6 }}>
                  <button
                    type="button"
                    className="analysis-button"
                    style={viewMode === 'roi' ? { background: '#2563eb', color: '#fff', borderColor: '#2563eb' } : undefined}
                    onClick={() => setViewMode('roi')}
                  >
                    ROI Overlay
                  </button>
                  <button
                    type="button"
                    className="analysis-button"
                    style={viewMode === 'mask' ? { background: '#2563eb', color: '#fff', borderColor: '#2563eb' } : undefined}
                    onClick={() => setViewMode('mask')}
                  >
                    Glare Mask
                  </button>
                </div>
              ) : null}
              <div className="inspection-modal__image" style={{ position: 'relative' }}>
                {record.image && !brokenImage ? (
                  <>
                    <img
                      src={
                        viewMode === 'mask'
                          ? inspectionGlareMaskUrl(record.id, token, record.result?.recheckedAt)
                          : inspectionImageUrl(record.id, 'preview', token)
                      }
                      alt={viewMode === 'mask' ? `Glare mask for ${record.vin}` : `Capture for ${record.vin}`}
                      onError={() => setBrokenImage(true)}
                      style={{ display: 'block', width: '100%', height: 'auto' }}
                    />
                    {viewMode === 'roi' && rois.length > 0 && imgW > 0 && imgH > 0 ? (
                      <svg
                        viewBox={`0 0 ${imgW} ${imgH}`}
                        style={{
                          position: 'absolute',
                          inset: 0,
                          width: '100%',
                          height: '100%',
                          pointerEvents: 'none',
                        }}
                      >
                        {rois.map((roi, idx) => {
                          const half = roi.size / 2;
                          const col = roi.good ? '#00e639' : '#ff2e2e';
                          const label = roi.good ? `R${idx + 1}: OK` : `R${idx + 1}: ${roi.reason}`;
                          return (
                            <g key={idx}>
                              <rect
                                x={roi.x - half}
                                y={roi.y - half}
                                width={roi.size}
                                height={roi.size}
                                fill="none"
                                stroke="#111"
                                strokeWidth={stroke * 2.4}
                              />
                              <rect
                                x={roi.x - half}
                                y={roi.y - half}
                                width={roi.size}
                                height={roi.size}
                                fill="none"
                                stroke={col}
                                strokeWidth={stroke * 1.2}
                              />
                              <text
                                x={roi.x - half}
                                y={Math.max(stroke * 10, roi.y - half - stroke * 3)}
                                fill={col}
                                stroke="#111"
                                strokeWidth={stroke * 0.6}
                                paintOrder="stroke"
                                fontSize={Math.max(16, imgW / 65)}
                                fontWeight="bold"
                              >
                                {label}
                              </text>
                            </g>
                          );
                        })}
                      </svg>
                    ) : null}
                  </>
                ) : (
                  <span>{record.captureError ?? 'Image not available'}</span>
                )}
              </div>
            </div>

            <div className="inspection-modal__facts">
              <Section title="Trigger">
                <Pairs rows={triggerRows(record)} />
              </Section>
              {record.result ? (
                <Section title="Result">
                  <Pairs rows={result} />
                </Section>
              ) : null}
            </div>
          </div>

          {record.result && !hideRoofColour ? (
            <div className="analysis-grid">
              <Section title="Measured Colour">
                <Pairs rows={colour} />
              </Section>
              <Section title="Per-ROI Breakdown">
                {rois.length > 0 ? (
                  <table className="analysis-table" style={{ width: '100%' }}>
                    <thead>
                      <tr>
                        <th>ROI</th>
                        <th>L*, a*, b*</th>
                        <th>Glare</th>
                        <th>Fine /10k</th>
                        <th>Coarse /10k</th>
                        <th>Noise σ</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rois.map((r, i) => (
                        <tr key={i}>
                          <td>ROI {i + 1}</td>
                          <td>{r.lab ? formatLab(r.lab) : '—'}</td>
                          <td>{r.glarePct.toFixed(1)}%</td>
                          <td>{r.good ? r.fineFlakes.toFixed(1) : '—'}</td>
                          <td>{r.good && r.coarseFlakes !== undefined ? r.coarseFlakes.toFixed(1) : '—'}</td>
                          <td>{r.good && r.noiseSigma !== undefined ? r.noiseSigma.toFixed(2) : '—'}</td>
                          <td style={{ color: r.good ? '#1b8a3d' : '#c62828', fontWeight: 600 }}>{r.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="analysis-note">Click "Re-run colour check" to compute multi-ROI positions with the new logic.</p>
                )}
              </Section>
            </div>
          ) : !record.result ? (
            <Section title="Result">
              <p className="analysis-note">
                {record.status === 'pending' ? 'The colour check has not finished yet.' : 'No colour result was stored for this inspection.'}
              </p>
            </Section>
          ) : null}
        </div>
      </div>
    </div>,
    document.body,
  );
}
